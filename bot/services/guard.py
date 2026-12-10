"""Moderation engine: captcha for newcomers, spam filters, warns, punishments."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from aiogram import Bot
from aiogram.types import ChatPermissions, Message, User

from bot import keyboards as kb
from bot import texts
from bot.config import Config
from bot.db import Database, now
from bot.filters import FloodMeter, Settings, find_stopword, has_link, make_captcha
from bot.services.tg import tg_call

log = logging.getLogger(__name__)

MUTED = ChatPermissions(
    can_send_messages=False, can_send_audios=False, can_send_documents=False, can_send_photos=False,
    can_send_videos=False, can_send_video_notes=False, can_send_voice_notes=False, can_send_polls=False,
    can_send_other_messages=False, can_add_web_page_previews=False,
)
ADMIN_TTL = 120


class Guard:
    def __init__(self, bot: Bot, db: Database, cfg: Config) -> None:
        self.bot, self.db, self.cfg = bot, db, cfg
        self.flood = FloodMeter()
        self._admins: dict[int, tuple[float, set[int]]] = {}
        self._perms: dict[int, tuple[float, ChatPermissions | None]] = {}
        self.me_id: int | None = None

    # ---- admins ----------------------------------------------------------------
    async def admins(self, chat_id: int, fresh: bool = False) -> set[int]:
        cached = self._admins.get(chat_id)
        if cached and not fresh and time.monotonic() - cached[0] < ADMIN_TTL:
            return cached[1]
        rows = await tg_call(lambda: self.bot.get_chat_administrators(chat_id), f"admins of {chat_id}")
        ids = {a.user.id for a in rows} if rows else (cached[1] if cached else set())
        self._admins[chat_id] = (time.monotonic(), ids)
        return ids

    def forget_admins(self, chat_id: int) -> None:
        self._admins.pop(chat_id, None)

    async def is_admin(self, chat_id: int, user_id: int) -> bool:
        return user_id in await self.admins(chat_id)

    async def sender_is_admin(self, m: Message) -> bool:
        # anonymous admins write "as the group"; the linked channel's auto-forwards are trusted too
        if m.sender_chat and (m.sender_chat.id == m.chat.id or m.is_automatic_forward):
            return True
        return bool(m.from_user) and await self.is_admin(m.chat.id, m.from_user.id)

    async def default_perms(self, chat_id: int) -> ChatPermissions:
        cached = self._perms.get(chat_id)
        if cached and time.monotonic() - cached[0] < 300 and cached[1]:
            return cached[1]
        chat = await tg_call(lambda: self.bot.get_chat(chat_id), f"get_chat {chat_id}")
        perms = chat.permissions if chat and chat.permissions else ChatPermissions(
            can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True,
            can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True,
            can_send_other_messages=True, can_add_web_page_previews=True)
        self._perms[chat_id] = (time.monotonic(), perms)
        return perms

    # ---- helpers -------------------------------------------------------------------
    async def notice(self, chat_id: int, html: str, s: Settings, ttl: int | None = None) -> None:
        if not s.notices:
            return
        msg = await tg_call(lambda: self.bot.send_message(chat_id, html, disable_web_page_preview=True),
                            "notice")
        if msg:
            self.later(ttl or self.cfg.notice_ttl, self.delete(chat_id, msg.message_id))

    def later(self, delay: float, coro: Any) -> None:
        async def run() -> None:
            await asyncio.sleep(delay)
            await coro
        asyncio.create_task(run())

    async def delete(self, chat_id: int, message_id: int | None) -> None:
        if message_id:
            await tg_call(lambda: self.bot.delete_message(chat_id, message_id), "delete")

    async def log(self, chat_id: int, s: Settings, html: str) -> None:
        if s.log_to:
            chat = await self.db.get_chat(chat_id)
            await tg_call(lambda: self.bot.send_message(s.log_to, texts.log_line(chat, html),
                                                        disable_web_page_preview=True), "log")

    async def mute(self, chat_id: int, user_id: int, seconds: int | None) -> bool:
        until = now() + seconds if seconds else None
        return bool(await tg_call(lambda: self.bot.restrict_chat_member(
            chat_id, user_id, MUTED, use_independent_chat_permissions=True, until_date=until), "mute"))

    async def unmute(self, chat_id: int, user_id: int) -> bool:
        perms = await self.default_perms(chat_id)
        return bool(await tg_call(lambda: self.bot.restrict_chat_member(
            chat_id, user_id, perms, use_independent_chat_permissions=True), "unmute"))

    async def ban(self, chat_id: int, user_id: int, seconds: int | None = None) -> bool:
        until = now() + seconds if seconds else None
        return bool(await tg_call(lambda: self.bot.ban_chat_member(chat_id, user_id, until_date=until), "ban"))

    async def kick(self, chat_id: int, user_id: int) -> bool:
        ok = await self.ban(chat_id, user_id)
        await tg_call(lambda: self.bot.unban_chat_member(chat_id, user_id, only_if_banned=True), "unban after kick")
        return ok

    # ---- newcomers & captcha ---------------------------------------------------------
    async def on_join(self, chat_id: int, user: User) -> None:
        if user.is_bot or user.id == self.me_id:
            return
        await self.db.upsert_user(user.id, user.username, user.first_name)
        prev = await self.db.member(chat_id, user.id)
        if prev and prev["joined_at"] and now() - prev["joined_at"] < 30:
            return  # same join seen twice (chat_member update + service message)
        await self.db.on_join(chat_id, user.id)
        if await self.is_admin(chat_id, user.id):
            return
        s = await self.db.settings(chat_id)
        await self.db.event(chat_id, user.id, "join")
        if not s.captcha:
            return
        if await self.db.captcha(chat_id, user.id):
            return  # both `chat_member` and the service message arrived
        if not await self.mute(chat_id, user.id, None):
            log.warning("Can't restrict in %s: no rights? captcha skipped", chat_id)
            return
        options, answer, target = make_captcha()
        deadline = now() + s.captcha_timeout
        await self.db.save_captcha(chat_id, user.id, options, answer, target, deadline)
        msg = await tg_call(lambda: self.bot.send_message(
            chat_id, texts.captcha(user, target, s.captcha_timeout), reply_markup=kb.captcha(chat_id, user.id, options)),
            "captcha")
        if msg:
            await self.db.set_captcha_message(chat_id, user.id, msg.message_id)

    async def captcha_answer(self, chat_id: int, user_id: int, presser: int, choice: int) -> tuple[str, bool]:
        """Returns (toast, alert)."""
        cap = await self.db.captcha(chat_id, user_id)
        if not cap:
            return texts.CAPTCHA_GONE, False
        if presser != user_id:
            return texts.CAPTCHA_NOT_YOU, True
        if choice == cap["answer"]:
            await self.approve(chat_id, user_id, by_admin=False)
            return texts.CAPTCHA_OK, False
        # wrong: new question, second miss = kick
        options, answer, target = make_captcha()
        attempts = await self.db.captcha_attempt(chat_id, user_id, options, answer, target)
        if attempts >= 2:
            await self.reject(chat_id, user_id, "captcha_fail")
            return texts.CAPTCHA_FAIL, True
        user = await self.bot.get_chat_member(chat_id, user_id)
        left = max(10, cap["deadline"] - now())
        await tg_call(lambda: self.bot.edit_message_text(
            texts.captcha(user.user, target, left, retry=True), chat_id=chat_id, message_id=cap["message_id"],
            reply_markup=kb.captcha(chat_id, user_id, options)), "captcha retry")
        return texts.CAPTCHA_WRONG, True

    async def approve(self, chat_id: int, user_id: int, by_admin: bool) -> bool:
        cap = await self.db.pop_captcha(chat_id, user_id)
        if not cap:
            return False
        await self.unmute(chat_id, user_id)
        await self.db.set_verified(chat_id, user_id)
        await self.db.event(chat_id, user_id, "captcha_admin" if by_admin else "captcha_ok")
        await self.delete(chat_id, cap["message_id"])
        s = await self.db.settings(chat_id)
        if s.welcome:
            member = await tg_call(lambda: self.bot.get_chat_member(chat_id, user_id), "member")
            if member:
                await self.notice(chat_id, texts.welcome(member.user), s, ttl=self.cfg.welcome_ttl)
        return True

    async def reject(self, chat_id: int, user_id: int, kind: str) -> bool:
        cap = await self.db.pop_captcha(chat_id, user_id)
        if not cap:
            return False
        await self.kick(chat_id, user_id)
        await self.db.event(chat_id, user_id, kind)
        await self.delete(chat_id, cap["message_id"])
        s = await self.db.settings(chat_id)
        await self.log(chat_id, s, texts.log_captcha(user_id, kind))
        return True

    async def on_leave(self, chat_id: int, user_id: int) -> None:
        await self.db.mark_left(chat_id, user_id)
        cap = await self.db.pop_captcha(chat_id, user_id)
        if cap:
            await self.delete(chat_id, cap["message_id"])

    async def run_timers(self) -> None:
        while True:
            try:
                for cap in await self.db.expired_captchas():
                    if await self.reject(cap["chat_id"], cap["user_id"], "captcha_timeout"):
                        log.info("Captcha timeout: kicked %s from %s", cap["user_id"], cap["chat_id"])
            except Exception:
                log.exception("captcha timer failed")
            await asyncio.sleep(3)

    # ---- messages ------------------------------------------------------------------
    async def check_message(self, m: Message, edited: bool = False) -> None:
        if not m.from_user or m.from_user.id == self.me_id:
            return
        chat_id = m.chat.id
        if await self.sender_is_admin(m):
            return
        if m.sender_chat and not m.is_automatic_forward:
            # writing "as a channel" hides the real account: treat as a newbie-level sender
            user_id = m.sender_chat.id
        else:
            user_id = m.from_user.id
        s = await self.db.settings(chat_id)

        if await self.db.captcha(chat_id, user_id):  # shouldn't be able to write at all
            await self.delete(chat_id, m.message_id)
            return

        member = await self.db.member(chat_id, user_id) if edited else await self.db.count_message(chat_id, user_id)
        newbie = self.is_newbie(member, s)

        if s.flood and not edited:
            n = self.flood.hit(chat_id, user_id, s.flood_sec, m.media_group_id)
            if n > s.flood_msgs:
                self.flood.reset(chat_id, user_id)
                await self.delete(chat_id, m.message_id)
                await self.punish_flood(m, user_id, s)
                return

        reason = self.violation(m, s, newbie)
        if reason:
            await self.delete(chat_id, m.message_id)
            await self.db.event(chat_id, user_id, "spam", reason)
            await self.warn(chat_id, user_id, m.from_user if user_id == m.from_user.id else None, s,
                            texts.REASONS.get(reason, reason), auto=True, excerpt=m.text or m.caption)

    @staticmethod
    def is_newbie(member: Any, s: Settings) -> bool:
        if member is None or member["joined_at"] is None:
            return False  # was here before the bot: trusted
        fresh = now() - member["joined_at"] < s.newbie_hours * 3600
        return fresh and member["msgs"] <= s.newbie_msgs

    @staticmethod
    def violation(m: Message, s: Settings, newbie: bool) -> str | None:
        def applies(mode: str) -> bool:
            return mode == "all" or (mode == "newbies" and newbie)

        text = m.text or m.caption or ""
        entities = [e.type for e in (m.entities or m.caption_entities or [])]
        url_buttons = bool(m.reply_markup and any(
            b.url for row in m.reply_markup.inline_keyboard for b in row))
        if applies(s.forwards) and m.forward_origin is not None:
            return "forward"
        if applies(s.links) and (has_link(text, entities, url_buttons) or m.via_bot is not None and url_buttons):
            return "link"
        if s.stopwords_on and find_stopword(text, s.stopwords):
            return "stopword"
        return None

    async def punish_flood(self, m: Message, user_id: int, s: Settings) -> None:
        sec = s.flood_mute_min * 60
        await self.mute(m.chat.id, user_id, sec)
        await self.db.event(m.chat.id, user_id, "flood")
        await self.notice(m.chat.id, texts.flood_muted(m.from_user, sec), s)
        await self.log(m.chat.id, s, texts.log_action("flood", m.from_user, sec))

    async def warn(self, chat_id: int, user_id: int, user: User | None, s: Settings, reason: str,
                   auto: bool, excerpt: str | None = None) -> str:
        warns = await self.db.add_warn(chat_id, user_id)
        if warns >= s.warn_limit:
            await self.db.reset_warns(chat_id, user_id)
            if s.warn_action == "ban":
                await self.ban(chat_id, user_id)
                await self.db.event(chat_id, user_id, "ban", "warns")
                html = texts.warn_banned(user, user_id, reason)
            else:
                sec = s.warn_mute_hours * 3600
                await self.mute(chat_id, user_id, sec)
                await self.db.event(chat_id, user_id, "mute", "warns")
                html = texts.warn_muted(user, user_id, reason, sec)
        else:
            await self.db.event(chat_id, user_id, "warn", reason)
            html = texts.warned(user, user_id, reason, warns, s.warn_limit, auto)
        await self.notice(chat_id, html, s)
        await self.log(chat_id, s, html + (texts.excerpt(excerpt) if excerpt else ""))
        return html

    # ---- settings helpers --------------------------------------------------------------
    async def update_settings(self, chat_id: int, **changes: Any) -> Settings:
        s = await self.db.settings(chat_id)
        for k, v in changes.items():
            setattr(s, k, v)
        await self.db.save_settings(chat_id, s)
        return s

    @staticmethod
    def captcha_options(cap: Any) -> list[str]:
        return json.loads(cap["options"])
