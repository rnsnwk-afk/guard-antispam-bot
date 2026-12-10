"""Live end-to-end test in a real supergroup with two user accounts:
the admin (group owner) and a "newbie/spammer". The bot must be running.

    ./run_e2e.sh
"""
from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

from telethon import TelegramClient, functions, types
from telethon.errors import ChatWriteForbiddenError, FloodWaitError, UserNotParticipantError

from bot.filters import CAPTCHA_ITEMS

BOT = os.environ["BOT_USERNAME"]
STEP = float(os.getenv("STEP", "3"))
GROUP_FILE = Path(".test_group")
NAME_TO_EMOJI = {name: emo for emo, name in CAPTCHA_ITEMS}


def ok(cond: bool, what: str) -> None:
    if not cond:
        raise AssertionError(what)
    print(f"  ✓ {what}")


async def sleep(k: float = 1) -> None:
    await asyncio.sleep(STEP * k)


async def bot_msgs(client: TelegramClient, chat, limit: int = 15):
    bot = await client.get_entity(BOT)
    return [m for m in await client.get_messages(chat, limit=limit) if m.sender_id == bot.id]


async def captcha_msg(client: TelegramClient, chat, user_id: int):
    for m in await bot_msgs(client, chat):
        if m.buttons and "cap:" in (m.buttons[0][0].data or b"").decode() and \
                f":{user_id}:" in m.buttons[0][0].data.decode():
            return m
    return None


def captcha_button(m, right: bool):
    target = re.search(r"нажми на (.+?)\.", m.raw_text)[1]
    emoji = NAME_TO_EMOJI[target]
    for row in m.buttons[:2]:
        for b in row:
            if (b.text.strip() == emoji) == right:
                return b
    raise AssertionError("no captcha button")


async def can_write(client: TelegramClient, chat, text: str):
    try:
        return await client.send_message(chat, text)
    except ChatWriteForbiddenError:
        return None
    except Exception as e:  # restricted users get different errors depending on the client
        if "write" in str(e).lower() or "restricted" in str(e).lower() or "forbidden" in str(e).lower():
            return None
        raise


async def exists(client: TelegramClient, chat, msg_id: int) -> bool:
    # get_messages(ids=...) may return a stale copy of a deleted message for admins; history doesn't
    msgs = await client.get_messages(chat, limit=1, min_id=msg_id - 1, max_id=msg_id + 1)
    return any(m.id == msg_id for m in msgs)


async def gone(client: TelegramClient, chat, msg_id: int, timeout: float = 12) -> bool:
    """Wait until the bot deletes a message (updates can take a few seconds)."""
    for _ in range(int(timeout)):
        if not await exists(client, chat, msg_id):
            return True
        await asyncio.sleep(1)
    return False


async def bot_said(client: TelegramClient, chat, needle, timeout: float = 12, limit: int = 25) -> bool:
    """Wait for a bot message matching needle (str or predicate)."""
    match = needle if callable(needle) else (lambda t: needle in t)
    for _ in range(int(timeout)):
        if any(match(x.raw_text) for x in await bot_msgs(client, chat, limit)):
            return True
        await asyncio.sleep(1)
    return False


async def is_member(admin: TelegramClient, chat, user) -> bool:
    try:
        p = await admin(functions.channels.GetParticipantRequest(chat, user))
        part = p.participant
        if isinstance(part, types.ChannelParticipantLeft):
            return False
        if isinstance(part, types.ChannelParticipantBanned):
            # "Banned" also covers merely restricted members (e.g. muted until captcha)
            return not part.left and not part.banned_rights.view_messages
        return True
    except UserNotParticipantError:
        return False


async def pm_click(client: TelegramClient, data_prefix: str):
    m = (await client.get_messages(BOT, limit=1))[0]
    for row in m.buttons or []:
        for b in row:
            if (b.data or b"").decode().startswith(data_prefix):
                await b.click()
                await sleep(0.7)
                return (await client.get_messages(BOT, limit=1))[0]
    raise AssertionError(f"PM button {data_prefix} not found")


async def setup(admin: TelegramClient, member_id: int):
    bot = await admin.get_entity(BOT)
    if GROUP_FILE.exists():
        chat = await admin.get_entity(types.PeerChannel(int(GROUP_FILE.read_text())))
    else:
        r = await admin(functions.channels.CreateChannelRequest(
            title="Guard — тестовая группа", about="e2e антиспам-бота", megagroup=True))
        chat = r.chats[0]
        GROUP_FILE.write_text(str(chat.id))
    await admin(functions.channels.EditAdminRequest(
        chat, bot, types.ChatAdminRights(delete_messages=True, ban_users=True, invite_users=True,
                                         pin_messages=True), rank="guard"))
    # clean state for the member: not banned
    await admin(functions.channels.EditBannedRequest(chat, member_id, types.ChatBannedRights(until_date=None)))
    invite = await admin(functions.messages.ExportChatInviteRequest(chat))
    return chat, invite.link


