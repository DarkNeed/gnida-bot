import asyncio
import json
import sqlite3
import unittest

from arena_cosmetics import ArenaCosmeticsMixin
from arena_winter_store import connect as connect_winter


class CosmeticsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store=ArenaCosmeticsMixin()
        self.store._lock=asyncio.Lock()
        self.store.connection=sqlite3.connect(':memory:')
        self.store.connection.row_factory=sqlite3.Row
        self.addCleanup(self.store.connection.close)
        self.store._connect_arena_cosmetics()
        self.store.connection.execute('CREATE TABLE arena_mirror_reward_weeks(actor_id INTEGER)')

    async def test_slots_are_independent_and_unearned_items_are_rejected(self):
        for _ in range(2):
            self.store._grant_arena_cosmetic_locked(10,'winter_cleaned')
        self.store._grant_arena_cosmetic_locked(10,'winter_frost')
        self.store.connection.commit()
        await self.store.arena_cosmetic_equip(10,'title','winter_cleaned')
        await self.store.arena_cosmetic_equip(10,'frame','winter_frost')
        self.assertEqual({i['id'] for i in await self.store.arena_cosmetics(10) if i['equipped']},
                         {'winter_cleaned','winter_frost'})
        with self.assertRaises(ValueError):
            await self.store.arena_cosmetic_equip(11,'title','winter_cleaned')
        with self.assertRaises(ValueError):
            await self.store.arena_cosmetic_equip(10,'title','winter_frost')
        await self.store.arena_cosmetic_equip(10,'title','')
        self.assertEqual([i['id'] for i in await self.store.arena_cosmetics(10) if i['equipped']],['winter_frost'])

    async def test_mirror_title_is_retroactive(self):
        self.store.connection.execute('INSERT INTO arena_mirror_reward_weeks VALUES (10)')
        self.store.connection.commit()
        await self.store.arena_cosmetic_equip(10,'title','mirror_clear')
        self.assertIn('mirror_clear',[i['id'] for i in await self.store.arena_cosmetics(10) if i['equipped']])

    async def test_legacy_crate_moves_to_persistent_wardrobe_only_once(self):
        conn=self.store.connection
        conn.execute('CREATE TABLE arena_winter_wallets(season INTEGER,actor INTEGER,payload TEXT,PRIMARY KEY(season,actor))')
        conn.executemany('INSERT INTO arena_winter_wallets VALUES(?,?,?)',[
            (2026,10,json.dumps(dict(pack={'crate':1},cosmetic='crate'))),
            (2026,11,json.dumps(dict(pack={'crate':1},cosmetic='trail'))),
            (2027,11,json.dumps(dict(pack={},cosmetic=''))),
        ])
        conn.commit()
        connect_winter(self.store)
        for actor in (10,11):
            crate=next(x for x in await self.store.arena_cosmetics(actor) if x['id']=='winter_crate')
            self.assertTrue(crate['owned'])
            self.assertEqual(crate['equipped'],actor==10)
        await self.store.arena_cosmetic_equip(10,'prop','')
        connect_winter(self.store)
        self.assertNotIn(10,await self.store.arena_combat_cosmetics([10,11]))

    async def test_hat_fit_is_per_character_and_sprite_and_can_be_reset(self):
        self.store._character_require_locked=lambda actor,slot:slot
        a='/static/assets/rpg/warrior.png'
        b='/sprites/'+'a'*64+'.png'
        first=dict(x=53,y=18,size=21,angle=-8)
        second=dict(x=42,y=16,size=28,angle=5)
        with self.assertRaises(ValueError):
            await self.store.arena_hat_fit(10,1,a,first)
        self.store._grant_arena_cosmetic_locked(10,'winter_cap')
        self.store.connection.commit()
        await self.store.arena_cosmetic_equip(10,'hat','winter_cap')
        await self.store.arena_hat_fit(10,1,a,first)
        await self.store.arena_hat_fit(10,1,b,second)
        await self.store.arena_hat_fit(10,2,a,second)
        self.assertEqual((await self.store.arena_hat_view(10,1))['fits'],{a:first,b:second})
        self.assertEqual((await self.store.arena_hat_view(10,2))['fits'],{a:second})
        self.assertEqual(self.store._arena_hat_view_locked(10,1,{a})['fits'],{a:first})
        self.assertIsNone(await self.store.arena_hat_view(11,1))
        for invalid in (dict(first,angle=61), dict(first,x=True),dict(first,size=4)):
            with self.assertRaises(ValueError):
                await self.store.arena_hat_fit(10,1,a,invalid)
        await self.store.arena_hat_fit(10,1,a,None)
        self.assertEqual((await self.store.arena_hat_view(10,1))['fits'],{b:second})
        await self.store.arena_cosmetic_equip(10,'hat','')
        self.assertIsNone(await self.store.arena_hat_view(10,1))
        await self.store.arena_cosmetic_equip(10,'hat','winter_cap')
        self.assertEqual((await self.store.arena_hat_view(10,1))['fits'],{b:second})
