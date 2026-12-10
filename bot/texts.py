from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

from bot.filters import Settings, human_duration
from bot.ui import LINE, e, plural


def h(text: Any) -> str:
    return escape(str(text or ""), quote=False)


def mention(user: Any, user_id: int | None = None) -> str:
    if user is None:
        return f'<a href="tg://user?id={user_id}">пользователь {user_id}</a>'
    name = h((user.first_name or "") + (" " + user.last_name if getattr(user, "last_name", None) else "")) \
        or "без имени"
    return f'<a href="tg://user?id={user.id}">{name[:40]}</a>'


REASONS = {"link": "ссылка", "forward": "пересылка", "stopword": "запрещённые слова", "flood": "флуд"}

# ---- private ---------------------------------------------------------------------


def start(bot_name: str) -> str:
    return (
        f"{e('🛡')} <b>{h(bot_name)}</b>\n<i>антиспам и капча для групп</i>\n{LINE}\n"
        f"{e('🤖')} <b>Капча для новичков</b>: боты и спамеры не пройдут, пока не нажмут нужную картинку\n"
        f"{e('🔗')} <b>Ссылки и пересылки</b> от новичков удаляются автоматически\n"
        f"{e('🛑')} <b>Стоп-слова</b> ловятся даже с маскировкой вроде «з@раб0т0к»\n"
        f"{e('⚡')} <b>Антифлуд</b>: тех, кто строчит сообщения очередью, отправляет в мут\n"
        f"{e('⚠️')} <b>Предупреждения</b>: после лимита мут или бан\n"
        f"{e('📊')} <b>Статистика и логи</b> приходят в личку админу\n\n"
        f"{e('👇')} Добавь меня в группу <b>админом</b> с правами «Удаление сообщений» и «Блокировка участников»."
    )


HELP = (
    f"{e('ℹ️')} <b>Команды в группе</b> (только для админов, отвечая на сообщение нарушителя)\n{LINE}\n"
    "<code>/warn</code> [причина] — предупреждение\n"
    "<code>/unwarn</code> — снять предупреждение\n"
    "<code>/mute</code> [30m | 2h | 1d] — мут (по умолчанию 1 ч)\n"
    "<code>/unmute</code> — снять мут\n"
    "<code>/kick</code> — выгнать (сможет вернуться)\n"
    "<code>/ban</code> — забанить · <code>/unban</code> — разбанить\n"
    "<code>/settings</code> — настройки группы в личке\n\n"
    f"{e('🙈')} Любой участник может ответить <code>/report</code> на спам, и админы получат жалобу."
)

NO_CHATS = (f"{e('📭')} <b>Пока нет групп</b>\n\nДобавь меня в группу админом. Группа появится здесь, "
            f"если ты в ней тоже админ.")
CHATS = f"{e('👥')} <b>Мои группы</b>\n{LINE}\nВыбери группу для настройки {e('👇')}"
NOT_ADMIN = "Ты не админ этой группы"


def _mode(mode: str) -> str:
    return {"off": "выкл", "newbies": "у новичков", "all": "у всех"}[mode]


