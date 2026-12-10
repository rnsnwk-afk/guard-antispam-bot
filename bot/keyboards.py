from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup as Kb

from bot.filters import Settings
from bot.ui import DANGER, PRIMARY, SUCCESS, btn, markup

ADMIN_RIGHTS = "delete_messages+restrict_members+invite_users"


def start(bot_username: str) -> Kb:
    return markup(
        [btn("Добавить в группу", "➕", style=SUCCESS,
             url=f"https://t.me/{bot_username}?startgroup=guard&admin={ADMIN_RIGHTS}")],
        [btn("Мои группы", "👥", style=PRIMARY, callback_data="chats")],
        [btn("Команды", "ℹ️", callback_data="help")],
    )


def back_start() -> Kb:
    return markup([btn("Назад", "⬅️", callback_data="home")])


def chats(rows) -> Kb:
    out = [[btn(r["title"][:40], "🛡", callback_data=f"g:{r['chat_id']}")] for r in rows]
    out.append([btn("Назад", "⬅️", callback_data="home")])
    return markup(*out)


def _t(v: bool) -> str:
    return "✅" if v else "▫️"


def chat_card(chat_id: int, s: Settings) -> Kb:
    c = f"s:{chat_id}"
    mode = {"off": "выкл", "newbies": "новички", "all": "все"}
    return markup(
        [btn(f"Капча {_t(s.captcha)}", None, callback_data=f"{c}:captcha"),
         btn(f"Время: {s.captcha_timeout} с", "⏳", callback_data=f"{c}:ctime")],
        [btn(f"Ссылки: {mode[s.links]}", "🔗", callback_data=f"{c}:links"),
         btn(f"Пересылки: {mode[s.forwards]}", "➡️", callback_data=f"{c}:forwards")],
        [btn(f"Стоп-слова {_t(s.stopwords_on)}", "🛑", callback_data=f"{c}:stop"),
         btn("Список", "✏️", callback_data=f"{c}:words")],
        [btn(f"Антифлуд {_t(s.flood)}", "⚡", callback_data=f"{c}:flood"),
         btn(f"Лимит: {s.warn_limit}", "⚠️", callback_data=f"{c}:wlimit"),
         btn("Бан" if s.warn_action == "ban" else "Мут", "🔨" if s.warn_action == "ban" else "🔇",
             callback_data=f"{c}:waction")],
        [btn(f"Служебные {_t(s.clean_service)}", None, callback_data=f"{c}:service"),
         btn(f"Уведомления {_t(s.notices)}", None, callback_data=f"{c}:notices")],
        [btn(f"Приветствие {_t(s.welcome)}", None, callback_data=f"{c}:welcome"),
         btn(f"Логи мне {_t(bool(s.log_to))}", None, callback_data=f"{c}:logs")],
        [btn("Статистика", "📊", style=PRIMARY, callback_data=f"st:{chat_id}")],
        [btn("Мои группы", "⬅️", callback_data="chats")],
    )


def back_chat(chat_id: int) -> Kb:
    return markup([btn("К настройкам", "⬅️", callback_data=f"g:{chat_id}")])


def captcha(chat_id: int, user_id: int, options: list[str]) -> Kb:
    p = f"cap:{chat_id}:{user_id}"
    row1 = [btn(o, None, callback_data=f"{p}:{i}") for i, o in enumerate(options[:3])]
    row2 = [btn(o, None, callback_data=f"{p}:{i + 3}") for i, o in enumerate(options[3:])]
    admin = [btn("Пропустить", "✅", style=SUCCESS, callback_data=f"{p}:ok"),
             btn("Выгнать", "🚫", style=DANGER, callback_data=f"{p}:no")]
    return markup(row1, row2, admin)


def open_settings(bot_username: str, chat_id: int) -> Kb:
    return markup([btn("Открыть настройки", "⚙️", style=PRIMARY,
                       url=f"https://t.me/{bot_username}?start=s_{chat_id}")])