async def join(member: TelegramClient, link: str, admin: TelegramClient | None = None, chat=None):
    """Join by invite link; if Telegram rate-limits joins (FloodWait after many test runs),
    the admin adds the member directly instead."""
    h = link.rsplit("/", 1)[1].lstrip("+")
    try:
        await member(functions.messages.ImportChatInviteRequest(h))
    except FloodWaitError:
        if not admin:
            raise
        me = await member.get_me()
        await admin(functions.channels.InviteToChannelRequest(chat, [await admin.get_input_entity(me.id)]))
    except Exception as e:
        if "already" not in str(e).lower():
            raise


async def main() -> None:
    admin = TelegramClient(os.environ["ADMIN_SESSION"], int(os.environ["API_ID"]), os.environ["API_HASH"])
    member = TelegramClient(os.environ["MEMBER_SESSION"], int(os.environ["MEMBER_API_ID"]),
                            os.environ["MEMBER_API_HASH"])
    await admin.connect()
    await member.connect()
    try:
        me_member = await member.get_me()
        chat, link = await setup(admin, me_member.id)
        print(f"Группа: {chat.title} ({chat.id})")
        # forget warns from previous runs (they intentionally survive re-joins)
        import sqlite3
        with sqlite3.connect(os.getenv("DB_PATH", "guard.db")) as db:
            db.execute("DELETE FROM members WHERE user_id = ?", (me_member.id,))
        # make sure the member starts outside
        try:
            await member(functions.channels.LeaveChannelRequest(types.PeerChannel(chat.id)))
            await sleep()
        except Exception:
            pass

        print("0. Личка админа: включаем логи")
        await admin.send_message(BOT, "/start")
        await sleep()
        m = await pm_click(admin, "chats")
        ok("Guard — тестовая группа" in "".join(b.text for row in m.buttons for b in row), "группа видна в «Мои группы»")
        m = await pm_click(admin, f"g:-100{chat.id}")
        ok("Капча" in m.raw_text and "Нет прав" not in m.raw_text, "карточка настроек, права у бота есть")
        if "▫️ Логи в личку" in m.raw_text:
            m = await pm_click(admin, f"s:-100{chat.id}:logs")
        ok("✅ Логи в личку" in m.raw_text, "логи в личку включены")

        print("1. Вступление и капча")
        await join(member, link, admin, chat)
        await sleep(1.5)
        m_chat = await member.get_entity(types.PeerChannel(chat.id))
        cap = await captcha_msg(admin, chat, me_member.id)
        ok(cap is not None and "не бот" in cap.raw_text, "бот прислал капчу новичку")
        ok(await can_write(member, m_chat, "я бот, пустите") is None, "до капчи новичок не может писать")
        res = await admin(functions.messages.GetBotCallbackAnswerRequest(
            peer=chat, msg_id=cap.id, data=captcha_button(cap, right=True).data))
        ok("не для тебя" in (res.message or ""), "чужой человек не может решить капчу")
        cap_m = await member.get_messages(m_chat, ids=cap.id)
        r = await cap_m.click(data=captcha_button(cap_m, right=False).data)
        await sleep()
        ok("Неверно" in (r.message or ""), "неверный ответ: предупреждение, осталась 1 попытка")
        cap_m = await member.get_messages(m_chat, ids=cap.id)
        ok("последняя попытка" in cap_m.raw_text, "капча обновилась с новым вопросом")
        await cap_m.click(data=captcha_button(cap_m, right=True).data)
        await sleep(1.5)
        ok(await gone(admin, chat, cap.id), "после верного ответа капча удалена")
        hello = await can_write(member, m_chat, "Всем привет! Рад вступить 🙂")
        ok(hello is not None, "после капчи новичок может писать")
        await sleep()
        ok(await exists(admin, chat, hello.id), "обычное сообщение не тронуто")

        print("2. Фильтры спама")
        spam = await member.send_message(m_chat, "Заходи в наш канал https://best-money.example/join")
        await sleep(1.5)
        ok(await gone(admin, chat, spam.id), "ссылка от новичка удалена")
        ok(await bot_said(admin, chat, lambda t: "ссылка" in t and "1/3" in t), "уведомление: предупреждение 1/3")
        spam = await member.send_message(m_chat, "Лёгкий з@раб0т0к от 5000 в день, п и ш и  в  л с")
        await sleep(1.5)
        ok(await gone(admin, chat, spam.id), "замаскированные стоп-слова пойманы")
        sneaky = await member.send_message(m_chat, "кто знает хороший сервис?")
        await sleep()
        await member.edit_message(m_chat, sneaky, "кто знает хороший сервис? вот: t.me/spam_channel")
        await sleep(1.5)
        ok(await gone(admin, chat, sneaky.id), "ссылка, добавленная редактированием, удалена")
        ok(await bot_said(admin, chat, "в муте"), "3/3 предупреждения: автоматический мут")
        ok(await can_write(member, m_chat, "проверка мута") is None, "в муте писать нельзя")
        logs = await admin.get_messages(BOT, limit=5)
        ok(any("📜" in x.raw_text for x in logs), "лог нарушений пришёл админу в личку")

        print("3. Команды админа")
        await admin.send_message(chat, "/unmute", reply_to=hello.id)
        await sleep(1.5)
        ok(await bot_said(admin, chat, "снят мут"), "/unmute снимает мут")
        again = await can_write(member, m_chat, "спасибо, больше не буду")
        ok(again is not None, "после /unmute можно писать")
        await admin.send_message(chat, "/warn оффтоп", reply_to=again.id)
        await sleep(1.5)
        ok(await gone(admin, chat, again.id), "/warn удаляет сообщение нарушителя")
        ok(await bot_said(admin, chat, "оффтоп"), "/warn с причиной")
        await admin.send_message(chat, "/mute 30m", reply_to=hello.id)
        await sleep(1.5)
        ok(await bot_said(admin, chat, "30 мин"), "/mute 30m")
        ok(await can_write(member, m_chat, "а?") is None, "мут работает")
        await admin.send_message(chat, "/unmute", reply_to=hello.id)
        await sleep(1.5)
        admin_link = await admin.send_message(chat, "Админу можно: https://docs.python.org")
        await sleep(1.5)
        ok(await exists(admin, chat, admin_link.id), "сообщения админа не фильтруются")
        fake = await member.send_message(m_chat, "/ban", reply_to=admin_link.id)
        await sleep(1.5)
        ok(await gone(admin, chat, fake.id) and await is_member(admin, chat, await admin.get_me()),
           "/ban от обычного участника удалён и не сработал")

        print("4. Антифлуд")
        await member.send_message(m_chat, "ок")  # start counting from a clean window
        for i in range(8):
            try:
                await member.send_message(m_chat, f"флуд {i}")
            except Exception:
                break
        await sleep(2)
        ok(await bot_said(admin, chat, "не флуди", limit=30), "флудер получил мут")
        ok(await can_write(member, m_chat, "ещё?") is None, "после флуда писать нельзя")
        await admin.send_message(chat, "/unmute", reply_to=hello.id)
        await sleep(1.5)

        print("5. /report")
        await member.send_message(m_chat, "/report", reply_to=admin_link.id)
        await sleep(2)
        pm = await admin.get_messages(BOT, limit=3)
        ok(any("Жалоба" in x.raw_text for x in pm), "жалоба пришла админу в личку")

        print("6. Настройки из лички применяются сразу")
        await admin.send_message(BOT, "/start")
        await sleep()
        await pm_click(admin, "chats")
        m = await pm_click(admin, f"g:-100{chat.id}")
        while "Ссылки удаляются: выкл" not in m.raw_text:
            m = await pm_click(admin, f"s:-100{chat.id}:links")
        ok(True, "ссылки: фильтр выключен")
        allowed = await member.send_message(m_chat, "полезная ссылка https://example.org")
        await sleep(1.5)
        ok(await exists(admin, chat, allowed.id), "с выключенным фильтром ссылка остаётся")
        while "Ссылки удаляются: у новичков" not in m.raw_text:
            m = await pm_click(admin, f"s:-100{chat.id}:links")
        while "вкл, 30 сек" not in m.raw_text:
            m = await pm_click(admin, f"s:-100{chat.id}:ctime")
        ok(True, "время капчи: 30 сек")

        print("7. Не ответил на капчу — удалён из группы")
        await member(functions.channels.LeaveChannelRequest(m_chat))
        await sleep(1.5)
        await join(member, link, admin, chat)
        await sleep(1.5)
        cap = await captcha_msg(admin, chat, me_member.id)
        ok(cap is not None and "30 сек" in cap.raw_text, "новая капча на 30 сек")
        print("  … ждём 35 сек")
        await asyncio.sleep(36)
        ok(not await is_member(admin, chat, me_member.id), "по таймауту новичок удалён")
        ok(await gone(admin, chat, cap.id), "капча убрана из чата")
        await join(member, link, admin, chat)  # kick, not ban: can come back
        await sleep(1.5)
        ok(await is_member(admin, chat, me_member.id), "кик, а не бан: вернуться можно")
        cap = await captcha_msg(admin, chat, me_member.id)
        cap_m = await member.get_messages(m_chat, ids=cap.id)
        await cap_m.click(data=captcha_button(cap_m, right=True).data)
        await sleep(1.5)

        print("8. Статистика")
        await admin.send_message(BOT, "/start")
        await sleep()
        await pm_click(admin, "chats")
        m = await pm_click(admin, f"g:-100{chat.id}")
        while "вкл, 90 сек" not in m.raw_text:
            m = await pm_click(admin, f"s:-100{chat.id}:ctime")
        m = await pm_click(admin, f"st:-100{chat.id}")
        spam_n = int(re.search(r"Удалено спама: (\d+)", m.raw_text)[1])
        ok(spam_n >= 3, f"статистика: удалено спама {spam_n}, таймаутов капчи ≥1")
        print("\nE2E OK")
    finally:
        await admin.disconnect()
        await member.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
