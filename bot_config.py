"""Telegram identity of the bot's operator, shared by every owner-only feature."""

from collections.abc import Mapping
from os import environ
from pathlib import Path

from dotenv import dotenv_values


_OWNER_KEYS = (
    "BOT_OWNER_ID", "TELEGRAM_OWNER_ID", "OWNER_ID", "BOT_ADMIN_ID",
    "TELEGRAM_ADMIN_ID", "ADMIN_USER_ID", "ADMIN_ID", "CUSTOM_COMMAND_OWNER_ID",
    "CHARACTER_OWNER_ID",
)


def _configured_owner(values: Mapping[str, str | None]) -> int | None:
    for key in _OWNER_KEYS:
        raw = (values.get(key) or "").strip()
        if not raw:
            continue
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 19 or not 0 < int(raw) < 2**63:
            raise RuntimeError(f"{key} must be a positive numeric Telegram user ID")
        return int(raw)
    return None


# BotHost exports its variables before Python starts. A committed default keeps
# existing installations compatible when no owner variable was configured.
BOT_OWNER_ID = (
    _configured_owner(environ)
    or _configured_owner(dotenv_values(Path(__file__).with_name(".env"), interpolate=False))
    or 1980056841
)
