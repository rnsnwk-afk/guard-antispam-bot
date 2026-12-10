from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: str
    notice_ttl: int        # seconds before bot notices in the group are removed
    welcome_ttl: int


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN не задан (см. .env.example)")
    return Config(
        bot_token=token,
        db_path=os.getenv("DB_PATH", "guard.db"),
        notice_ttl=int(os.getenv("NOTICE_TTL", "25")),
        welcome_ttl=int(os.getenv("WELCOME_TTL", "60")),
    )
