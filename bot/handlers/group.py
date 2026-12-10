from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, ChatMemberUpdated, Message

from bot import keyboards as kb
from bot import texts
from bot.db import Database
from bot.filters import parse_duration
from bot.services.guard import Guard
from bot.services.tg import tg_call

log = logging.getLogger(__name__)
router = Router(name="group")
GROUPS = F.chat.type.in_({"group", "supergroup"})
router.message.filter(GROUPS)

IN = {"member", "restricted"}
OUT = {"left", "kicked"}


def _rights_ok(member) -> bool:
    return member.status == "administrator" and bool(member.can_delete_messages) and bool(member.can_restrict_members)


# ---- bot itself added / promoted / removed ------------------------------------------------
@router.my_chat_member(F.chat.type.in_({"group", "supergroup"}))
async def bot_status(event: ChatMemberUpdated, db: Database, guard: Guard) -> None:
    new = event.new_chat_member
    chat = event.chat
    guard.forget_admins(chat.id)
    if new.status in OUT:
        await db.deactivate_chat(chat.id)
        return
    was_admin_ok = _rights_ok(event.old_chat_member)
    await db.upsert_chat(chat.id, chat.title, chat.username, event.from_user.id if event.from_user else None)
    ok = _rights_ok(new)
    if event.old_chat_member.status in OUT or ok != was_admin_ok:
        await tg_call(lambda: event.bot.send_message(chat.id, texts.added(ok)), "added notice")


# ---- members join / leave ---------------------------------------------------------------
@router.chat_member(F.chat.type.in_({"group", "supergroup"}))
async def member_update(event: ChatMemberUpdated, guard: Guard) -> None:
    old, new = event.old_chat_member.status, event.new_chat_member.status
    if new in ("administrator", "creator") or old in ("administrator", "creator"):
        guard.forget_admins(event.chat.id)
    joined = old in OUT and new in IN
    left = old in IN and new in OUT
    if joined:
        await guard.on_join(event.chat.id, event.new_chat_member.user)
    elif left:
        await guard.on_leave(event.chat.id, event.new_chat_member.user.id)


@router.message(F.new_chat_members)
async def service_join(message: Message, db: Database, guard: Guard) -> None:
    if (await db.settings(message.chat.id)).clean_service:
        await guard.delete(message.chat.id, message.message_id)
    # fallback for when `chat_member` updates don't arrive; on_join ignores duplicates
    for user in message.new_chat_members:
        await guard.on_join(message.chat.id, user)


@router.message(F.left_chat_member)
async def service_leave(message: Message, db: Database, guard: Guard) -> None:
    if (await db.settings(message.chat.id)).clean_service:
        await guard.delete(message.chat.id, message.message_id)


@router.message(F.migrate_to_chat_id)
async def migrated(message: Message, db: Database) -> None:
    await db.migrate_chat(message.chat.id, message.migrate_to_chat_id)


# ---- captcha buttons ---------------------------------------------------------------------
@router.callback_query(F.data.regexp(r"^cap:(-?\d+):(\d+):(\d|ok|no)$"))
async def captcha_press(call: CallbackQuery, guard: Guard) -> None:
    _, chat_id, user_id, choice = call.data.split(":")
    chat_id, user_id = int(chat_id), int(user_id)
    if choice in ("ok", "no"):
        if not await guard.is_admin(chat_id, call.from_user.id):
            await call.answer("Кнопка для админов", show_alert=True)
            return
        done = await (guard.approve(chat_id, user_id, by_admin=True) if choice == "ok"
                      else guard.reject(chat_id, user_id, "captcha_fail"))
        await call.answer("Готово" if done else texts.CAPTCHA_GONE)
        return
    toast, alert = await guard.captcha_answer(chat_id, user_id, call.from_user.id, int(choice))
    await call.answer(toast, show_alert=alert)


# ---- admin commands ----------------------------------------------------------------------
MOD_COMMANDS = ("warn", "unwarn", "mute", "unmute", "ban", "unban", "kick")


