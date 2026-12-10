"""Offline tests: filters + moderation engine with a fake Bot.

    python -m unittest -v tests.test_guard
"""
from __future__ import annotations

import os
import random
import tempfile
import unittest
from types import SimpleNamespace

os.environ.setdefault("BOT_TOKEN", "1:test")

from bot.config import load_config  # noqa: E402
from bot.db import Database, now  # noqa: E402
from bot.filters import (FloodMeter, Settings, find_stopword, has_link, make_captcha, normalize,  # noqa: E402
                         parse_duration)
from bot.services.guard import Guard  # noqa: E402

CHAT, ADMIN, NEWBIE, OLD = -1001, 1, 2, 3


class FiltersTest(unittest.TestCase):
    def test_normalize_defeats_obfuscation(self):
        for spam in ("З а Р а Б о Т о К", "з@раб0т0к", "ZAРАБОТОК".lower().replace("z", "з"), "зaрaбoтoк!!!"):
            self.assertEqual(normalize(spam), "заработок", spam)

    def test_stopwords(self):
        words = Settings().stopwords
        self.assertEqual(find_stopword("Лёгкий з@раб0т0к, пиши в л.с.", words), "заработок")
        self.assertEqual(find_stopword("ПИШИ В ЛС", words), "пиши в лс")
        self.assertIsNone(find_stopword("Привет! Кто идёт на митап в субботу?", words))
        self.assertIsNone(find_stopword("", words))

    def test_links(self):
        self.assertTrue(has_link("заходи https://spam.example", [], False))
        self.assertTrue(has_link("t.me/joinchat/abc", [], False))
        self.assertTrue(has_link("мой сайт best-money.ru", [], False))
        self.assertTrue(has_link("текст", ["text_link"], False))
        self.assertTrue(has_link("кнопка", [], True))
        self.assertFalse(has_link("ок, т.е. завтра в 10.30", [], False))
        self.assertFalse(has_link("спасибо @admin", ["mention"], False))

    def test_flood_window_and_albums(self):
        f = FloodMeter()
        for i in range(6):
            n = f.hit(1, 1, 10, now=i)
        self.assertEqual(n, 6)
        self.assertEqual(f.hit(1, 1, 10, now=30), 1)  # window slid
        for _ in range(10):
            n = f.hit(1, 2, 10, media_group="album", now=0)
        self.assertEqual(n, 1)  # album counts once

    def test_duration(self):
        self.assertEqual(parse_duration("30m", 0), 1800)
        self.assertEqual(parse_duration("2h", 0), 7200)
        self.assertEqual(parse_duration("1д", 0), 86400)
        self.assertEqual(parse_duration("15", 0), 900)
        self.assertEqual(parse_duration("abc", 3600), 3600)
        self.assertEqual(parse_duration("1s", 0), 60)  # Telegram minimum

    def test_captcha(self):
        opts, idx, name = make_captcha(random.Random(1))
        self.assertEqual(len(set(opts)), 6)
        self.assertTrue(0 <= idx < 6 and name)

    def test_settings_roundtrip_ignores_unknown(self):
        s = Settings.load({"captcha": False, "junk": 1})
        self.assertFalse(s.captcha)
        self.assertEqual(Settings.load(s.dump()), s)


class FakeBot:
    def __init__(self):
        self.calls: list[tuple] = []
        self.msg_id = 100

    def _log(self, *a):
        self.calls.append(a)
        return True

    async def get_chat_administrators(self, chat_id):
        return [SimpleNamespace(user=SimpleNamespace(id=ADMIN))]

    async def get_chat(self, chat_id):
        return SimpleNamespace(permissions=None)

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(user=user(user_id))

    async def send_message(self, chat_id, text, **kw):
        self.msg_id += 1
        self.calls.append(("send", chat_id, text))
        return SimpleNamespace(message_id=self.msg_id)

    async def edit_message_text(self, text, **kw):
        return self._log("edit", text)

    async def delete_message(self, chat_id, mid):
        return self._log("delete", mid)

    async def restrict_chat_member(self, chat_id, uid, perms, **kw):
        return self._log("restrict", uid, perms.can_send_messages, kw.get("until_date"))

    async def ban_chat_member(self, chat_id, uid, until_date=None):
        return self._log("ban", uid)

    async def unban_chat_member(self, chat_id, uid, **kw):
        return self._log("unban", uid)

    def did(self, kind):
        return [c for c in self.calls if c[0] == kind]


def user(uid):
    return SimpleNamespace(id=uid, first_name=f"U{uid}", last_name=None, username=None, is_bot=False)


def msg(uid, text="", **kw):
    m = SimpleNamespace(
        from_user=user(uid), chat=SimpleNamespace(id=CHAT, type="supergroup"), message_id=kw.pop("mid", 1),
        text=text, caption=None, entities=kw.pop("entities", None), caption_entities=None, reply_markup=None,
        forward_origin=kw.pop("forward", None), via_bot=None, media_group_id=None, sender_chat=None,
        is_automatic_forward=None)
    return m


class GuardTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(os.path.join(tempfile.mkdtemp(), "g.db"))
        await self.db.connect()
        await self.db.upsert_chat(CHAT, "Test", None, ADMIN)
        self.bot = FakeBot()
        self.g = Guard(self.bot, self.db, load_config())
        self.g.me_id = 999
        self.g.later = lambda delay, coro: coro.close()  # no background deletes in tests

    async def asyncTearDown(self):
        await self.db.close()

    async def test_captcha_flow_correct(self):
        await self.g.on_join(CHAT, user(NEWBIE))
        self.assertIn(("restrict", NEWBIE, False, None), self.bot.calls)
        cap = await self.db.captcha(CHAT, NEWBIE)
        self.assertIsNotNone(cap)
        toast, alert = await self.g.captcha_answer(CHAT, NEWBIE, OLD, cap["answer"])
        self.assertTrue(alert)  # someone else can't solve it
        await self.g.captcha_answer(CHAT, NEWBIE, NEWBIE, cap["answer"])
        self.assertIsNone(await self.db.captcha(CHAT, NEWBIE))
        self.assertTrue(any(c[0] == "restrict" and c[1] == NEWBIE and c[2] for c in self.bot.calls))  # unmuted
        self.assertEqual((await self.db.member(CHAT, NEWBIE))["verified"], 1)

    async def test_captcha_two_misses_kick(self):
        await self.g.on_join(CHAT, user(NEWBIE))
        for _ in range(2):
            cap = await self.db.captcha(CHAT, NEWBIE)
            await self.g.captcha_answer(CHAT, NEWBIE, NEWBIE, (cap["answer"] + 1) % 6)
        self.assertEqual([c[1] for c in self.bot.did("ban")], [NEWBIE])
        self.assertEqual([c[1] for c in self.bot.did("unban")], [NEWBIE])  # kick, not ban

    async def test_captcha_timeout(self):
        await self.g.on_join(CHAT, user(NEWBIE))
        await self.db._exec("UPDATE captchas SET deadline = 0")
        for cap in await self.db.expired_captchas():
            await self.g.reject(cap["chat_id"], cap["user_id"], "captcha_timeout")
        self.assertTrue(self.bot.did("ban"))
        self.assertFalse(await self.g.reject(CHAT, NEWBIE, "captcha_timeout"))  # only once

    async def test_duplicate_join_one_captcha(self):
        await self.g.on_join(CHAT, user(NEWBIE))
        await self.g.on_join(CHAT, user(NEWBIE))
        self.assertEqual(len([c for c in self.bot.did("send") if "не бот" in c[2]]), 1)

    async def test_admin_join_no_captcha(self):
        await self.g.on_join(CHAT, user(ADMIN))
        self.assertIsNone(await self.db.captcha(CHAT, ADMIN))

    async def newbie_ready(self):
        await self.db.on_join(CHAT, NEWBIE)
        await self.db.set_verified(CHAT, NEWBIE)

    async def test_newbie_link_deleted_old_member_ok(self):
        await self.newbie_ready()
        await self.g.check_message(msg(NEWBIE, "го https://spam.example", mid=11))
        await self.g.check_message(msg(OLD, "вот дока https://docs.python.org", mid=12))
        deleted = [c[1] for c in self.bot.did("delete")]
        self.assertIn(11, deleted)
        self.assertNotIn(12, deleted)
        self.assertEqual((await self.db.member(CHAT, NEWBIE))["warns"], 1)

    async def test_admin_never_filtered(self):
        await self.g.check_message(msg(ADMIN, "казино https://x.ru", mid=5))
        self.assertFalse(self.bot.did("delete"))

    async def test_stopword_for_everyone(self):
        await self.g.check_message(msg(OLD, "Лёгкий з@раб0т0к, пиши в лс", mid=7))
        self.assertIn(7, [c[1] for c in self.bot.did("delete")])

    async def test_forward_from_newbie(self):
        await self.newbie_ready()
        await self.g.check_message(msg(NEWBIE, "смотри", forward=object(), mid=8))
        self.assertIn(8, [c[1] for c in self.bot.did("delete")])

    async def test_warn_limit_mutes(self):
        s = await self.db.settings(CHAT)
        for _ in range(3):
            await self.g.warn(CHAT, OLD, user(OLD), s, "тест", auto=True)
        mutes = [c for c in self.bot.did("restrict") if c[1] == OLD and c[2] is False]
        self.assertEqual(len(mutes), 1)
        self.assertEqual((await self.db.member(CHAT, OLD))["warns"], 0)  # reset after punishment

    async def test_warn_limit_ban(self):
        s = await self.g.update_settings(CHAT, warn_action="ban", warn_limit=2)
        for _ in range(2):
            await self.g.warn(CHAT, OLD, user(OLD), s, "тест", auto=True)
        self.assertEqual([c[1] for c in self.bot.did("ban")], [OLD])
        self.assertFalse(self.bot.did("unban"))

    async def test_flood_mutes(self):
        for i in range(7):
            await self.g.check_message(msg(OLD, f"msg {i}", mid=20 + i))
        self.assertTrue(any(c[1] == OLD and c[2] is False for c in self.bot.did("restrict")))
        self.assertIn(26, [c[1] for c in self.bot.did("delete")])

    async def test_edit_checked_without_counting(self):
        await self.newbie_ready()
        m = msg(NEWBIE, "привет", mid=30)
        await self.g.check_message(m)
        m.text = "привет, заходи t.me/spam"
        await self.g.check_message(m, edited=True)
        self.assertIn(30, [c[1] for c in self.bot.did("delete")])
        self.assertEqual((await self.db.member(CHAT, NEWBIE))["msgs"], 1)

    async def test_newbie_status(self):
        s = Settings()
        self.assertFalse(Guard.is_newbie(None, s))
        self.assertFalse(Guard.is_newbie({"joined_at": None, "msgs": 0}, s))
        self.assertTrue(Guard.is_newbie({"joined_at": now(), "msgs": 1}, s))
        self.assertFalse(Guard.is_newbie({"joined_at": now(), "msgs": 50}, s))
        self.assertFalse(Guard.is_newbie({"joined_at": now() - 2 * 86400, "msgs": 1}, s))


if __name__ == "__main__":
    unittest.main()
