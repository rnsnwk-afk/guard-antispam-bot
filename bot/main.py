from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeAllChatAdministrators, BotCommandScopeAllPrivateChats, ErrorEvent

from bot.config import load_config
from bot.db import Database
from bot.handlers import group, private
from bot.services.guard import Guard
from bot.ui import PremiumFallbackMiddleware


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    db = Database(cfg.db_path)
    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    bot.session.middleware(PremiumFallbackMiddleware())
    timers: asyncio.Task | None = None
    try:
        await db.connect()
        me = await bot.get_me()
        guard = Guard(bot, db, cfg)
        guard.me_id = me.id

        dp = Dispatcher(storage=MemoryStorage())
        dp["db"], dp["guard"], dp["cfg"], dp["bot_username"] = db, guard, cfg, me.username
        dp.include_routers(private.router, group.router)

        @dp.errors()
        async def on_error(event: ErrorEvent) -> bool:
            logging.exception("Unhandled error on update %s", event.update.update_id, exc_info=event.exception)
            call = event.update.callback_query
            if call:
                with contextlib.suppress(Exception):
                    await call.answer("Что-то пошло не так", show_alert=True)
            return True

        await bot.set_my_commands([BotCommand(command="start", description="Меню и мои группы")],
                                  scope=BotCommandScopeAllPrivateChats())
        await bot.set_my_commands([
            BotCommand(command="warn", description="Предупреждение (ответом)"),
            BotCommand(command="mute", description="Мут: /mute 30m | 2h | 1d"),
            BotCommand(command="unmute", description="Снять мут"),
            BotCommand(command="kick", description="Выгнать"),
            BotCommand(command="ban", description="Забанить"),
            BotCommand(command="unban", description="Разбанить"),
            BotCommand(command="unwarn", description="Снять предупреждение"),
            BotCommand(command="settings", description="Настройки защиты"),
        ], scope=BotCommandScopeAllChatAdministrators())

        timers = asyncio.create_task(guard.run_timers())
        logging.info("Bot @%s started", me.username)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        if timers:
            timers.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await timers
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
