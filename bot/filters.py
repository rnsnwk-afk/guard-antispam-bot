"""Pure spam-detection helpers (no Telegram calls) — easy to unit test."""
from __future__ import annotations

import random
import re
import time
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field, fields
from typing import Any

# ---- per-chat settings --------------------------------------------------------
DEFAULT_STOPWORDS = [
    "заработок", "заработать", "доход от", "пассивный доход", "пиши в лс", "пишите в лс", "в личку",
    "в личные сообщения", "удаленная работа", "удалённая работа", "требуются люди", "набираю команду",
    "крипта", "арбитраж", "инвестиции", "казино", "ставки на спорт", "интим", "18+", "без вложений",
]

MODES = ("off", "newbies", "all")


@dataclass
class Settings:
    captcha: bool = True
    captcha_timeout: int = 90
    links: str = "newbies"          # off | newbies | all
    forwards: str = "newbies"
    stopwords_on: bool = True
    stopwords: list[str] = field(default_factory=lambda: list(DEFAULT_STOPWORDS))
    flood: bool = True
    flood_msgs: int = 6
    flood_sec: int = 10
    flood_mute_min: int = 15
    newbie_hours: int = 24          # "newbie" = joined less than N hours ago…
    newbie_msgs: int = 5            # …and has fewer than N messages
    warn_limit: int = 3
    warn_action: str = "mute"       # mute | ban
    warn_mute_hours: int = 24
    clean_service: bool = True
    notices: bool = True
    welcome: bool = True
    log_to: int | None = None       # admin's user id for logs in private

    @classmethod
    def load(cls, raw: dict[str, Any] | None) -> "Settings":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (raw or {}).items() if k in known})

    def dump(self) -> dict[str, Any]:
        return asdict(self)


# ---- text normalisation (anti-obfuscation) --------------------------------------
# Latin and digit look-alikes that spammers mix into Cyrillic words: "з@раб0т0к", "kaзинo".
_LOOKALIKE = str.maketrans({
    "a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х", "y": "у", "k": "к", "m": "м",
    "t": "т", "b": "в", "h": "н", "u": "и", "n": "п", "r": "г",
    "0": "о", "3": "з", "4": "ч", "6": "б", "@": "а", "$": "s", "ё": "е",
})
_NOT_WORD = re.compile(r"[^0-9a-zа-я+]+")


def normalize(text: str) -> str:
    """Lowercase, map look-alikes to Cyrillic, drop spaces/punctuation:
    'З а Р@б0тОк!!' -> 'заработок'."""
    t = (text or "").lower().replace("ё", "е")
    t = t.translate(_LOOKALIKE)
    return _NOT_WORD.sub("", t)


def find_stopword(text: str, words: list[str]) -> str | None:
    if not text:
        return None
    norm = normalize(text)
    for w in words:
        nw = normalize(w)
        if nw and nw in norm:
            return w
    return None


# ---- links -------------------------------------------------------------------
_TLD = r"(?:ru|com|net|org|io|me|xyz|top|site|online|shop|info|biz|cc|su|рф|link|click|pro|app|store|live|vip|club)"
LINK_RE = re.compile(
    rf"(?:https?://|www\.|t\.me/|telegram\.(?:me|dog)/|tg://)\S+|\b[\w-]{{2,}}\.{_TLD}\b(?:/\S*)?",
    re.IGNORECASE,
)


def has_link(text: str | None, entity_types: list[str], has_url_buttons: bool) -> bool:
    if has_url_buttons:
        return True
    if any(t in ("url", "text_link") for t in entity_types):
        return True
    return bool(text and LINK_RE.search(text))


# ---- flood ---------------------------------------------------------------------
class FloodMeter:
    """Sliding-window message counter per (chat, user). Albums count once."""

    def __init__(self) -> None:
        self._hits: dict[tuple[int, int], deque[float]] = defaultdict(deque)
        self._groups: dict[tuple[int, int], str] = {}

    def hit(self, chat_id: int, user_id: int, window: int, media_group: str | None = None,
            now: float | None = None) -> int:
        key = (chat_id, user_id)
        now = time.monotonic() if now is None else now
        q = self._hits[key]
        if media_group and self._groups.get(key) == media_group:
            return len(q)
        if media_group:
            self._groups[key] = media_group
        q.append(now)
        while q and now - q[0] > window:
            q.popleft()
        return len(q)

    def reset(self, chat_id: int, user_id: int) -> None:
        self._hits.pop((chat_id, user_id), None)


# ---- durations ------------------------------------------------------------------
_DUR = re.compile(r"^(\d{1,4})\s*([smhdwмчдн]?)", re.IGNORECASE)
_UNITS = {"s": 1, "m": 60, "м": 60, "h": 3600, "ч": 3600, "d": 86400, "д": 86400, "w": 604800, "н": 604800, "": 60}


def parse_duration(arg: str | None, default: int) -> int:
    """'30m' / '2h' / '1d' / '3д' -> seconds (bare number = minutes)."""
    m = _DUR.match((arg or "").strip())
    if not m:
        return default
    return max(60, min(int(m[1]) * _UNITS[m[2].lower()], 366 * 86400))


def human_duration(sec: int) -> str:
    if sec % 86400 == 0:
        return f"{sec // 86400} д"
    if sec % 3600 == 0:
        return f"{sec // 3600} ч"
    return f"{max(1, sec // 60)} мин"


# ---- captcha --------------------------------------------------------------------
CAPTCHA_ITEMS = [
    ("🍎", "яблоко"), ("🚗", "машину"), ("🐱", "кота"), ("⚽", "мяч"), ("🌙", "луну"), ("🎸", "гитару"),
    ("🍕", "пиццу"), ("🐶", "собаку"), ("✈", "самолёт"), ("🌵", "кактус"), ("🎈", "шарик"), ("🍌", "банан"),
]


def make_captcha(rng: random.Random | None = None, n: int = 6) -> tuple[list[str], int, str]:
    """-> (emoji options, index of the right one, its name in accusative)."""
    rng = rng or random.SystemRandom()
    items = rng.sample(CAPTCHA_ITEMS, n)
    idx = rng.randrange(n)
    return [i[0] for i in items], idx, items[idx][1]
