from __future__ import annotations

import re

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kb
from bot import texts
from bot.db import Database
from bot.services.guard import Guard
from bot.services.tg import tg_call

router = Router(name="private")
router.message.filter(F.chat.type == "private")

CYCLES = {
    "ctime": ("captcha_timeout", [30, 60, 90, 180, 300]),
    "links": ("links", ["off", "newbies", "all"]),
    "forwards": ("forwards", ["off", "newbies", "all"]),
    "wlimit": ("warn_limit", [2, 3, 5]),
    "waction": ("warn_action", ["mute", "ban"]),
}
TOGGLES = {"captcha": "captcha", "stop": "stopwords_on", "flood": "flood", "service": "clean_service",
           "notices": "notices", "welcome": "welcome"}


class Words(StatesGroup):
    edit = State()


async def admin_chats(user_id: int, db: Database, guard: Guard):
    out = []
    for c in await db.active_chats():
        if user_id in await guard.admins(c["chat_id"]):
            out.append(c)
    return out


async def chat_card(target: Message | CallbackQuery, chat_id: int, db: Database, guard: Guard) -> None:
    chat = await db.get_chat(chat_id)
    s = await db.settings(chat_id)
    me = await tg_call(lambda: target.bot.get_chat_member(chat_id, guard.me_id), "bot rights")
    rights = bool(me and me.status == "administrator" and me.can_delete_messages and me.can_restrict_members)
    html, markup = texts.chat_card(chat, s, rights), kb.chat_card(chat_id, s)
    if isinstance(target, CallbackQuery):
        await target.message.edit_text(html, reply_markup=markup)
    else:
        await target.answer(html, reply_markup=markup)


async def check_admin(call_or_msg, chat_id: int, guard: Guard, db: Database) -> bool:
    chat = await db.get_chat(chat_id)
    if not chat or not chat["active"] or not await guard.is_admin(chat_id, call_or_msg.from_user.id):
        if isinstance(call_or_msg, CallbackQuery):
            await call_or_msg.answer(texts.NOT_ADMIN, show_alert=True)
        else:
            await call_or_msg.answer(texts.NOT_ADMIN)
        return False
    return True


@router.message(CommandStart(deep_link=True, magic=F.args.regexp(r"^s_(-?\d+)$")))
async def start_settings(message: Message, command: CommandObject, db: Database, guard: Guard,
                         state: FSMContext) -> None:
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name, True)
    chat_id = int(command.args[2:])
    if await check_admin(message, chat_id, guard, db):
        await chat_card(message, chat_id, db, guard)


@router.message(CommandStart())
async def start(message: Message, db: Database, bot_username: str, state: FSMContext) -> None:
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name, True)
    await message.answer(texts.start("Guard"), reply_markup=kb.start(bot_username))


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.CANCELLED)


@router.callback_query(F.data == "home")
async def home(call: CallbackQuery, bot_username: str, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    await call.message.edit_text(texts.start("Guard"), reply_markup=kb.start(bot_username))


@router.callback_query(F.data == "help")
async def help_(call: CallbackQuery) -> None:
    await call.answer()
    await call.message.edit_text(texts.HELP, reply_markup=kb.back_start())


@router.callback_query(F.data == "chats")
async def chats(call: CallbackQuery, db: Database, guard: Guard, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    rows = await admin_chats(call.from_user.id, db, guard)
    await call.message.edit_text(texts.CHATS if rows else texts.NO_CHATS, reply_markup=kb.chats(rows))


@router.callback_query(F.data.regexp(r"^g:(-?\d+)$"))
async def chat(call: CallbackQuery, db: Database, guard: Guard, state: FSMContext) -> None:
    await state.clear()
    chat_id = int(call.data[2:])
    if await check_admin(call, chat_id, guard, db):
        await call.answer()
        await chat_card(call, chat_id, db, guard)


@router.callback_query(F.data.regexp(r"^s:(-?\d+):(\w+)$"))
async def setting(call: CallbackQuery, db: Database, guard: Guard, state: FSMContext) -> None:
    _, chat_id, key = call.data.split(":")
    chat_id = int(chat_id)
    if not await check_admin(call, chat_id, guard, db):
        return
    s = await db.settings(chat_id)
    if key == "words":
        await call.answer()
        await state.set_state(Words.edit)
        await state.update_data(chat_id=chat_id)
        await call.message.edit_text(texts.stopwords(s), reply_markup=kb.back_chat(chat_id))
        return
    if key in TOGGLES:
        attr = TOGGLES[key]
        await guard.update_settings(chat_id, **{attr: not getattr(s, attr)})
    elif key in CYCLES:
        attr, values = CYCLES[key]
        cur = getattr(s, attr)
        nxt = values[(values.index(cur) + 1) % len(values)] if cur in values else values[0]
        await guard.update_settings(chat_id, **{attr: nxt})
    elif key == "logs":
        await guard.update_settings(chat_id, log_to=None if s.log_to else call.from_user.id)
    else:
        await call.answer()
        return
    await call.answer("Сохранено")
    await chat_card(call, chat_id, db, guard)


@router.message(Words.edit, F.text)
async def words_input(message: Message, state: FSMContext, db: Database, guard: Guard) -> None:
    chat_id = (await state.get_data())["chat_id"]
    if not await check_admin(message, chat_id, guard, db):
        await state.clear()
        return
    words = [w.strip().lower() for w in re.split(r"[,\n]", message.text) if 2 <= len(w.strip()) <= 60]
    words = list(dict.fromkeys(words))[:300]
    await state.clear()
    await guard.update_settings(chat_id, stopwords=words)
    await message.answer(texts.stopwords_saved(len(words)))
    await chat_card(message, chat_id, db, guard)


@router.callback_query(F.data.regexp(r"^st:(-?\d+)$"))
async def stats(call: CallbackQuery, db: Database, guard: Guard) -> None:
    chat_id = int(call.data[3:])
    if await check_admin(call, chat_id, guard, db):
        await call.answer()
        await call.message.edit_text(texts.stats(await db.get_chat(chat_id), await db.stats(chat_id)),
                                     reply_markup=kb.back_chat(chat_id))
