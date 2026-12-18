import time
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiohttp.test_utils import TestClient, TestServer
from arena_dev_panel import access
from arena_engine import level_from_total_xp
from arena_web import create_arena_app
from bot_config import BOT_OWNER_ID
from database import Database
from test_arena import TOKEN, signed


class ArenaDevPanelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=Database(':memory:');await self.db.connect();self.addAsyncCleanup(self.db.close)
        self.owner=BOT_OWNER_ID;self.guest=200001 if self.owner!=200001 else 200002
        for chat in (-100,-200):
            await self.db.upsert_chat(chat,'Dev')
            for user in (self.owner,self.guest):await self.db.upsert_user(chat,user,str(user),f'User {user}')

    async def change(self,action,value,*,chat=-100,nonce=None,**extra):
        return await access(self.db,chat,self.owner,dict(action=action,value=value,slot=1,
            nonce=nonce or uuid.uuid4().hex,confirm=True,**extra))

    async def test_progress_and_francs_scope(self):
        level=await self.change('level',20,expected=1)
        self.assertEqual(level['values']['level'],20)
        self.assertEqual(level_from_total_xp(level['values']['xp']),20)
        restored=await self.change('level',4,expected=20)
        self.assertEqual(level_from_total_xp(restored['values']['xp']),4)
        rank=await self.change('rank','S',expected='F')
        self.assertEqual(rank['values']['rank'],'S')
        await self.change('francs',5000,expected=0)
        await self.change('francs',255,expected=5000)
        self.assertEqual((await access(self.db,-100,self.owner))['values']['francs'],255)
        other=await access(self.db,-200,self.owner)
        self.assertEqual(other['values']['francs'],0)
        self.assertEqual((other['values']['level'],other['values']['rank']),(4,'S'))
        self.assertIn('francs',other['history'][0]['changes'])

    async def test_supply_retry_and_reject_forged_target(self):
        nonce=uuid.uuid4().hex
        await self.change('materials',12,rank='C',nonce=nonce)
        duplicate=await self.change('materials',12,rank='C',nonce=nonce)
        self.assertEqual(duplicate['values']['materials']['C'],12)
        with self.assertRaises(ValueError):await self.change('materials',14,rank='C',nonce=nonce)
        with self.assertRaises(ValueError):await self.change('materials',12,rank='C',target=self.guest)
        with self.assertRaises(ValueError):await self.change('francs',500,expected=100)
        with self.assertRaises(ValueError):await self.change('level',True,expected=1)
        with self.assertRaises(ValueError):await access(self.db,-100,self.guest)
        self.assertEqual((await self.change('potions',5))['values']['potions'],5)
        self.assertEqual(self.db.connection.execute('SELECT COUNT(*) FROM arena_dev_audit').fetchone()[0],2)

    async def test_block_changes_while_busy(self):
        row=await self.db.arena_offer(-100,self.owner,self.guest)
        with self.assertRaisesRegex(ValueError,'заверши'):await self.change('level',10,expected=1)
        await self.db.arena_setup(row['token'],self.owner,'cancel')
        self.assertEqual((await self.change('level',10,expected=1))['values']['level'],10)

    async def test_http_signed_owner_only(self):
        bot=SimpleNamespace(get_chat_member=AsyncMock(return_value=SimpleNamespace(status='member')))
        path='/api/arena-dev/-100'
        headers=lambda actor:{'X-Telegram-Init-Data':signed(user=actor,now=int(time.time()))}
        body=dict(action='francs',expected=0,value=999,confirm=True,slot=1,nonce=uuid.uuid4().hex)
        async with TestClient(TestServer(create_arena_app(self.db,bot,TOKEN))) as client:
            self.assertEqual((await client.get(path)).status,400)
            self.assertEqual((await client.get(path,headers=headers(self.guest))).status,403)
            self.assertEqual((await client.post(path,json=body,headers=headers(self.guest))).status,403)
            response=await client.get(path,headers=headers(self.owner))
            self.assertEqual(response.status,200,await response.text())
            self.assertIn('no-store',response.headers['Cache-Control'])
            response=await client.post(path,headers=headers(self.owner),json=body)
            self.assertEqual(response.status,200,await response.text())
            self.assertEqual((await response.json())['values']['francs'],999)
