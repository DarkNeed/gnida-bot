"""On-demand username lookup authenticated as the existing Telegram bot."""

import asyncio
import logging
import re
from os import getenv
from time import monotonic

from telethon import TelegramClient, errors, functions, types
from telethon.sessions import MemorySession


log = logging.getLogger(__name__)
USERNAME = re.compile(r"[a-zA-Z0-9_]{1,32}")


class BotUsernameLookup:
    def __init__(self, token: str, api_id: int, api_hash: str):
        self._token = token
        self._bot_id = int(token.partition(":")[0])
        self._api_id = api_id
        self._api_hash = api_hash
        self._client = None
        self._authorized = False
        self._lock = asyncio.Lock()
        self._retry_at = 0.0

    @classmethod
    def from_env(cls, token: str):
        api_id = getenv("TELEGRAM_MTPROTO_API_ID", "").strip()
        api_hash = getenv("TELEGRAM_MTPROTO_API_HASH", "").strip()
        if not api_id and not api_hash:
            return None
        if (not re.fullmatch(r"[0-9]{1,10}", api_id)
                or not 0 < int(api_id) < 2**31
                or not re.fullmatch(r"[0-9a-fA-F]{32}", api_hash)):
            log.warning("MTProto username lookup disabled: check TELEGRAM_MTPROTO_API_ID and TELEGRAM_MTPROTO_API_HASH")
            return None
        return cls(token, int(api_id), api_hash)

    async def resolve_id(self, username: str) -> int | None:
        if not USERNAME.fullmatch(username):
            return None
        try:
            async with asyncio.timeout(5):
                async with self._lock:
                    if monotonic() < self._retry_at:
                        return None
                    return await self._resolve_id(username)
        except TimeoutError:
            return None

    async def _resolve_id(self, username: str) -> int | None:
        if self._client is None:
            self._client = TelegramClient(
                MemorySession(), self._api_id, self._api_hash,
                receive_updates=False, request_retries=0, connection_retries=0,
                flood_sleep_threshold=0, raise_last_call_error=True,
            )
        try:
            if not self._authorized or not self._client.is_connected():
                await self._client.start(bot_token=self._token)
                me = await self._client.get_me()
                if not me or not me.bot or me.id != self._bot_id:
                    await self._client.disconnect()
                    self._retry_at = float("inf")
                    log.error("MTProto username lookup disabled: unexpected account")
                    return None
                self._authorized = True
            result = await self._client(functions.contacts.ResolveUsernameRequest(username))
        except (errors.UsernameNotOccupiedError, errors.UsernameInvalidError):
            return None
        except errors.FloodWaitError as error:
            self._retry_at = monotonic() + error.seconds
            log.warning("MTProto username lookup paused for %s seconds", error.seconds)
            return None
        except (errors.RPCError, OSError, ValueError) as error:
            self._retry_at = monotonic() + 30
            log.warning("MTProto username lookup unavailable (%s)", type(error).__name__)
            return None
        if isinstance(result.peer, types.PeerUser):
            for user in result.users:
                if isinstance(user, types.User) and user.id == result.peer.user_id and not user.bot:
                    return user.id
        return None

    async def close(self) -> None:
        async with self._lock:
            if self._client is not None:
                await self._client.disconnect()
                self._client = None
                self._authorized = False
