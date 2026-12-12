import unittest
from unittest.mock import AsyncMock, Mock, patch

from telethon import errors, functions, types
from telethon.sessions import MemorySession

from mtproto_username import BotUsernameLookup


TOKEN = "10:mock_token"


class UsernameLookupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AsyncMock()
        self.client.is_connected = Mock(return_value=True)
        self.client.get_me.return_value = types.User(id=10, bot=True)
        constructor = patch("mtproto_username.TelegramClient", return_value=self.client)
        self.client_factory = constructor.start()
        self.addCleanup(constructor.stop)
        self.lookup = BotUsernameLookup(TOKEN, 42, "a" * 32)
        self.addAsyncCleanup(self.lookup.close)

    async def test_lazy_bot_login_accepts_only_human_user_results(self):
        self.assertIsNone(await self.lookup.resolve_id("invalid name"))
        self.client_factory.assert_not_called()
        self.client.return_value = types.contacts.ResolvedPeer(
            peer=types.PeerUser(25), chats=[], users=[types.User(id=25)]
        )
        self.assertEqual(await self.lookup.resolve_id("player"), 25)
        args, kwargs = self.client_factory.call_args
        self.assertIsInstance(args[0], MemorySession)
        self.assertFalse(kwargs["receive_updates"])
        self.client.start.assert_awaited_once_with(bot_token=TOKEN)
        request = self.client.await_args.args[0]
        self.assertIsInstance(request, functions.contacts.ResolveUsernameRequest)
        self.assertEqual(request.username, "player")
        self.client.return_value.users[0].bot = True
        self.assertIsNone(await self.lookup.resolve_id("player_bot"))
        self.client.start.assert_awaited_once()

    async def test_flood_wait_throttles_additional_requests(self):
        self.client.side_effect = errors.FloodWaitError(request=None, capture=60)
        self.assertIsNone(await self.lookup.resolve_id("player"))
        self.assertIsNone(await self.lookup.resolve_id("another_player"))
        self.client.assert_awaited_once()

    async def test_wrong_account_is_rejected_before_the_lookup(self):
        self.client.get_me.return_value = types.User(id=10, bot=False)
        self.assertIsNone(await self.lookup.resolve_id("player"))
        self.client.assert_not_awaited()
        self.client.disconnect.assert_awaited_once()