def chat_card(chat: Any, s: Settings, rights_ok: bool | None) -> str:
    on = lambda v: "✅" if v else "▫️"  # noqa: E731
    rights = "" if rights_ok else (f"\n{e('⚠️')} <b>Нет прав!</b> Дай боту права «Удаление сообщений» и "
                                   f"«Блокировка участников», иначе защита не работает.\n")
    return (
        f"{e('🛡')} <b>{h(chat['title'])}</b>\n{LINE}{rights}\n"
        f"{on(s.captcha)} Капча: <b>{'вкл, ' + str(s.captcha_timeout) + ' сек' if s.captcha else 'выкл'}</b>\n"
        f"{on(s.links != 'off')} Ссылки удаляются: <b>{_mode(s.links)}</b>\n"
        f"{on(s.forwards != 'off')} Пересылки удаляются: <b>{_mode(s.forwards)}</b>\n"
        f"{on(s.stopwords_on)} Стоп-слова: <b>{len(s.stopwords)} шт.</b>\n"
        f"{on(s.flood)} Антифлуд: <b>&gt;{s.flood_msgs} сообщ. за {s.flood_sec} сек → мут {s.flood_mute_min} мин</b>\n"
        f"{e('⚠️')} Предупреждений до наказания: <b>{s.warn_limit}</b>, затем "
        f"<b>{'бан' if s.warn_action == 'ban' else f'мут {s.warn_mute_hours} ч'}</b>\n"
        f"{on(s.clean_service)} Удалять «вошёл/вышел»\n"
        f"{on(s.notices)} Уведомления в чате (самоудаляются)\n"
        f"{on(s.welcome)} Приветствие после капчи\n"
        f"{on(s.log_to)} Логи в личку\n\n"
        f"<i>Новичок = вступил меньше {s.newbie_hours} ч назад и написал не больше {s.newbie_msgs} сообщений.</i>"
    )


def stopwords(s: Settings) -> str:
    words = ", ".join(f"<code>{h(w)}</code>" for w in s.stopwords) or "—"
    return (f"{e('🛑')} <b>Стоп-слова</b> ({len(s.stopwords)})\n{LINE}\n<blockquote expandable>{words}</blockquote>\n\n"
            f"Отправь новый список одним сообщением: через запятую или каждое слово с новой строки.\n"
            f"Маскировка учитывается автоматически: «з а р а б о т о к», «з@раб0т0к», «zaрабoтoк».\n"
            f"<i>/cancel — отмена</i>")


def stopwords_saved(n: int) -> str:
    return f"{e('✅')} Сохранено: <b>{plural(n, 'стоп-слово', 'стоп-слова', 'стоп-слов')}</b>"


def stats(chat: Any, st: dict[str, int]) -> str:
    g = st.get
    return (
        f"{e('📊')} <b>Статистика за 7 дней</b> · {h(chat['title'])}\n{LINE}\n"
        f"{e('👋')} Вступили: <b>{g('join', 0)}</b>\n"
        f"{e('✅')} Прошли капчу: <b>{g('captcha_ok', 0) + g('captcha_admin', 0)}</b>\n"
        f"{e('🤖')} Не прошли / не успели: <b>{g('captcha_fail', 0)}</b> / <b>{g('captcha_timeout', 0)}</b>\n"
        f"{e('🛑')} Удалено спама: <b>{g('spam', 0)}</b>\n"
        f"{e('⚡')} Флуд: <b>{g('flood', 0)}</b>\n"
        f"{e('⚠️')} Предупреждений: <b>{g('warn', 0)}</b>\n"
        f"{e('🔇')} Мутов: <b>{g('mute', 0)}</b> · {e('🔨')} Банов: <b>{g('ban', 0)}</b>\n"
        f"{e('🙈')} Жалоб: <b>{g('report', 0)}</b>"
    )


ASK_SAVED = f"{e('✅')} Готово"
CANCELLED = f"{e('❌')} Отменено"

# ---- group -------------------------------------------------------------------------


def added(rights_ok: bool) -> str:
    if rights_ok:
        return (f"{e('🛡')} <b>Защита включена!</b>\nКапча для новичков, фильтр ссылок, стоп-слов и флуда уже работают.\n"
                f"Админы: /settings")
    return (f"{e('👋')} Привет! Чтобы защищать группу, мне нужны права админа:\n"
            f"• <b>Удаление сообщений</b>\n• <b>Блокировка участников</b>")


def captcha(user: Any, target: str, timeout: int, retry: bool = False) -> str:
    head = f"{e('⚠️')} Неверно, это последняя попытка.\n\n" if retry else ""
    return (f"{head}{e('👋')} {mention(user)}, добро пожаловать!\n\n"
            f"{e('🤖')} Подтверди, что ты не бот: нажми на <b>{h(target)}</b>.\n"
            f"{e('⏳')} У тебя <b>{timeout} сек</b>, иначе бот удалит тебя из группы.")


