import os
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiogram import Bot, Dispatcher
from aiogram.methods import DeleteMessage, GetChatMember, SendMessage
from aiogram.types import Update

from bot_config import BOT_OWNER_ID, _configured_owner
from database import Database
from handlers.admin_message_blocks import create_admin_message_block_router
from handlers.bot_command_blocks import (
    create_bot_command_block_router, register_bot_command_block_middleware,
)
from handlers.routes import create_router


CHAT = -1001
OTHER_CHAT = -1002
ADMIN = 701
PLAYER = 702
BOT_ID = 10


class OwnerConfigTests(unittest.TestCase):
    def test_owner_alias_priority_and_invalid_setting(self):
        self.assertEqual(_configured_owner({"BOT_OWNER_ID": " 72 ", "ADMIN_ID": "71"}), 72)
        self.assertEqual(_configured_owner({"BOT_OWNER_ID": "", "OWNER_ID": "71"}), 71)
        with self.assertRaisesRegex(RuntimeError, "BOT_OWNER_ID"):
            _configured_owner({"BOT_OWNER_ID": "@my_user", "ADMIN_ID": "71"})

    def test_owner_is_loaded_from_environment_at_startup(self):
        config_path = Path(__file__).resolve().parents[1] / "bot_config.py"
        with patch.dict(os.environ, {"BOT_OWNER_ID": "76001006", "ADMIN_ID": "71"}):
            settings = runpy.run_path(str(config_path))
        self.assertEqual(settings["BOT_OWNER_ID"], 76001006)


class BotCommandBlockTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.database = Database(Path(folder.name) / "blocks.sqlite3")
        await self.database.connect()
        self.addAsyncCleanup(self.database.close)
        self.clock = 1_800_000_000
        timing = patch("database.utc_timestamp", side_effect=lambda: self.clock)
        timing.start()
        self.addCleanup(timing.stop)

        self.bot = Bot(token=f"{BOT_ID}:test")
        self.addAsyncCleanup(self.bot.session.close)
        self.dispatcher = Dispatcher()
        register_bot_command_block_middleware(self.dispatcher, self.database)
        self.dispatcher.include_router(create_admin_message_block_router(self.database))
        self.dispatcher.include_router(create_bot_command_block_router(self.database))
        self.dispatcher.include_router(create_router(self.database))
        self.buttons = []
        self.inline_players = []

        @self.dispatcher.callback_query()
        async def callback_probe(callback):
            self.buttons.append(callback.from_user.id)

        @self.dispatcher.inline_query()
        async def inline_probe(query):
            self.inline_players.append(query.from_user.id)

        await self.database.save_custom_command(
            CHAT, "Пример", "кастомный пример", 0, 100,
            ["Ответ кастомной команды"], [], None, BOT_OWNER_ID,
        )
        self.requests = []
        transport = patch.object(Bot, "__call__", autospec=True, side_effect=self.telegram_request)
        transport.start()
        self.addCleanup(transport.stop)
        self.serial = 0

    async def telegram_request(self, bot, method, **kwargs):
        self.requests.append(method)
        if isinstance(method, GetChatMember):
            status = "administrator" if method.user_id == ADMIN and method.chat_id == CHAT else "member"
            return SimpleNamespace(status=status, user=SimpleNamespace(
                id=method.user_id, username="test_player", full_name="Игрок",
            ))
        return None

    def message(self, actor, chat):
        return dict(
            message_id=self.serial, date=self.clock,
            chat=dict(id=chat, type="private" if chat > 0 else "supergroup"),
            **{"from": dict(id=actor, is_bot=False, first_name=f"Игрок {actor}")},
        )

    async def send(self, actor, text, *, chat=CHAT, target=None, edited=False):
        self.serial += 1
        message = dict(self.message(actor, chat), text=text)
        if target is not None:
            message["reply_to_message"] = dict(self.message(target, chat), text="сообщение игрока")
            message["reply_to_message"]["message_id"] -= 1
        event = "edited_message" if edited else "message"
        await self.dispatcher.feed_update(
            self.bot, Update.model_validate(dict(update_id=self.serial, **{event: message}))
        )

    async def press(self, actor, chat):
        self.serial += 1
        message = self.message(BOT_ID, chat)
        update = dict(
            update_id=self.serial,
            callback_query={
                "id": str(self.serial), "chat_instance": str(chat),
                "from": self.message(actor, chat)["from"], "message": message,
                "data": "test_restriction",
            },
        )
        await self.dispatcher.feed_update(self.bot, Update.model_validate(update))

    async def inline(self, actor):
        self.serial += 1
        await self.dispatcher.feed_update(self.bot, Update.model_validate({
            "update_id": self.serial,
            "inline_query": {
                "id": str(self.serial), "from": self.message(actor, CHAT)["from"],
                "query": "play", "offset": "", "chat_type": "supergroup",
            },
        }))

    def answers(self):
        return [method.text for method in self.requests if isinstance(method, SendMessage)]

    async def test_admin_restriction_blocks_phrase_custom_command_and_buttons_in_its_chat(self):
        await self.send(ADMIN, "!кастрировать 5 мин", target=PLAYER)
        self.assertIn("5 мин.", self.answers()[0])
        self.requests.clear()
        await self.send(PLAYER, "хуйло")
        await self.send(PLAYER, "кастомный пример")
        await self.press(PLAYER, CHAT)
        self.assertEqual(self.requests, [])
        self.assertEqual(self.buttons, [])
        await self.press(PLAYER, OTHER_CHAT)
        await self.inline(PLAYER)
        await self.send(PLAYER, "хуйло", chat=OTHER_CHAT)
        self.assertEqual(self.buttons, [PLAYER])
        self.assertEqual(self.inline_players, [PLAYER])
        self.assertEqual(self.answers(), ["сам хуйло"])

        self.clock += 300
        await self.send(PLAYER, "кастомный пример")
        await self.send(PLAYER, "хуйло")
        self.assertEqual(self.answers()[1:], ["Ответ кастомной команды", "сам хуйло"])

    async def test_owner_global_default_persists_and_group_admin_cannot_lift_it(self):
        await self.send(BOT_OWNER_ID, "/кастрировать", target=PLAYER)
        self.assertIn("12 ч.", self.answers()[0])
        active = await self.database.bot_commands_restricted(PLAYER, PLAYER)
        self.assertTrue(active)
        await self.database.close()
        await self.database.connect()

        for chat in (CHAT, OTHER_CHAT, PLAYER):
            await self.press(PLAYER, chat)
        await self.inline(PLAYER)
        self.assertEqual(self.buttons, [])
        self.assertEqual(self.inline_players, [])
        await self.send(ADMIN, "/антикострация", target=PLAYER)
        self.assertTrue(await self.database.bot_commands_restricted(CHAT, PLAYER))
        self.clock += 12 * 60 * 60 - 1
        self.assertTrue(await self.database.bot_commands_restricted(OTHER_CHAT, PLAYER))
        self.clock += 1
        await self.press(PLAYER, PLAYER)
        self.assertEqual(self.buttons, [PLAYER])

    async def test_only_admins_apply_restrictions_and_owner_is_immune(self):
        await self.send(PLAYER, "!кастрировать 5 мин", target=ADMIN)
        await self.send(ADMIN, "!кастрировать 5 мин", target=BOT_OWNER_ID)
        await self.send(ADMIN, "!кастрировать 5 мин", target=PLAYER, chat=OTHER_CHAT)
        for target in (ADMIN, BOT_OWNER_ID, PLAYER):
            self.assertFalse(await self.database.bot_commands_restricted(CHAT, target))
            self.assertFalse(await self.database.bot_commands_restricted(OTHER_CHAT, target))
        self.assertEqual(len(self.answers()), 1)

        await self.database.restrict_bot_commands(0, BOT_OWNER_ID, 3600)
        await self.database.block_admin_messages(CHAT, BOT_OWNER_ID, 1234)
        await self.send(BOT_OWNER_ID, "хуйло")
        self.assertEqual(self.answers()[-1], "сам хуйло")

    async def test_restore_aliases_address_local_and_global_scope(self):
        bad = "!кастрировать вчера"
        await self.send(ADMIN, bad, target=PLAYER)
        self.assertFalse(await self.database.bot_commands_restricted(CHAT, PLAYER))
        for command in ("/антикострация", "/отрастить пипирку", "/излечить евнуха"):
            await self.send(ADMIN, "!кастрировать 5 мин", target=PLAYER)
            self.assertTrue(await self.database.bot_commands_restricted(CHAT, PLAYER))
            await self.send(ADMIN, command, target=PLAYER)
            self.assertFalse(await self.database.bot_commands_restricted(CHAT, PLAYER))

        await self.send(BOT_OWNER_ID, f"/кастрировать {PLAYER}", chat=BOT_OWNER_ID)
        await self.send(BOT_OWNER_ID, f"/излечить евнуха {PLAYER}", chat=BOT_OWNER_ID)
        self.assertFalse(await self.database.bot_commands_restricted(CHAT, PLAYER))

    async def test_admin_message_deletion_still_works_during_command_restriction(self):
        await self.database.block_admin_messages(CHAT, PLAYER, BOT_OWNER_ID)
        await self.send(BOT_OWNER_ID, "/кастрировать", target=PLAYER)
        await self.send(PLAYER, "кастомный пример", edited=True)
        self.assertEqual(sum(isinstance(method, DeleteMessage) for method in self.requests), 1)
