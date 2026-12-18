import json
import time
import unittest
import uuid

from arena_city_services import access, after_guild_win, allow_effect, consume_meal, grant_temper
from arena_kingdom_rules import initial
from database import Database


class CityServicesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=Database(':memory:');await self.db.connect();self.addAsyncCleanup(self.db.close)
        self.now=int(time.time());db=self.db
        await db.upsert_chat(-100,'Город')
        for u in (10,20):await db.upsert_user(-100,u,str(u),f'Игрок {u}')
        with db.connection:
            db.connection.execute('INSERT INTO kingdom_towns(id,chat,owner,name,q,r,data) VALUES(?,?,?,?,?,?,?)',
                ('town',-100,10,'Форт',12,7,json.dumps(initial(self.now))))
            db.connection.executemany("INSERT INTO city_public_buildings VALUES('town',?,?)",[(1,'inn'),(2,'forge')])
            db.connection.execute("INSERT INTO city_homes(chat,actor,town,plot) VALUES(-100,10,'town',3)")
            db.connection.execute("INSERT INTO kingdom_budgets VALUES('town',5000)")
            db.connection.execute("INSERT INTO city_invasions(town,next_check,state,deadline) VALUES('town',?,'warning',?)",
                (self.now+9999,self.now+600))
            db._add_francs_locked(-100,10,5000);db._add_francs_locked(-100,20,5000)
            db._gear_material_locked(10,'A',10)
            self.item=db._gear_grant_locked(10,'golem','A','rare',affixes=['speed','max_hp'])

    async def run_service(self,kind,actor=10,**data):
        if data:data.setdefault('nonce',uuid.uuid4().hex)
        return await access(self.db,-100,actor,'town',kind,data or None,clock=lambda:self.now)

    async def test_meal_is_single_and_consumed_only_once(self):
        r=await self.run_service('inn',action='meal',choice='ward')
        self.assertEqual(r['balance'],5000)
        with self.assertRaises(ValueError):await self.run_service('inn',action='meal',choice='restore')
        f={}
        self.assertTrue(consume_meal(self.db,-100,10,self.now,f))
        self.assertFalse(allow_effect({},f,dict(kind='burn',value=3,duration=2)))
        self.assertTrue(allow_effect({},f,dict(kind='burn',value=3,duration=2)))
        self.assertIsNone(consume_meal(self.db,-100,10,self.now,f))
        r=await self.run_service('inn',action='meal',choice='restore')
        self.assertEqual(r['balance'],4880)
        f=dict(hp=10,resource=20,stats=dict(max_hp=100,resource_max=100))
        consume_meal(self.db,-100,10,self.now,f)
        after_guild_win({'10':dict(fighter=f)});after_guild_win({'10':dict(fighter=f)})
        self.assertEqual((f['hp'],f['resource']),(30,40))

    async def test_scout_forecast_and_shared_kit(self):
        state=await self.run_service('inn',20,action='scout')
        self.assertEqual(state['balance'],4920)
        self.assertTrue(state['scout']['wave'])
        with self.assertRaises(ValueError):await self.run_service('forge',20,action='kit',choice='traps')
        await self.run_service('forge',action='contribute')
        await self.run_service('forge',action='kit',choice='traps')
        await self.run_service('inn',action='gather')
        await self.run_service('inn',20,action='join')
        with self.assertRaisesRegex(ValueError,'Состав'):
            await self.run_service('inn',action='defend',verified_members=[10])
        result=await self.run_service('inn',action='defend',verified_members=[10,20])
        raid=self.db._raid_row_locked(result['result']['battle']);fight=json.loads(raid['data_json'])
        self.assertEqual(set(fight['players']),{'10','20'})
        self.assertEqual(self.db.connection.execute('SELECT used FROM city_defense_kits').fetchone()[0],1)
        fight.update(finished=True,won=True)
        with self.db.connection:self.db._raid_finish_locked(raid,fight)
        self.assertTrue((await self.run_service('inn'))['feast'])

    async def test_reforge_is_atomic_and_preserves_item_effect(self):
        grant_temper(self.db,-100,'town',10,'caldera')
        view=await self.run_service('forge');nonce=uuid.uuid4().hex
        args=dict(action='reforge',item=self.item['id'],index=0,choice='evasion',revision=view['revision'],temper=True,nonce=nonce)
        after=await self.run_service('forge',**args)
        same=await self.run_service('forge',**args)
        self.assertEqual((after['balance'],after['materials'],after['temper_count']),(same['balance'],{'A':8},0))
        self.assertEqual((after['items'][0]['key'],after['items'][0]['rank'],after['items'][0]['rarity']),('golem','A','rare'))
        self.assertEqual(after['items'][0]['affixes'],['evasion','max_hp'])
        broken=await self.run_service('forge',action='salvage',item=self.item['id'],confirm=True,revision=after['revision'])
        self.assertEqual(broken['materials']['A'],14)
        self.assertEqual(broken['items'],[])
