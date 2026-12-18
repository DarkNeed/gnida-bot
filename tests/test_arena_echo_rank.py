import json
import time
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiohttp.test_utils import TestClient, TestServer
from arena_web import create_arena_app
from test_arena import TOKEN, signed

from arena_echo_rank import DAILY, board, prize, registration, start
from database import Database
from leaderboards import MSK, rating_season


class EchoRanks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=Database(':memory:');await self.db.connect();self.addAsyncCleanup(self.db.close)
        self.now=int(time.time());self.clock=lambda:self.now
        for chat in (-100,-200):
            await self.db.upsert_chat(chat,'Арена')
            for actor in range(1,8):await self.db.upsert_user(chat,actor,str(actor),f'Игрок {actor}')

    async def enroll(self,actor,chat=-100):
        await registration(self.db,chat,actor,'join',clock=self.clock)

    async def match(self,target,chat=-100):
        return await start(self.db,chat,1,target,clock=self.clock)

    def settle(self,row,winner):
        state=json.loads(row['state_json']);state.update(winner=winner,finished=True)
        with self.db.connection:
            self.db._arena_finish_locked(row,state)
        return state['echo_result']

    async def test_registration_snapshot_global_challenge_and_atomic_payment(self):
        await self.enroll(1)
        with self.assertRaisesRegex(ValueError,'не участвует'):await self.match(2)
        await self.enroll(2,-200)
        with self.db.connection:
            self.db.connection.execute('UPDATE arena_echo_points SET rating=1800 WHERE actor=2')
        ladder=await board(self.db,1,clock=self.clock)
        self.assertTrue(ladder['registered']);self.assertEqual(ladder['own']['place'],2)
        self.assertEqual(ladder['entries'][0]['prize'],1000)
        row=await self.match(2)
        state=json.loads(row['state_json'])
        self.assertEqual(state['sides']['b']['controller_id'],0)
        self.assertEqual(state['rank_echo']['rating'],1800)
        self.assertFalse(self.db._arena_busy_locked(-200,2))
        result=self.settle(row,'a')
        self.assertGreater(result['delta'],0)
        self.assertEqual(result['francs'],1000)
        self.assertEqual(self.settle(row,'a'),result)
        points=dict(self.db.connection.execute('SELECT actor,rating FROM arena_echo_points'))
        self.assertEqual(points[2],1800)
        self.assertEqual(self.db.connection.execute('SELECT balance FROM franc_balances WHERE chat_id=-100 AND user_id=1').fetchone()[0],1000)
        with self.assertRaisesRegex(ValueError,'последние 24 часа'):await self.match(2,-200)
        with self.assertRaisesRegex(ValueError,'не открывает'):await self.db.arena_wasteland(-100,1,previous=row['token'])

    async def test_daily_limit_counts_attempts_and_withdrawal_hides_copy(self):
        self.now=int(datetime.now(MSK).replace(hour=12,minute=0,second=0,microsecond=0).timestamp())
        for actor in range(1,8):await self.enroll(actor)
        for target in range(2,2+DAILY):
            row=await self.match(target);result=self.settle(row,'b')
            self.assertLess(result['delta'],0);self.assertEqual(result['francs'],0)
        with self.assertRaisesRegex(ValueError,'Дневные попытки'):await self.match(7)
        ladder=await board(self.db,1,clock=self.clock);self.assertEqual(ladder['left'],0)
        await registration(self.db,-100,7,'exit',clock=self.clock)
        self.now+=int(timedelta(days=1).total_seconds())
        with self.assertRaisesRegex(ValueError,'не участвует'):await self.match(7)
        self.assertEqual((await board(self.db,1,clock=self.clock))['left'],DAILY)

    async def test_native_ai_and_surrender_through_real_battle(self):
        await self.enroll(1);await self.enroll(2)
        await self.db.arena_combat_settings(1,False)
        row=await self.match(2)
        state=json.loads(row['state_json'])
        self.assertEqual(state['sides']['b']['controller_id'],0)
        for _ in range(3):
            row=await self.db.arena_action(row['token'],1,row['revision'],'bum_punch')
            state=json.loads(row['state_json'])
            if any(e['side']=='b' for e in state['log']):break
        self.assertIn('rank_echo',state)
        self.assertTrue(any(e['side']=='b' for e in state['log']))
        row=await self.db.arena_action(row['token'],1,row['revision'],'surrender')
        result=json.loads(row['state_json'])['echo_result']
        self.assertEqual((result['season'],result['outcome'],result['francs']),(rating_season(self.now),'loss',0))

    def test_prize_bounds(self):
        self.assertEqual([prize(n) for n in (0,1000,1200,1700,1800,8000)],[200,200,400,900,1000,1000])

    async def test_mini_app_join_list_and_challenge(self):
        member=SimpleNamespace(status='member',user=SimpleNamespace(is_bot=False))
        bot=SimpleNamespace(get_chat_member=AsyncMock(return_value=member))
        async with TestClient(TestServer(create_arena_app(self.db,bot,TOKEN))) as client:
            await self.enroll(2)
            headers={'X-Telegram-Init-Data':signed(user=1,now=self.now)}
            response=await client.post('/api/menu/-100',headers=headers,json={'action':'rank_join','character_slot':1})
            self.assertEqual(response.status,200,await response.text())
            response=await client.get('/api/leaderboard/-100',headers=headers)
            board_data=await response.json()
            self.assertTrue(board_data['registered'])
            self.assertTrue(next(e for e in board_data['entries'] if e['actor_id']==2)['can_fight'])
            response=await client.post('/api/menu/-100',headers=headers,json={'action':'rank_fight','character_slot':1,'target':2})
            self.assertEqual(response.status,200,await response.text())
            data=(await response.json())['battle']
            self.assertEqual(data['state']['sides']['b']['name'],'Игрок 2 · ИИ')
            self.assertEqual(data['state']['rank_echo']['prize'],200)