CAPTCHA_OK = "✅ Готово, добро пожаловать!"
CAPTCHA_NOT_YOU = "Эта капча не для тебя"
CAPTCHA_WRONG = "❌ Неверно! Попробуй ещё раз, это последняя попытка"
CAPTCHA_FAIL = "❌ Капча не пройдена"
CAPTCHA_GONE = "Капча уже неактуальна"


def welcome(user: Any) -> str:
    return f"{e('✨')} {mention(user)} прошёл проверку, добро пожаловать в чат!"


def warned(user: Any, user_id: int, reason: str, n: int, limit: int, auto: bool) -> str:
    what = "Сообщение удалено" if auto else "Предупреждение"
    return (f"{e('🛡')} {what}: {mention(user, user_id)}\n"
            f"Причина: <b>{h(reason)}</b> · предупреждение <b>{n}/{limit}</b>")


def warn_muted(user: Any, user_id: int, reason: str, sec: int) -> str:
    return (f"{e('🔇')} {mention(user, user_id)} в муте на <b>{human_duration(sec)}</b>\n"
            f"Лимит предупреждений исчерпан (последнее: {h(reason)})")


def warn_banned(user: Any, user_id: int, reason: str) -> str:
    return f"{e('🔨')} {mention(user, user_id)} <b>забанен</b>: лимит предупреждений (последнее: {h(reason)})"


def flood_muted(user: Any, sec: int) -> str:
    return f"{e('⚡')} {mention(user)}, не флуди! Мут на <b>{human_duration(sec)}</b>"


def muted(user: Any, sec: int | None) -> str:
    return f"{e('🔇')} {mention(user)} в муте" + (f" на <b>{human_duration(sec)}</b>" if sec else "")


def unmuted(user: Any) -> str:
    return f"{e('🔓')} С {mention(user)} снят мут"


def banned(user: Any) -> str:
    return f"{e('🔨')} {mention(user)} <b>забанен</b>"


def unbanned(user: Any) -> str:
    return f"{e('🔓')} {mention(user)} разбанен"


def kicked(user: Any) -> str:
    return f"{e('🚫')} {mention(user)} удалён из группы"


def unwarned(user: Any, n: int, limit: int) -> str:
    return f"{e('✅')} С {mention(user)} снято предупреждение ({n}/{limit})"


NEED_REPLY = "Ответь этой командой на сообщение нарушителя"
CANT_ADMIN = "Это админ, его не трогаю"
REPORTED = f"{e('🙈')} Жалоба отправлена админам, спасибо!"


def report(chat: Any, reporter: Any, target: Any, text: str | None, link: str | None) -> str:
    go = f'\n<a href="{link}">Открыть сообщение</a>' if link else ""
    return (f"{e('🙈')} <b>Жалоба</b> · {h(chat.title)}\nОт: {mention(reporter)}\nНа: {mention(target)}"
            f"{excerpt(text) if text else ''}{go}")


def settings_in_pm(title: str) -> str:
    return f"{e('⚙️')} Настройки «{h(title)}» открываются в личке {e('👇')}"


# ---- logs ---------------------------------------------------------------------------


def log_line(chat: Any, html: str) -> str:
    title = h(chat["title"]) if chat else "?"
    return f"📜 <b>{title}</b> · {datetime.now():%H:%M}\n{html}"


def excerpt(text: str) -> str:
    return f"\n<blockquote expandable>{h(text[:500])}</blockquote>"


def log_captcha(user_id: int, kind: str) -> str:
    what = "не прошёл капчу" if kind == "captcha_fail" else "не ответил на капчу вовремя"
    return f"{e('🤖')} {mention(None, user_id)} {what}, удалён"


def log_action(kind: str, user: Any, sec: int | None = None) -> str:
    dur = f" на {human_duration(sec)}" if sec else ""
    return f"{e('⚡')} {mention(user)}: {REASONS.get(kind, kind)}, мут{dur}"
