"""Time-limited Telegram command restrictions with group and bot-wide scopes."""

import html
import random
import re

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from bot_config import BOT_OWNER_ID
from database import Database
from handlers.admin_message_blocks import (
    GROUP_TYPES, BlockedAdminMessage, delete_blocked_admin_message, member_status,
)
from handlers.message_activity import USER_CONTENT
from parsing import format_duration, parse_duration_prefix, split_first


COMMAND = re.compile(
    r"^\s*[!/](?P<action>кастрировать|антик[ао]страция|"
    r"отрастить\s+пипирку|излечить\s+евнуха)(?:@(?P<bot>\w+))?(?:\s|$)",
    re.IGNORECASE,
)
DEFAULT_SECONDS = 12 * 60 * 60
RESTRICTION_MESSAGES = (
    "✂️ {name}, операция прошла успешно. Бот объявил тебе бойкот на {duration}.",
    "📦 Пипирка {name} сдана в камеру хранения. Забрать можно через {duration}.",
    "🪄 {name} получает звание «Евнух чата» на {duration}. Команды ушли на больничный.",
)


class BotCommandBlockMiddleware(BaseMiddleware):
    def __init__(self, database: Database) -> None:
        self.database = database
        self.admin_message_filter = BlockedAdminMessage(database)

    async def __call__(self, handler, event, data):
        user = event.from_user
        if not user or user.is_bot or user.id == BOT_OWNER_ID:
            return await handler(event, data)
        if isinstance(event, Message):
            # Service events (including successful payments) are not commands.
            if event.sender_chat or event.content_type not in USER_CONTENT:
                return await handler(event, data)
            chat_id = event.chat.id
        elif isinstance(event, CallbackQuery) and event.message:
            chat_id = event.message.chat.id
        else:
            chat_id = None

        if await self.database.bot_commands_restricted(chat_id, user.id):
            if isinstance(event, Message) and await self.admin_message_filter(event):
                await delete_blocked_admin_message(event, data["bot"])
            return None
        return await handler(event, data)


def register_bot_command_block_middleware(dispatcher, database: Database) -> None:
    middleware = BotCommandBlockMiddleware(database)
    for observer in (dispatcher.message, dispatcher.edited_message,
                     dispatcher.callback_query, dispatcher.inline_query):
        observer.outer_middleware(middleware)


def create_bot_command_block_router(database: Database) -> Router:
    router = Router(name="bot_command_blocks")

    async def resolve_target(message: Message, bot: Bot, token: str, *, restore: bool):
        if re.fullmatch(r"[0-9]{1,19}", token) and 0 < int(token) < 2**63:
            user_id = int(token)
            if restore or message.chat.type == "private" or user_id in {BOT_OWNER_ID, bot.id}:
                return user_id, token
        elif message.chat.type != "private" and re.fullmatch(r"@[a-zA-Z0-9_]{1,32}", token):
            rows = await database.users_by_username(message.chat.id, token)
            if len(rows) != 1:
                raise ValueError("Не нашёл однозначный @ник в чате. Ответь на сообщение или укажи Telegram ID.")
            user_id = int(rows[0]["user_id"])
        else:
            raise ValueError("Ответь на сообщение игрока или укажи его Telegram ID. В группе можно указать @ник.")

        try:
            member = await bot.get_chat_member(message.chat.id, user_id)
        except (TelegramAPIError, TimeoutError) as error:
            raise ValueError("Не удалось проверить игрока в этом чате.") from error
        status = member_status(member)
        if not restore and (status in {"left", "kicked"} or
                            (status == "restricted" and not member.is_member)):
            raise ValueError("Игрок должен состоять в этом чате.")
        if token.startswith("@") and (member.user.username or "").casefold() != token[1:].casefold():
            raise ValueError("Ник игрока изменился. Ответь на сообщение или укажи Telegram ID.")
        return member.user.id, member.user.full_name

    @router.message(F.text.regexp(COMMAND) | F.caption.regexp(COMMAND))
    async def change_bot_command_block(message: Message, bot: Bot) -> None:
        actor = message.from_user
        if not actor or actor.is_bot or message.sender_chat:
            return
        text = message.text or message.caption or ""
        match = COMMAND.match(text)
        if not match:
            return
        owner = actor.id == BOT_OWNER_ID
        group = message.chat.type in GROUP_TYPES
        if not group and not (owner and message.chat.type == "private"):
            return
        addressed_bot = match["bot"]
        if addressed_bot and addressed_bot.casefold() != ((await bot.me()).username or "").casefold():
            return
        if not owner:
            try:
                member = await bot.get_chat_member(message.chat.id, actor.id)
            except (TelegramAPIError, TimeoutError):
                return
            if member_status(member) not in {"administrator", "creator"}:
                return

        restore = match["action"].casefold() != "кастрировать"
        payload = text[match.end():].strip()
        reply = message.reply_to_message
        try:
            if reply and reply.from_user and not reply.sender_chat:
                target_id, name = reply.from_user.id, reply.from_user.full_name
            else:
                token, payload = split_first(payload)
                target_id, name = await resolve_target(message, bot, token, restore=restore)
            if target_id in {BOT_OWNER_ID, bot.id}:
                await message.answer("✂️ Эти ножницы на владельца бота и самого бота не действуют.")
                return

            if restore:
                if payload:
                    raise ValueError("Укажи только игрока или ответь командой на его сообщение.")
                changed = await database.restore_bot_commands(
                    message.chat.id if group else 0, target_id, include_global=owner,
                )
                if changed and await database.bot_commands_restricted(message.chat.id, target_id):
                    await message.answer("Ограничение этой группы снято. Ещё действует ограничение владельца бота.")
                elif changed:
                    await message.answer(f"🌱 Пипирка восстановлена. Ограничение для {name} снято.", parse_mode=None)
                else:
                    await message.answer("Здесь у этого игрока нет активного ограничения, которое ты можешь снять.")
                return

            duration, remainder = parse_duration_prefix(payload, min_seconds=1)
            if payload and (duration is None or remainder):
                raise ValueError("Укажи срок, например 5 мин. Без срока блокировка действует 12 часов.")
            seconds = duration.seconds if duration else DEFAULT_SECONDS
            await database.restrict_bot_commands(0 if owner else message.chat.id, target_id, seconds)
            label = f'<a href="tg://user?id={target_id}">{html.escape(name)}</a>'
            flavor = random.choice(RESTRICTION_MESSAGES).format(name=label, duration=format_duration(seconds))
            await message.answer(flavor + (" Во всех чатах." if owner else " В этом чате."), parse_mode="HTML")
        except ValueError as error:
            await message.answer(str(error), parse_mode=None)

    return router
