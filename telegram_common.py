"""Small Telegram adapter helpers shared by route modules and the Mini App."""

import re

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, User


def message_content(message: Message) -> str:
    """Return user-entered content for both plain and media messages."""
    return message.text or message.caption or ""


def text_or_caption_regexp(pattern: re.Pattern[str], *, mode: str | None = None):
    """Build an aiogram filter that applies the same regexp to text and captions."""
    if mode is None:
        return F.text.regexp(pattern) | F.caption.regexp(pattern)
    return F.text.regexp(pattern, mode=mode) | F.caption.regexp(pattern, mode=mode)


def display_name(user: User) -> str:
    return user.full_name or user.username or str(user.id)


async def require_member(bot, chat: int, user: int):
    try:
        member = await bot.get_chat_member(chat, user)
    except TelegramAPIError as error:
        raise ValueError("Не удалось проверить участие в чате.") from error
    status = member.status.value if hasattr(member.status, "value") else member.status
    if status in {"left", "kicked"} or (
        status == "restricted" and not member.is_member
    ):
        raise ValueError("Арена доступна только участникам этого чата.")
    return member
