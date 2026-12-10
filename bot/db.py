from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import aiosqlite

from bot.filters import Settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    chat_id     INTEGER PRIMARY KEY,
    title       TEXT,
    username    TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    added_by    INTEGER,
    settings    TEXT NOT NULL DEFAULT '{}',
    created_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS members (
    chat_id     INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    joined_at   INTEGER,               -- NULL: was in the chat before the bot (trusted)
    verified    INTEGER NOT NULL DEFAULT 0,
    msgs        INTEGER NOT NULL DEFAULT 0,
    warns       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS captchas (
    chat_id     INTEGER NOT NULL,
    user_id     INTEGER NOT NULL,
    message_id  INTEGER,
    answer      INTEGER NOT NULL,
    options     TEXT NOT NULL,
    target      TEXT NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0,
    deadline    INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);
CREATE TABLE IF NOT EXISTS events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id  INTEGER NOT NULL,
    user_id  INTEGER,
    kind     TEXT NOT NULL,
    detail   TEXT,
    ts       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS events_chat ON events(chat_id, ts);
CREATE TABLE IF NOT EXISTS users (
    user_id     INTEGER PRIMARY KEY,
    username    TEXT,
    first_name  TEXT,
    started     INTEGER NOT NULL DEFAULT 0
);
"""


def now() -> int:
    return int(time.time())


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self.conn: aiosqlite.Connection | None = None
        self.lock = asyncio.Lock()

    async def connect(self) -> None:
        self.conn = await aiosqlite.connect(self.path, isolation_level=None)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.executescript(SCHEMA)

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()
            self.conn = None

    async def _exec(self, sql: str, args: tuple = ()) -> aiosqlite.Cursor:
        async with self.lock:
            return await self.conn.execute(sql, args)

    async def _all(self, sql: str, args: tuple = ()):
        async with self.lock:
            return list(await (await self.conn.execute(sql, args)).fetchall())

    async def _one(self, sql: str, args: tuple = ()):
        async with self.lock:
            return await (await self.conn.execute(sql, args)).fetchone()

    # ---- chats ---------------------------------------------------------------
    async def upsert_chat(self, chat_id: int, title: str | None, username: str | None, added_by: int | None) -> None:
        await self._exec(
            "INSERT INTO chats (chat_id, title, username, added_by, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET title = excluded.title, username = excluded.username, active = 1, "
            "added_by = COALESCE(chats.added_by, excluded.added_by)",
            (chat_id, title, username, added_by, now()),
        )

    async def deactivate_chat(self, chat_id: int) -> None:
        await self._exec("UPDATE chats SET active = 0 WHERE chat_id = ?", (chat_id,))

    async def migrate_chat(self, old: int, new: int) -> None:
        for table in ("chats", "members", "captchas", "events"):
            await self._exec(f"UPDATE OR IGNORE {table} SET chat_id = ? WHERE chat_id = ?", (new, old))

    async def get_chat(self, chat_id: int):
        return await self._one("SELECT * FROM chats WHERE chat_id = ?", (chat_id,))

    async def active_chats(self):
        return await self._all("SELECT * FROM chats WHERE active = 1 ORDER BY title")

    async def settings(self, chat_id: int) -> Settings:
        row = await self._one("SELECT settings FROM chats WHERE chat_id = ?", (chat_id,))
        return Settings.load(json.loads(row["settings"]) if row else None)

    async def save_settings(self, chat_id: int, s: Settings) -> None:
        await self._exec("UPDATE chats SET settings = ? WHERE chat_id = ?",
                         (json.dumps(s.dump(), ensure_ascii=False), chat_id))

    # ---- members -------------------------------------------------------------
    async def member(self, chat_id: int, user_id: int):
        return await self._one("SELECT * FROM members WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))

    async def on_join(self, chat_id: int, user_id: int) -> None:
        await self._exec(
            "INSERT INTO members (chat_id, user_id, joined_at) VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET joined_at = excluded.joined_at, verified = 0, msgs = 0",
            (chat_id, user_id, now()),
        )

    async def mark_left(self, chat_id: int, user_id: int) -> None:
        """Shift the join time back so an immediate re-join isn't taken for a duplicate."""
        await self._exec("UPDATE members SET joined_at = joined_at - 60 WHERE chat_id = ? AND user_id = ?",
                         (chat_id, user_id))

    async def set_verified(self, chat_id: int, user_id: int) -> None:
        await self._exec(
            "INSERT INTO members (chat_id, user_id, joined_at, verified) VALUES (?, ?, ?, 1) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET verified = 1", (chat_id, user_id, now()))

    async def count_message(self, chat_id: int, user_id: int):
        await self._exec(
            "INSERT INTO members (chat_id, user_id, msgs) VALUES (?, ?, 1) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET msgs = msgs + 1", (chat_id, user_id))
        return await self.member(chat_id, user_id)

    async def add_warn(self, chat_id: int, user_id: int, delta: int = 1) -> int:
        await self._exec(
            "INSERT INTO members (chat_id, user_id, warns) VALUES (?, ?, MAX(0, ?)) "
            "ON CONFLICT(chat_id, user_id) DO UPDATE SET warns = MAX(0, warns + ?)",
            (chat_id, user_id, delta, delta))
        return (await self.member(chat_id, user_id))["warns"]

    async def reset_warns(self, chat_id: int, user_id: int) -> None:
        await self._exec("UPDATE members SET warns = 0 WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))

    # ---- captchas --------------------------------------------------------------
    async def save_captcha(self, chat_id: int, user_id: int, options: list[str], answer: int, target: str,
                           deadline: int) -> None:
        await self._exec(
            "INSERT OR REPLACE INTO captchas (chat_id, user_id, answer, options, target, deadline) "
            "VALUES (?, ?, ?, ?, ?, ?)", (chat_id, user_id, answer, json.dumps(options), target, deadline))

    async def set_captcha_message(self, chat_id: int, user_id: int, message_id: int) -> None:
        await self._exec("UPDATE captchas SET message_id = ? WHERE chat_id = ? AND user_id = ?",
                         (message_id, chat_id, user_id))

    async def captcha(self, chat_id: int, user_id: int):
        return await self._one("SELECT * FROM captchas WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))

    async def captcha_attempt(self, chat_id: int, user_id: int, options: list[str], answer: int, target: str) -> int:
        await self._exec(
            "UPDATE captchas SET attempts = attempts + 1, options = ?, answer = ?, target = ? "
            "WHERE chat_id = ? AND user_id = ?", (json.dumps(options), answer, target, chat_id, user_id))
        row = await self.captcha(chat_id, user_id)
        return row["attempts"] if row else 99

    async def pop_captcha(self, chat_id: int, user_id: int):
        """Atomically take a captcha (only one of timer/button/leave wins)."""
        async with self.lock:
            row = await (await self.conn.execute(
                "SELECT * FROM captchas WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))).fetchone()
            if row:
                await self.conn.execute("DELETE FROM captchas WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))
            return row

    async def expired_captchas(self):
        return await self._all("SELECT * FROM captchas WHERE deadline <= ?", (now(),))

    # ---- events / stats ----------------------------------------------------------
    async def event(self, chat_id: int, user_id: int | None, kind: str, detail: str | None = None) -> None:
        await self._exec("INSERT INTO events (chat_id, user_id, kind, detail, ts) VALUES (?, ?, ?, ?, ?)",
                         (chat_id, user_id, kind, detail, now()))

    async def stats(self, chat_id: int, days: int = 7) -> dict[str, int]:
        rows = await self._all("SELECT kind, COUNT(*) AS n FROM events WHERE chat_id = ? AND ts > ? GROUP BY kind",
                               (chat_id, now() - days * 86400))
        return {r["kind"]: r["n"] for r in rows}

    # ---- users ---------------------------------------------------------------------
    async def started_among(self, ids: set[int]) -> list[int]:
        if not ids:
            return []
        q = ",".join("?" * len(ids))
        rows = await self._all(f"SELECT user_id FROM users WHERE started = 1 AND user_id IN ({q})", tuple(ids))
        return [r["user_id"] for r in rows]

    async def upsert_user(self, user_id: int, username: str | None, first_name: str | None,
                          started: bool = False) -> None:
        await self._exec(
            "INSERT INTO users (user_id, username, first_name, started) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET username = excluded.username, first_name = excluded.first_name, "
            "started = MAX(users.started, excluded.started)", (user_id, username, first_name, int(started)))
