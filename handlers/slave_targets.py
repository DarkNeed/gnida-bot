"""Telegram identity checks for the chat-scoped ownership commands."""

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest


async def chat_user_if_available(bot, chat, user_id):
    """Look up a recorded player, including players who have left the chat."""
    try:
        member = await bot.get_chat_member(chat, user_id)
    except TelegramBadRequest as error:
        if any(reason in error.message.casefold() for reason in (
            "user not found", "member not found", "user_not_participant", "participant_id_invalid",
        )):
            return None
        raise ValueError("Не удалось проверить пользователя в Telegram.") from error
    except TelegramAPIError as error:
        raise ValueError("Не удалось проверить пользователя в Telegram.") from error
    return getattr(member, "user", None)


async def resolve_slave_username(database, bot, chat, token, lookup, *, recipient=False):
    from telegram_common import require_member

    async def verified_member(user_id):
        try:
            return (await require_member(bot, chat, user_id)).user
        except ValueError as error:
            raise ValueError(f"Не удалось подтвердить, что {token} состоит в этом чате.") from error

    username = token[1:].casefold()
    row = await database.resolve_user(chat, token)
    if row:
        user_id = int(row["user_id"])
        if recipient:
            user = await verified_member(user_id)
        else:
            user = await chat_user_if_available(bot, chat, user_id)
            if user is None:
                # The ownership transaction still checks that this ID is owned in this chat.
                return user_id, str(row["display_name"])
        if (user.username or "").casefold() != username:
            raise ValueError("Тег участника изменился. Используй его ID или обновлённый тег.")
    else:
        user_id = await lookup.resolve_id(username) if lookup else None
        if user_id is None:
            raise ValueError(f"Не найден {token} в этом чате. Используй Telegram ID или ответ на сообщение.")
        user = await verified_member(user_id)
    if user.id != user_id:
        raise ValueError("Не удалось подтвердить пользователя в чате.")
    if user.is_bot:
        raise ValueError("Команду нельзя применить к боту.")
    name = user.full_name or user.username or str(user_id)
    await database.upsert_user(chat, user_id, user.username, name, touch=False)
    return user_id, name