@router.message(Command(*MOD_COMMANDS))
async def moderate(message: Message, command: CommandObject, db: Database, guard: Guard) -> None:
    chat_id = message.chat.id
    if not await guard.sender_is_admin(message):
        await guard.delete(chat_id, message.message_id)  # silently ignore non-admins
        return
    await guard.delete(chat_id, message.message_id)
    target_msg = message.reply_to_message
    if not target_msg or not target_msg.from_user or target_msg.from_user.is_bot:
        await guard.notice(chat_id, texts.NEED_REPLY, await db.settings(chat_id), ttl=10)
        return
    user = target_msg.from_user
    s = await db.settings(chat_id)
    if await guard.is_admin(chat_id, user.id):
        await guard.notice(chat_id, texts.CANT_ADMIN, s, ttl=10)
        return
    cmd = command.command.lower()
    if cmd == "warn":
        reason = command.args or "решение админа"
        await guard.delete(chat_id, target_msg.message_id)
        await guard.warn(chat_id, user.id, user, s, reason, auto=False, excerpt=target_msg.text or target_msg.caption)
        return
    if cmd == "unwarn":
        n = await db.add_warn(chat_id, user.id, -1)
        html = texts.unwarned(user, n, s.warn_limit)
    elif cmd == "mute":
        sec = parse_duration(command.args, 3600)
        await guard.mute(chat_id, user.id, sec)
        await db.event(chat_id, user.id, "mute", "admin")
        html = texts.muted(user, sec)
    elif cmd == "unmute":
        await guard.unmute(chat_id, user.id)
        html = texts.unmuted(user)
    elif cmd == "ban":
        await guard.ban(chat_id, user.id)
        await guard.delete(chat_id, target_msg.message_id)
        await db.event(chat_id, user.id, "ban", "admin")
        html = texts.banned(user)
    elif cmd == "unban":
        await tg_call(lambda: message.bot.unban_chat_member(chat_id, user.id, only_if_banned=True), "unban")
        html = texts.unbanned(user)
    else:  # kick
        await guard.kick(chat_id, user.id)
        await db.event(chat_id, user.id, "kick", "admin")
        html = texts.kicked(user)
    # admin commands always get a visible confirmation, removed after a while
    sent = await tg_call(lambda: message.bot.send_message(chat_id, html), "mod notice")
    if sent:
        guard.later(60, guard.delete(chat_id, sent.message_id))
    await guard.log(chat_id, s, html)


@router.message(Command("report"))
async def report(message: Message, db: Database, guard: Guard) -> None:
    target = message.reply_to_message
    await guard.delete(message.chat.id, message.message_id)
    if not target or not target.from_user:
        return
    s = await db.settings(message.chat.id)
    await db.event(message.chat.id, target.from_user.id, "report")
    link = f"https://t.me/{message.chat.username}/{target.message_id}" if message.chat.username else \
        f"https://t.me/c/{str(message.chat.id).removeprefix('-100')}/{target.message_id}"
    html = texts.report(message.chat, message.from_user, target.from_user, target.text or target.caption, link)
    # to every admin who has started the bot in private (others can't receive bot messages)
    for aid in await db.started_among(await guard.admins(message.chat.id)):
        await tg_call(lambda aid=aid: message.bot.send_message(aid, html, disable_web_page_preview=True), "report")
    await guard.notice(message.chat.id, texts.REPORTED, s, ttl=10)


@router.message(Command("settings"))
async def settings_cmd(message: Message, guard: Guard, bot_username: str) -> None:
    await guard.delete(message.chat.id, message.message_id)
    if not await guard.sender_is_admin(message):
        return
    msg = await tg_call(lambda: message.bot.send_message(
        message.chat.id, texts.settings_in_pm(message.chat.title or ""),
        reply_markup=kb.open_settings(bot_username, message.chat.id)), "settings link")
    if msg:
        guard.later(60, guard.delete(message.chat.id, msg.message_id))


# ---- every other message: spam check --------------------------------------------------------
@router.message()
async def any_message(message: Message, guard: Guard) -> None:
    await guard.check_message(message)


@router.edited_message(GROUPS)
async def edited(message: Message, guard: Guard) -> None:
    # spammers post something harmless and edit a link in later
    await guard.check_message(message, edited=True)
