"""Real arena routes and SQLite settlement with disposable, signed test users."""
import asyncio
from datetime import date
import json
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

from arena_engine import xp_for_next_level
from arena_web import create_arena_app
from database import Database
from handlers.raids import RaidPublisher
import arena_winter_store as winter
from test_arena import TOKEN, signed

CHAT = -1001234567890


class WinterLiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db=Database(Path(folder.name)/'live-test.sqlite3')
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        override=patch.dict('os.environ',{'ARENA_WINTER_EVENT':'1'})
        override.start()
        self.addCleanup(override.stop)
        self.year=winter.season()
        await self.db.upsert_chat(CHAT,'Ёлочная площадь')
        for actor in (10,20,30):
            await self.db.upsert_user(CHAT,actor,None,f'Боец {actor}')
            self.db._arena_profile_locked(CHAT,actor,True)
            xp=sum(xp_for_next_level(i) for i in range(1,20))
            self.db.connection.execute('''UPDATE personal_profiles SET xp=?,level=20,class_id='warrior',
                progression_level=20,progression_pending_level=0 WHERE user_id=?''',(xp,actor))
        self.db.connection.commit()
        self.bot=SimpleNamespace(
            get_chat_member=AsyncMock(return_value=SimpleNamespace(
                status='member',user=SimpleNamespace(is_bot=False))),
            get_user_profile_photos=AsyncMock(return_value=SimpleNamespace(photos=[])),
            send_message=AsyncMock(return_value=SimpleNamespace(message_id=201)),
            edit_message_text=AsyncMock(),
        )
        self.publisher=RaidPublisher(self.db,self.bot,'WinterFixtureBot')
        self.http=TestClient(TestServer(create_arena_app(self.db,self.bot,TOKEN,
            raid_changed=self.publisher.changed,rp_publisher=self.publisher)))
        await self.http.start_server()
        self.addAsyncCleanup(self.http.close)

    def headers(self,actor=10):
        return {'X-Telegram-Init-Data':signed(actor,int(time.time()))}

    def set_level(self,actor,level):
        xp=sum(xp_for_next_level(i) for i in range(1,level))
        with self.db.connection:
            self.db.connection.execute('UPDATE personal_profiles SET xp=?,level=?,progression_level=? WHERE user_id=?',
                                       (xp,level,level,actor))

    async def act(self,op,actor=10,status=200,**fields):
        response=await self.http.post(f'/api/winter/{CHAT}',json=dict(op=op,**fields),headers=self.headers(actor))
        self.assertEqual(response.status,status,await response.text())
        return await response.json()

    async def settle(self,token,acted=(10,),won=True):
        async with self.db._lock:
            with self.db.connection:
                row=self.db._raid_row_locked(token)
                data=json.loads(row['data_json'])
                for p in data['players'].values():
                    p['manual_turns']=3 if p['actor_id'] in acted else 0
                data.update(won=won,finished=True)
                self.db._raid_finish_locked(row,data)
                return row,data

    async def test_signed_hunt_native_guard_and_single_settlement(self):
        start_xp=sum(xp_for_next_level(i) for i in range(1,19))
        with self.db.connection:
            self.db.connection.execute('UPDATE personal_profiles SET xp=?,level=19 WHERE user_id=10',(start_xp,))
        denied=await self.http.post(f'/api/winter/{CHAT}',json={'op':'hunt','actor':10})
        self.assertEqual(denied.status,400)
        self.bot.get_chat_member.return_value.status='left'
        await self.act('hunt',status=400)
        self.bot.get_chat_member.return_value.status='member'
        menu=await self.http.get(f'/api/menu/{CHAT}',headers=self.headers())
        self.assertTrue((await menu.json())['winter_event'])
        first,repeat=await asyncio.gather(self.act('hunt'),self.act('hunt'))
        self.assertEqual(first,repeat)
        token=first['token']
        for _ in range(6):
            response=await self.http.get('/api/raid/'+token,headers=self.headers())
            self.assertEqual(response.status,200,await response.text())
            view=await response.json()
            self.assertTrue(view['winter_event'])
            self.assertIn('/winter-v2/',view['data']['enemies']['e1']['sprite_url'])
            self.assertEqual(view['data']['enemies']['e1']['loadout'],['winter_hunt_dash_v2'])
            self.assertEqual(view['data']['players']['10']['fighter']['level'],19)
            if (view['qte'] or {}).get('challenge'):
                break
            own=view['data']['players']['10']
            response=await self.http.post('/api/raid/'+token,headers=self.headers(),json=dict(
                action='skill',round=view['data']['round'],skill='defend',target='e1',choice_id=own['choice_id']))
            self.assertEqual(response.status,200,await response.text())
        else:
            self.fail('Mandarin attack did not open a native defense QTE')
        self.assertIn(view['qte']['challenge']['kind'],('defense','combined_defense'))
        row,data=await self.settle(token)
        self.assertEqual(winter.wallet(self.db,self.year,10)['slices'],14)
        with self.assertRaisesRegex(ValueError,'закрыт'):
            self.db._raid_finish_locked(row,data)
        # Even a repeated payout callback itself cannot credit the wallet twice.
        with self.db.connection:
            winter.finish(self.db,row,data)
        self.assertEqual(winter.wallet(self.db,self.year,10)['slices'],14)
        self.assertEqual(winter.wallet(self.db,self.year,20)['slices'],0)
        await self.act('buy',key='olivier')
        await self.act('eat',key='olivier')
        self.assertEqual(winter.wallet(self.db,self.year,10)['xp'],65)
        profile=self.db._arena_profile_locked(CHAT,10,True)
        self.assertEqual(profile['xp'],start_xp+65)
        self.assertNotEqual((await self.act('continue',previous=token))['token'],token)
        self.assertEqual(winter.wallet(self.db,self.year+1,10)['slices'],0)

    async def test_boss_keeps_hp_and_skips_crossed_phase(self):
        from arena_winter_combat import advance_phase
        token=(await self.act('boss',party=True))['token']
        row=await self.db.arena_raid_setup(token,10,'start')
        data=json.loads(row['data_json'])
        boss=data['enemies']['e1']
        boss['hp']=0
        advance_phase(data,{})
        self.assertEqual((boss['hp'],boss['winter_phase']),(0,1))
        boss['hp']=27
        advance_phase(data,{})
        self.assertEqual((boss['hp'],boss['winter_phase']),(27,3))

    async def test_hard_boss_group_gate_personal_rewards_and_crown(self):
        await self.act('hard_boss',status=400)
        await self.act('boss',status=400,phase=3)
        ordinary=(await self.act('boss',party=True))['token']
        await self.db.arena_raid_setup(ordinary,20,'join')
        await self.db.arena_raid_setup(ordinary,30,'join')
        await self.db.arena_raid_setup(ordinary,10,'start')
        await self.settle(ordinary,acted=(10,20))
        self.assertEqual(winter.wallet(self.db,self.year,30)['stones'],0)
        self.assertIn('winter_cleaned',[x['id'] for x in await self.db.arena_cosmetics(10) if x['owned']])
        await self.act('buy',key='crown',status=400)
        hard=(await self.act('hard_boss'))['token']
        with self.assertRaisesRegex(ValueError,'обычного босса'):
            await self.db.arena_raid_setup(hard,30,'join')
        self.set_level(20,15)
        await self.db.arena_raid_setup(hard,20,'join')
        row=await self.db.arena_raid_setup(hard,10,'start')
        initial=json.loads(row['data_json'])
        self.assertEqual(len(initial['players']),2)
        self.assertEqual(initial['players']['20']['fighter']['level'],15)
        self.assertEqual(initial['enemies']['e1']['level'],25)
        self.assertTrue(all(initial['enemies'][key]['hp']>100 for key in ('e2','e3')))
        self.assertEqual(initial['enemies']['e2']['loadout'],['winter_dash'])
        await self.settle(hard,acted=(10,20))
        await self.act('buy',key='crown')
        await self.act('buy',key='crown',status=400)
        await self.act('equip',key='crown')
        self.assertIsNotNone(await self.db.arena_hat_view(10))
        first,second=[winter.wallet(self.db,self.year,key) for key in (10,20)]
        self.assertEqual((first['royal_stones'],second['royal_stones'],first['stones']),(0,1,1))

    async def unlock_hard(self):
        ordinary=(await self.act('boss'))['token']
        await self.settle(ordinary)

    async def test_hard_boss_can_start_solo_without_nerfs(self):
        self.set_level(10,15)
        await self.unlock_hard()
        token=(await self.act('hard_boss'))['token']
        row=await self.db.arena_raid_setup(token,10,'start')
        self.assertEqual(row['status'],'active')
        data=json.loads(row['data_json'])
        self.assertEqual(set(data['players']),{'10'})
        self.assertEqual(data['players']['10']['fighter']['level'],15)
        self.assertEqual((data['boss']['level'],data['boss']['hp']),(25,1020))
        self.assertTrue(all(data['enemies'][key]['hp']>100 for key in ('e2','e3')))

    async def test_invite_is_standard_bot_card_published_once_by_creator(self):
        token=(await self.act('boss',party=True))['token']
        url='/api/raid/'+token
        view=await (await self.http.get(url,headers=self.headers())).json()
        self.assertTrue(view['can_publish_invite'])
        self.bot.send_message.assert_not_called()
        async def post(action,actor=10):
            return await self.http.post(url,headers=self.headers(actor),json={'action':action})
        self.assertEqual((await post('publish_invite',20)).status,400)
        first,second=await asyncio.gather(post('publish_invite'),post('publish_invite'))
        for response in (first,second):
            self.assertEqual(response.status,200,await response.text())
            self.assertTrue((await response.json())['invite_published'])
        self.bot.send_message.assert_awaited_once()
        args=self.bot.send_message.await_args.kwargs
        self.assertEqual(args['chat_id'],CHAT)
        self.assertIn('· командный рейд',args['text'])
        self.assertIn('Участники: 1/3',args['text'])
        buttons=args['reply_markup'].inline_keyboard
        self.assertEqual(buttons[0][0].url,'https://t.me/WinterFixtureBot?startapp=r_'+token)
        self.assertEqual(buttons[1][0].callback_data,'rr:join:'+token)
        self.assertEqual(buttons[2][0].callback_data,'rr:start:'+token)
        self.assertEqual((await post('join',20)).status,200)
        self.assertIn('Участники: 2/3',self.bot.edit_message_text.await_args.args[0])
        self.assertEqual((await post('start')).status,200)
        self.assertIn('фаза 1/3',self.bot.edit_message_text.await_args.args[0])
        await self.settle(token,acted=(10,20))
        await self.publisher.changed(token)
        self.assertIn('+32 долек',self.bot.edit_message_text.await_args.args[0])
        self.assertEqual((await post('publish_invite')).status,400)

    async def test_season_gate_does_not_grant_demo_access(self):
        with patch.dict('os.environ',{'ARENA_WINTER_EVENT':''}):
            self.assertEqual(winter.season(date(2027,1,14)),2026)
            self.assertIsNone(winter.season(date(2027,1,15)))
        with patch.dict('os.environ',{'ARENA_WINTER_EVENT':'0'}):
            await self.act('hunt',status=400)
            self.assertFalse((await (await self.http.get(f'/api/menu/{CHAT}',headers=self.headers())).json())['winter_event'])

    async def test_menu_defers_ranking_and_wasteland_returns_equipped_prop_in_one_request(self):
        await self.unlock_hard()
        await self.act('buy',key='crate')
        endpoint=f'/api/menu/{CHAT}'
        with patch.object(self.db,'arena_leaderboard',new=AsyncMock(return_value={'entries':[]})) as rank:
            response=await self.http.get(endpoint,headers=self.headers())
            self.assertEqual(response.status,200,await response.text())
            rank.assert_not_called()
            self.assertNotIn('leaderboard',await response.json())
            response=await self.http.post(endpoint,headers=self.headers(),json=dict(
                action='cosmetic',slot='prop',cosmetic_id='winter_crate',compact=True))
            self.assertEqual(response.status,200,await response.text())
            appearance=await response.json()
            self.assertNotIn('menu',appearance)
            self.assertIn('winter_crate',[x['id'] for x in appearance['appearance']['cosmetics'] if x['equipped']])
            response=await self.http.get(f'/api/leaderboard/{CHAT}',headers=self.headers())
            self.assertEqual(response.status,200,await response.text())
            rank.assert_awaited_once()
        self.bot.get_chat_member.reset_mock()
        response=await self.http.post(endpoint,headers=self.headers(),json=dict(action='wasteland',fighter=10,personal=True))
        self.assertEqual(response.status,200,await response.text())
        self.bot.get_chat_member.assert_awaited_once_with(CHAT,10)
        started=await response.json()
        self.assertEqual(started['battle']['token'],started['token'])
        sides=started['battle']['state']['sides']
        self.assertEqual(sides['a']['scene_prop']['id'],'winter_crate')
        self.assertNotIn('scene_prop',sides['b'])
        await self.db.arena_cosmetic_equip(10,'prop','')
        view=await (await self.http.get('/api/battle/'+started['token'],headers=self.headers())).json()
        self.assertNotIn('scene_prop',view['state']['sides']['a'])

    @unittest.skipUnless(os.environ.get('WINTER_LIVE_BROWSER')=='1','optional Playwright smoke test')
    async def test_production_arena_in_browser(self):
        await self.unlock_hard()
        await self.act('buy',key='crate')
        with self.db.connection:
            self.db._grant_arena_cosmetic_locked(10,'winter_frost')
        await self.db.arena_cosmetic_equip(10,'frame','winter_frost')
        script=Path(__file__).with_name('winter_live_browser.cjs')
        process=await asyncio.create_subprocess_exec(
            'node',str(script),env=dict(os.environ,WINTER_LIVE_URL=str(self.http.make_url('/')).rstrip('/'),WINTER_LIVE_CHAT=str(CHAT),
              WINTER_LIVE_INIT=self.headers()['X-Telegram-Init-Data']),
        )
        try:
            self.assertEqual(await asyncio.wait_for(process.wait(),60),0)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
