import asyncio
import io
import json
import secrets
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

import test_arena
import test_guild
from arena_equipment import CATALOG, EXCLUSIVE_BIOMES, public_item
from arena_web import create_arena_app
from cults import FOUND_COST, LEVELS, WEEK_LIMIT, shop
from cult_web import normalize_emblem
from handlers.cults import create_cult_router


class CultTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_arena.ArenaStoreTests.asyncSetUp
    asyncTearDown = test_arena.ArenaStoreTests.asyncTearDown
    chat = -100

    def seed(self, actor=10, chat=None):
        self.db._add_francs_locked(self.chat if chat is None else chat, actor, FOUND_COST + 2000)
        self.db.connection.commit()

    async def create(self, actor=10, *, side='light', direction='craft', name='Братство', chat=None):
        chat = self.chat if chat is None else chat
        self.seed(actor, chat)
        return await self.db.cult_action(chat, actor, dict(op='create', name=name, patron='Тун Тун Сахур',
            dogmas='Не трогать табурет.', description='Говорит из тишины.', side=side, direction=direction))

    async def go(self, cult, op, actor=10, **extras):
        return await self.db.cult_action(self.chat, actor, dict(op=op, cult=cult, **extras))

    async def test_cult_permissions_and_isolation(self):
        state = await self.create()
        cult = state['cult']['id']
        self.assertEqual((state['cult']['patron'], state['francs'], state['mine']['role']), ('Тун Тун Сахур', 2000, 'founder'))
        self.assertFalse(state['directory'])
        with self.assertRaisesRegex(ValueError, 'Набор закрыт'):
            await self.go(cult, 'join', actor=20)
        await self.db.cult_invite(self.chat, 10, 20)
        with self.assertRaisesRegex(ValueError, 'Набор закрыт'):
            await self.go(cult, 'join', actor=30)
        invited = await self.db.cult_view(self.chat, 20, cult)
        self.assertTrue(invited['cult']['invited'])
        self.assertEqual(invited['members'], [])
        self.assertEqual(invited['shop'], [])
        await self.go(cult, 'join', actor=20)
        with self.assertRaisesRegex(ValueError, 'основателю'):
            await self.go(cult, 'edit', actor=20, name='Украден', patron='…')
        await self.go(cult, 'appoint', target=20)
        await self.go(cult, 'recruit', actor=20, open=True)
        outsider = await self.go(cult, 'join', actor=30)
        self.assertEqual(outsider['cult']['member_count'], 3)
        await self.go(cult, 'transfer', target=20)
        self.assertEqual((await self.db.cult_view(self.chat, 20))['mine']['role'], 'founder')
        await self.go(cult, 'leave')
        self.assertIsNone((await self.db.cult_view(self.chat, 10))['mine'])
        state = await self.create(side='dark', direction='war', chat=-200)
        self.assertEqual(state['cult']['side'], 'dark')
        with self.assertRaisesRegex(ValueError, 'не существует'):
            await self.db.cult_view(-200, 10, cult)

    async def test_weekly_contributions_and_shop_are_atomic(self):
        state = await self.create()
        cult = state['cult']['id']
        wallet = self.db._forge_wallet_locked(self.chat, 10)
        wallet['pages']['common'] = 20
        self.db._forge_save_wallet_locked(self.chat, 10, wallet)
        self.db.connection.commit()
        nonce = secrets.token_hex(16)
        state = await self.go(cult, 'donate', quantity=10, nonce=nonce)
        self.assertEqual((state['mine']['balance'], state['cult']['xp'], state['weekly']['pages']), (20, 20, 10))
        self.assertEqual((await self.go(cult, 'donate', quantity=10, nonce=nonce))['cult']['xp'], 20)
        with self.assertRaisesRegex(ValueError, 'недельный лимит'):
            await self.go(cult, 'donate', quantity=1, nonce=secrets.token_hex(16))
        with self.assertRaisesRegex(ValueError, 'ещё не открыт'):
            await self.go(cult, 'buy', item='pages', nonce=secrets.token_hex(16))
        ticket = secrets.token_hex(16)
        duplicate = await asyncio.gather(*(self.go(cult, 'buy', item='bandage', nonce=ticket) for _ in range(2)))
        self.assertEqual([s['mine']['balance'] for s in duplicate], [15, 15])
        self.assertEqual(self.db.connection.execute("SELECT quantity FROM guild_bag WHERE actor_id=10 AND item='bandage'").fetchone()[0], 1)
        with self.db.connection:
            for _ in range(20):
                self.db._cult_award_locked(self.chat, 10, 'guild')
        state = await self.db.cult_view(self.chat, 10)
        self.assertEqual(state['weekly']['earned'], WEEK_LIMIT)
        self.assertEqual(state['cult']['xp'], WEEK_LIMIT)
        with patch('cults.time.time', return_value=time.time() + 7 * 86400), self.db.connection:
            self.assertEqual(self.db._cult_award_locked(self.chat, 10, 'forge'), 5)
        self.assertEqual(self.db._forge_wallet_locked(self.chat, 10)['pages']['common'], 10)

    async def test_sides_directions_and_relic(self):
        light = await self.create(direction='secret')
        dark = await self.create(20, side='dark', direction='war', name='Лунные сборщики')
        locked = dark['cult']['id']
        for state, kinds, expected in [(light, ('guild', 'raid'), (11, 8)), (dark, ('raid', 'guild'), (12, 7))]:
            actor = state['actor']
            with self.db.connection:
                self.assertEqual(tuple(self.db._cult_award_locked(self.chat, actor, k) for k in kinds), expected)
                self.assertEqual(self.db._cult_award_locked(self.chat, actor, 'raid', started=1), 0)
        self.assertNotEqual(shop('light', 'secret'), shop('dark', 'war'))
        self.assertNotEqual(shop('dark', 'craft'), shop('dark', 'war'))
        self.db.connection.execute('UPDATE cults SET xp=? WHERE id=?', (LEVELS[-1], locked))
        self.db.connection.execute('UPDATE cult_members SET balance=300 WHERE cult=?', (locked,))
        self.db.connection.commit()
        state = await self.go(locked, 'buy', actor=20, item='cult_eclipse', nonce=secrets.token_hex(16))
        self.assertTrue(state['shop'][-1]['owned'])
        self.assertEqual(state['mine']['balance'], 150)
        item = json.loads(self.db.connection.execute('SELECT data FROM gear_items WHERE actor=20').fetchone()[0])
        self.assertIn(CATALOG[item['key']]['biome'], EXCLUSIVE_BIOMES)
        self.assertFalse(public_item(item)['sellable'])
        with self.assertRaisesRegex(ValueError, 'уже получена'):
            await self.go(locked, 'buy', actor=20, item='cult_eclipse', nonce=secrets.token_hex(16))

    async def test_web_emblem_auth_and_chat_commands(self):
        state = await self.create()
        cult = state['cult']['id']
        image = io.BytesIO()
        Image.new('RGBA', (256, 80), 'red').save(image, 'PNG')
        blob = image.getvalue()
        self.assertEqual(Image.open(io.BytesIO(normalize_emblem(blob))).size, (192, 60))
        path = f'/api/cult/{self.chat}/emblem/{cult}'
        headers = lambda actor: {'X-Telegram-Init-Data': test_arena.signed(actor, int(time.time()))}
        async with TestClient(TestServer(create_arena_app(self.db, self.bot, test_arena.TOKEN))) as client:
            self.assertEqual((await client.get('/cults')).status, 200)
            self.assertEqual((await client.get(path)).status, 400)
            self.assertEqual((await client.put(path, data=blob, headers={**headers(20), 'Content-Type':'image/png'})).status, 400)
            response = await client.put(path, data=blob, headers={**headers(10), 'Content-Type':'image/png'})
            self.assertEqual(response.status, 200, await response.text())
            self.assertEqual((await response.json())['cult']['emblem_version'], 1)
            self.assertEqual((await client.get(path, headers=headers(20))).content_type, 'image/webp')
            response = await client.delete(path, headers=headers(10))
            self.assertEqual((await response.json())['cult']['emblem_version'], 0)
        handler = create_cult_router(self.db, self.bot, 'TestBot', True).message.handlers[0].callback
        msg = SimpleNamespace(text='/культ позвать', caption=None, chat=SimpleNamespace(type='supergroup', id=self.chat),
                              from_user=SimpleNamespace(id=10, is_bot=False), reply=AsyncMock(),
                              reply_to_message=SimpleNamespace(from_user=SimpleNamespace(id=20, is_bot=False)))
        self.bot.send_message = AsyncMock()
        await handler(msg)
        args, kwargs = self.bot.send_message.await_args
        self.assertEqual(args[0], 20)
        self.assertIn('Тун Тун Сахур', args[1])
        self.assertTrue(kwargs['reply_markup'].inline_keyboard[0][0].url.endswith(f'cult_{self.chat}_{cult}'))

    async def test_open_recruitment_never_messages_the_group(self):
        state = await self.create()
        ident = state['cult']['id']
        handler = create_cult_router(self.db, self.bot, 'TestBot', True).message.handlers[0].callback
        msg = SimpleNamespace(text='/культ набор', caption=None, chat=SimpleNamespace(type='supergroup', id=self.chat),
                              from_user=SimpleNamespace(id=20, is_bot=False), reply=AsyncMock(), answer=AsyncMock())
        self.bot.send_message = AsyncMock()
        await handler(msg)
        self.bot.send_message.assert_not_awaited()
        msg.from_user.id = 10
        await handler(msg)
        await handler(msg)
        self.bot.send_message.assert_awaited_once()
        self.assertEqual(self.bot.send_message.await_args.args[0], 10)
        msg.answer.assert_not_awaited()
        msg.reply.assert_not_awaited()
        self.assertEqual((await self.db.cult_view(self.chat, 20))['directory'][0]['id'], ident)

    async def test_wallpaper_owner_upload_size_delete_and_cache_version(self):
        cult = (await self.create())['cult']['id']
        async with TestClient(TestServer(create_arena_app(self.db, self.bot, test_arena.TOKEN))) as client:
            image = io.BytesIO()
            Image.new('RGB', (1800, 900), 'darkblue').save(image, 'JPEG')
            data = image.getvalue()
            path = f'/api/cult/{self.chat}/wallpaper/{cult}'
            headers = lambda actor: {'X-Telegram-Init-Data': test_arena.signed(actor, int(time.time())), 'Content-Type':'image/jpeg'}
            self.assertEqual((await client.put(path, data=data, headers=headers(20))).status, 400)
            self.assertEqual((await client.put(path, data=io.BytesIO(b'\0'*(2*1024*1024+1)), headers=headers(10))).status, 400)
            response = await client.put(path, data=data, headers=headers(10))
            self.assertEqual(response.status, 200, await response.text())
            first_version = (await response.json())['cult']['wallpaper_version']
            response = await client.get(path, headers=headers(20))
            self.assertEqual(response.status, 200)
            with Image.open(io.BytesIO(await response.read())) as image:
                self.assertEqual(image.size, (1440, 720))
            self.assertEqual((await client.delete(path, headers=headers(20))).status, 400)
            response = await client.delete(path, headers=headers(10))
            self.assertEqual((await response.json())['cult']['wallpaper_version'], 0)
            self.assertEqual((await client.get(path, headers=headers(10))).status, 404)
            response = await client.put(path, data=data, headers=headers(10))
            self.assertGreater((await response.json())['cult']['wallpaper_version'], first_version)


class CultActivityTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_guild.GuildTests.asyncSetUp
    asyncTearDown = test_guild.GuildTests.asyncTearDown
    start = test_guild.GuildTests.start
    create = test_guild.GuildTests.create
    win_room = test_guild.GuildTests.win_room
    seed = CultTests.seed
    found = CultTests.create
    go = CultTests.go
    chat = -100

    async def test_native_guild_victory_counts_team_and_not_late_membership(self):
        cult = (await self.found(direction='secret'))['cult']['id']
        await self.go(cult, 'recruit', open=True)
        await self.go(cult, 'join', actor=20)
        run = await self.start('c_hunt', party=True)
        result = await self.win_room(run)
        self.assertEqual(result['results']['10']['cult_contribution'], 13)
        self.assertEqual(result['results']['20']['cult_contribution'], 13)
        self.assertEqual((await self.db.cult_view(self.chat, 10))['cult']['xp'], 26)
        run = await self.start('d_hunt', party=True)
        await self.go(cult, 'leave', actor=20)
        await self.go(cult, 'join', actor=20)
        result = await self.win_room(run)
        self.assertEqual(result['results']['10']['cult_contribution'], 11)
        self.assertEqual(result['results']['20']['cult_contribution'], 0)

    async def test_finalize_raid_and_forge_with_replay_protection(self):
        from arena_forge import FORGE_RULES
        from arena_raid_engine import finish_if_needed

        await self.found(side='dark', direction='war')
        row = await self.db.arena_raid_create(self.chat, 10, 'lei_heng', silent=True)
        row = await self.db.arena_raid_setup(row['token'], 10, 'start')
        with self.db.connection:
            combat = json.loads(row['data_json'])
            combat['boss']['hp'] = 0
            combat['players']['10']['manual_turns'] = 2
            self.assertTrue(finish_if_needed(combat))
            self.db._raid_finish_locked(row, combat)
        self.assertEqual(combat['rewards']['10']['cult_contribution'], 12)
        with self.assertRaisesRegex(ValueError, 'уже закрыт'):
            self.db._raid_finish_locked(row, combat)
        wallet = self.db._forge_wallet_locked(self.chat, 10)
        wallet['pages']['common'] = FORGE_RULES['common']['craft_pages']
        self.db._forge_save_wallet_locked(self.chat, 10, wallet)
        self.db.connection.commit()
        view = await self.db.arena_forge_view(self.chat, 10)
        request = dict(operation='craft', nonce=secrets.token_hex(16), confirm=True, kind='skill', rarity='common',
                       revision=view['revision'], catalog_revision=view['catalog_revision'])
        notice = await self.db.arena_forge_action(self.chat, 10, request)
        self.assertIn('Культ: +3 вклада', notice)
        self.assertEqual(await self.db.arena_forge_action(self.chat, 10, request), notice)
        self.assertEqual((await self.db.cult_view(self.chat, 10))['cult']['xp'], 15)
