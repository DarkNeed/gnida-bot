from contextlib import closing
import json
import secrets
import sqlite3
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import arena_city_guilds as cities
import arena_slave_guards as guards
from arena_raid import raid_day
from database import Database


class CityAndGuardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=Database(':memory:')
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        for chat,title in ((-100,'Первый чат'),(-200,'Второй чат')):
            await self.db.upsert_chat(chat,title)
            for user in (10,20,30):
                await self.db.upsert_user(chat,user,str(user),f'Игрок {user}')
                self.db._add_francs_locked(chat,user,30000)
        self.db.connection.commit()

    async def town_action(self, actor, action, **data):
        return await self.db.kingdom_action(-100,actor,dict(action=action,nonce=secrets.token_hex(16),
                                                           confirm=True,**data))

    async def guard_action(self, actor, action, **data):
        return await guards.action(self.db,-100,actor,dict(action=action,nonce=secrets.token_hex(16),**data))

    async def test_starter_is_neutral_named_after_chat_and_homes_are_unique(self):
        world=await self.db.kingdom_view(-100,10)
        self.assertEqual(world['starter_city']['name'],'Первый чат')
        tile=next(t for t in world['tiles'] if t.get('starter'))
        self.assertIsNone(tile['town'])
        self.assertFalse(tile['can_found'])
        self.assertFalse(tile['can_annex'])
        await self.town_action(10,'city_home',town='starter',plot=3)
        with self.assertRaisesRegex(ValueError,'занят'):
            await self.town_action(20,'city_home',town='starter',plot=3)
        await self.town_action(10,'city_home_style',town='starter',style='blue')
        interior=await self.db.kingdom_interior(-100,20,'starter')
        self.assertEqual(interior['homes'][2]['resident']['style'],'blue')
        self.assertFalse(interior['homes'][2]['own'])

    async def test_move_cooldown_is_per_chat_and_preserves_house_style(self):
        now=2_000_000_000
        with patch('arena_kingdom.kingdom_now',return_value=now):
            first=await self.town_action(10,'city_home',town='starter',plot=3)
            self.assertEqual(first['view']['home']['move_ready_at'],now+cities.MOVE_COOLDOWN)
            await self.town_action(10,'city_home_style',town='starter',style='blue')
            same=await self.town_action(10,'city_home',town='starter',plot=3)
            self.assertEqual(same['view']['home']['move_ready_at'],first['view']['home']['move_ready_at'])
            with self.assertRaisesRegex(ValueError,'раз в сутки'):
                await self.town_action(10,'city_home',town='starter',plot=4)
            other=await self.db.kingdom_action(-200,10,dict(action='city_home',nonce=secrets.token_hex(16),
                                                           confirm=True,town='starter',plot=6))
            self.assertEqual(other['view']['home']['plot'],6)
        with patch('arena_kingdom.kingdom_now',return_value=now+cities.MOVE_COOLDOWN-1):
            with self.assertRaisesRegex(ValueError,'1 мин'):
                await self.town_action(10,'city_home',town='starter',plot=4)
        with patch('arena_kingdom.kingdom_now',return_value=now+cities.MOVE_COOLDOWN):
            result=await self.town_action(10,'city_home',town='starter',plot=4)
            self.assertEqual(result['view']['home'],dict(town='starter',plot=4,style='blue',
                                                       move_ready_at=now+2*cities.MOVE_COOLDOWN))
            interior=await self.db.kingdom_interior(-100,10,'starter')
            self.assertIsNone(interior['homes'][2]['resident'])

    def test_existing_homes_migrate_without_retroactive_cooldown(self):
        with closing(sqlite3.connect(':memory:')) as legacy:
            legacy.row_factory=sqlite3.Row
            legacy.executescript("""
                CREATE TABLE city_homes(chat INTEGER, actor INTEGER, town TEXT, plot INTEGER, style TEXT,
                                        PRIMARY KEY(chat,actor), UNIQUE(chat,town,plot));
                INSERT INTO city_homes VALUES(-100,10,'starter',3,'blue');
            """)
            db=SimpleNamespace(connection=legacy)
            cities.connect(db)
            cities.connect(db)
            self.assertEqual(cities.home_for(db,-100,10),dict(town='starter',plot=3,style='blue',move_ready_at=0))

    async def test_board_geography_and_shared_attempt_limits(self):
        self.assertEqual(cities.region_at(12,8)['ranks'],'AS')
        view=await self.db.guild_view(-100,10,city='starter')
        self.assertTrue(all(c['rank'] in 'FED' for c in view['contracts']))
        with self.assertRaises(ValueError):
            await self.db.guild_create(-100,10,'s_hunt','impossible-s',city='starter')
        run=await self.db.guild_create(-100,10,'f_hunt','ordinary-f',city='starter')
        self.assertEqual(cities.quota(self.db,10,raid_day())['same'],5)
        started=await self.db.guild_action(run['id'],10,'start',run['revision'])
        self.assertEqual(started['status'],'active')
        self.assertEqual((await self.db.guild_view(-200,10,city='starter'))['limits']['same'],4)
        with patch('arena_guild.raid_day',return_value='2099-01-02'):
            self.assertEqual((await self.db.guild_view(-200,10,city='starter'))['limits']['same'],5)

    async def test_housing_grows_by_stage_and_only_owner_can_expand(self):
        from arena_kingdom_rules import initial
        data=initial(2_000_000_000)
        with self.db.connection:
            self.db.connection.execute('INSERT INTO kingdom_towns(id,chat,owner,name,q,r,data) VALUES(?,?,?,?,?,?,?)',
                                       ('fort',-100,10,'Форт',12,7,json.dumps(data)))
            self.db.connection.execute("INSERT INTO kingdom_tiles VALUES(-100,12,7,'fort')")
        current=lambda world:next(t for t in world['towns'] if t['id']=='fort')
        interior=await self.db.kingdom_interior(-100,20,'fort')
        self.assertEqual(interior['housing'],dict(stage=1,plots=6,expansion_cost=7500))
        town=current(await self.db.kingdom_view(-100,10))
        with self.assertRaisesRegex(ValueError,'не твоё'):
            await self.town_action(20,'city_expand',town='fort',revision=town['revision'])
        world=(await self.town_action(10,'budget_deposit',town='fort',revision=town['revision'],amount=10000))['view']
        await self.town_action(10,'city_expand',town='fort',revision=current(world)['revision'])
        self.assertEqual((await self.db.kingdom_interior(-100,20,'fort'))['housing'],
                         dict(stage=1,plots=8,expansion_cost=None))
        await self.town_action(20,'city_home',town='fort',plot=8)
        with self.assertRaisesRegex(ValueError,'Выбери дом'):
            await self.town_action(30,'city_home',town='fort',plot=9)
        with self.db.connection:
            row=self.db._kingdom_row_locked('fort')
            row['data']['stage']=2
            self.db._kingdom_save_locked(row)
        bigger=await self.db.kingdom_interior(-100,20,'fort')
        self.assertEqual(bigger['housing'],dict(stage=2,plots=12,expansion_cost=15000))
        self.assertTrue(bigger['homes'][7]['own'])
        self.assertEqual(self.db.connection.execute("SELECT balance FROM kingdom_budgets WHERE town='fort'").fetchone()[0],2500)

    async def test_regional_board_requires_owner_and_upgrade_spends_city_budget(self):
        from arena_kingdom_rules import initial
        self.db.connection.execute('INSERT INTO kingdom_towns(id,chat,owner,name,q,r,data) VALUES(?,?,?,?,?,?,?)',
            ('fort',-100,10,'Форт',12,7,json.dumps(initial(2_000_000_000))))
        self.db.connection.execute("INSERT INTO kingdom_tiles VALUES(-100,12,7,'fort')")
        self.db.connection.commit()
        town=next(t for t in (await self.db.kingdom_view(-100,10))['towns'] if t['id']=='fort')
        with self.assertRaisesRegex(ValueError,'не твоё'):
            await self.town_action(20,'city_guild_build',town='fort',revision=town['revision'])
        world=(await self.town_action(10,'budget_deposit',town='fort',revision=town['revision'],amount=10000))['view']
        town=next(t for t in world['towns'] if t['id']=='fort')
        await self.town_action(10,'city_guild_build',town='fort',revision=town['revision'])
        local=await self.db.guild_view(-100,20,city='fort')
        self.assertEqual(local['city']['ranks'],'AS')
        self.assertTrue(all(c['rank'] in 'AS' for c in local['contracts']))
        self.assertEqual(self.db.connection.execute("SELECT balance FROM kingdom_budgets WHERE town='fort'").fetchone()[0],5500)
        await self.town_action(20,'city_home',town='fort',plot=1)
        self.assertEqual((await self.db.guild_view(-100,20,city='fort'))['city']['tax_rate'],5)
        self.assertEqual((await self.db.guild_view(-100,30,city='fort'))['city']['tax_rate'],50)
        self.db.connection.execute("UPDATE city_invasions SET state='warning',deadline=1 WHERE town='fort'")
        self.db.connection.commit()
        observed=await self.db.kingdom_interior(-100,20,'fort')
        self.assertEqual(observed['invasion']['state'],'occupied')
        self.assertTrue(observed['homes'][0]['own'])
        self.assertFalse((await self.db.guild_view(-100,20,city='fort'))['contracts'])
        defense=await self.town_action(20,'city_defend',town='fort')
        raid=self.db._raid_row_locked(defense['battle'])
        fight=json.loads(raid['data_json'])
        self.assertEqual(fight['city_invasion'],'fort')
        self.assertEqual(set(fight['players']),{'20'})
        fight.update(finished=True,won=True)
        with self.db.connection:self.db._raid_finish_locked(raid,fight)
        self.assertEqual((await self.db.kingdom_interior(-100,20,'fort'))['invasion']['state'],'quiet')

    def create_town(self, ident='fort', q=12, r=8, stage=1):
        from arena_kingdom_rules import initial
        data=initial(2_000_000_000)
        data.update(stage=stage)
        with self.db.connection:
            self.db.connection.execute('INSERT INTO kingdom_towns(id,chat,owner,name,q,r,data) VALUES(?,?,?,?,?,?,?)',
                                       (ident,-100,10,'Форт',q,r,json.dumps(data)))
            self.db.connection.execute('INSERT INTO kingdom_tiles VALUES(-100,?,?,?)',(q,r,ident))

    async def test_resident_orders_and_daily_rent(self):
        self.create_town(stage=2)
        with self.db.connection:
            self.db.connection.execute("INSERT INTO city_guilds VALUES('fort','Доска',1)")
        now=2_000_000_000
        with patch('arena_kingdom.kingdom_now',return_value=now),patch('arena_guild.time.time',return_value=now):
            balance=await self.db.franc_balance(-100,20)
            await self.town_action(20,'city_home',town='fort',plot=1)
            guest=await self.db.guild_view(-100,30,city='fort')
            resident=await self.db.guild_view(-100,20,city='fort')
            self.assertEqual((guest['limits'],guest['city']['tax_rate']),(dict(same=5,lower=3),50))
            self.assertEqual((resident['limits'],resident['city']['tax_rate']),(dict(same=10,lower=6),5))
            self.assertEqual(await self.db.franc_balance(-100,20),balance)
            with self.db.connection:
                self.db.connection.execute('INSERT INTO city_guild_attempts VALUES(?,?,?,?)',(20,raid_day(now),'same',7))
            self.assertEqual((await self.db.guild_view(-100,20,city='fort'))['limits']['same'],3)
            self.assertEqual((await self.db.guild_view(-200,20,city='starter'))['limits']['same'],0)
        with patch('arena_kingdom.kingdom_now',return_value=now+86400),patch('arena_guild.time.time',return_value=now+86400):
            await self.db.kingdom_siege_sweep()
            await self.db.kingdom_siege_sweep()
            self.assertEqual(await self.db.franc_balance(-100,20),balance-20)
            self.assertEqual(self.db.connection.execute("SELECT balance FROM kingdom_budgets WHERE town='fort'").fetchone()[0],20)
        with self.db.connection:
            self.db.connection.execute('UPDATE franc_balances SET balance=0 WHERE chat_id=-100 AND user_id=20')
        with patch('arena_kingdom.kingdom_now',return_value=now+172800),patch('arena_guild.time.time',return_value=now+172800):
            guest_terms=await self.db.guild_view(-100,20,city='fort')
            self.assertTrue(guest_terms['city']['rent_due'])
            self.assertEqual(guest_terms['city']['tax_rate'],50)
            self.assertEqual(await self.db.franc_balance(-100,20),0)

    async def test_plot_building_and_territory_capacity(self):
        self.create_town(q=6,r=1)
        with self.db.connection:
            self.db.connection.execute("INSERT INTO city_guilds VALUES('fort','Доска',1)")
        world=await self.db.kingdom_view(-100,10);town=world['towns'][0]
        original=cities.board_info(self.db,-100,'fort')
        with self.db.connection:
            self.db.connection.execute("INSERT INTO kingdom_tiles VALUES(-100,7,1,'fort')")
        room=await self.db.kingdom_interior(-100,10,'fort')
        self.assertEqual(room['housing']['plots'],8)
        self.assertEqual(cities.stock(cities.board_info(self.db,-100,'fort'),-100,'day','c_hunt'),
                         cities.stock(original,-100,'day','c_hunt')+1)
        with self.assertRaisesRegex(ValueError,'не твоё'):
            await self.town_action(20,'city_plot_build',town='fort',revision=town['revision'],plot=8,kind='forge')
        await self.town_action(20,'city_home',town='fort',plot=7)
        world=(await self.town_action(10,'budget_deposit',town='fort',revision=town['revision'],amount=20000))['view']
        rev=world['towns'][0]['revision']
        with self.assertRaisesRegex(ValueError,'занят'):
            await self.town_action(10,'city_plot_build',town='fort',revision=rev,plot=7,kind='forge')
        await self.town_action(10,'city_plot_build',town='fort',revision=rev,plot=8,kind='forge')
        with self.assertRaisesRegex(ValueError,'общественная'):
            await self.town_action(30,'city_home',town='fort',plot=8)
        with self.db.connection:
            self.db.connection.execute("DELETE FROM kingdom_tiles WHERE town='fort' AND q=7")
        room=await self.db.kingdom_interior(-100,30,'fort')
        self.assertEqual(room['homes'][7]['building']['kind'],'forge')
        self.assertEqual(room['homes'][6]['resident']['actor'],20)

    async def test_local_contract_splits_francs_into_wallets_and_town_budget(self):
        from arena_guild_rules import CONTRACTS
        self.create_town(q=1,r=1)
        with self.db.connection:
            self.db.connection.execute("INSERT INTO city_guilds VALUES('fort','Доска',1)")
        await self.town_action(20,'city_home',town='fort',plot=1)
        run=await self.db.guild_create(-100,30,'f_hunt','guest-test-hunt',city='fort')
        run=await self.db.guild_action(run['id'],20,'join',run['revision'])
        run=await self.db.guild_action(run['id'],30,'start',run['revision'])
        with self.db.connection:
            row=self.db._guild_row_locked(run['id'])
            self.assertEqual(row['data']['city_tax_rates'],{'30':50,'20':5})
            self.db._guild_settle_locked(row,True,'Тест выплаты')
            self.db._guild_settle_locked(row,True,'Повтор')
        gross=CONTRACTS['f_hunt']['reward']
        self.assertEqual(row['data']['results']['30']['francs'],gross//2)
        self.assertEqual(row['data']['results']['20']['francs'],gross-gross*5//100)
        self.assertEqual(self.db.connection.execute("SELECT balance FROM kingdom_budgets WHERE town='fort'").fetchone()[0],
                         gross-gross//2+gross*5//100)

    async def test_invasion_penalty_is_once_and_raid_rank_matches_region(self):
        import arena_city_invasions as raid
        self.create_town()
        with self.db.connection:
            rich=self.db._kingdom_row_locked('fort')
            rich['data']['resources']={'food':1000,'wood':1000,'stone':1000}
            self.db._kingdom_save_locked(rich)
            self.db.connection.execute("INSERT OR REPLACE INTO kingdom_budgets(town,balance) VALUES('fort',1000)")
            for q in (10,11,13,14):self.db.connection.execute("INSERT INTO kingdom_tiles VALUES(-100,?,8,'fort')",(q,))
            self.db.connection.execute("INSERT INTO city_invasions(town,next_check,state,deadline) VALUES('fort',2000,'warning',1000)")
            occupied=raid.state(self.db,rich,1000)
            self.assertEqual((occupied['rank'],occupied['monsters'],occupied['state']),('S',3,'occupied'))
            again=raid.state(self.db,rich,1001)
            self.assertEqual(again['loss'],occupied['loss'])
            self.assertEqual(self.db.connection.execute("SELECT balance FROM kingdom_budgets WHERE town='fort'").fetchone()[0],1000-occupied['loss']['francs'])
            self.assertEqual(rich['data']['resources']['food'],1000-occupied['loss']['resources']['food'])
            low=dict(rich,id='none',q=1,r=2)
            self.assertIn(raid.difficulty(self.db,low)['rank'],'FE')

    async def test_contract_uses_fixed_enemy_snapshot_and_escape_has_no_xp(self):
        await self.guard_action(10,'guard_buy')
        await self.db.arena_combat_settings(10, enabled=False)
        row=await self.db.arena_wasteland(-100,10)
        fight=json.loads(row['state_json'])
        source=fight['guard_recruit']
        fight['sides']['b']['hp']=1
        fight['sides']['a']['hp']=1000
        self.db.connection.execute('UPDATE arena_battles SET state_json=? WHERE token=?',(json.dumps(fight),row['token']))
        self.db.connection.commit()
        result=await self.db.arena_interactive_action(row['token'],10,row['revision'],'skill',guards.CONTRACT)
        result_state=json.loads(result['state_json'])
        self.assertEqual(result['status'],'finished',result_state.get('log'))
        self.assertEqual(result_state['rewards'],{})
        own=guards.public(self.db,-100,10)
        self.assertEqual(own['contracts'],0)
        self.assertEqual(own['guards'][0]['level'],source['level'])
        self.db.connection.execute('INSERT INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(-100,20,10,1)')
        self.db.connection.commit()
        await self.guard_action(10,'guard_assign',guard=own['guards'][0]['id'],worker=20)
        self.assertEqual(guards.public(self.db,-100,20)['escape']['guard']['level'],source['level'])
        escape=await self.guard_action(20,'guard_escape')
        row=self.db._arena_row_locked(escape['battle'])
        state=json.loads(row['state_json'])
        self.assertEqual(state['sides']['b']['class_id'],source['class_id'])
        state.update(finished=True,winner='a')
        from arena_unified_store import _save
        with self.db.connection:_save(self.db,'battle',row,state)
        self.assertIsNone(guards.ownership(self.db,-100,20))
        self.assertTrue(state['escaped'])
        self.assertEqual(state['rewards'],{})
        self.assertTrue(guards.protected(self.db,-100,20))
        self.assertEqual(self.db._force_enslave_locked(-100,20,10),'protected_slave')

    async def test_phoenix_guard_identity_new_and_preexisting(self):
        from arena_wasteland import enemy_source
        from arena_web import battle_view
        from random import Random

        enemy=next(e for seed in range(20)
            if (e:=enemy_source(20,rng=Random(seed),enabled_classes={'warrior'}))['archclass_id']=='warrior_berserker')
        await self.guard_action(10,'guard_buy')
        await self.db.arena_combat_settings(10,enabled=False)
        with patch('arena_store.enemy_source',return_value=enemy):
            row=await self.db.arena_wasteland(-100,10)
        state=json.loads(row['state_json'])
        state['sides']['b']['hp']=1
        state['sides']['a']['hp']=1000
        with self.db.connection:
            self.db.connection.execute('UPDATE arena_battles SET state_json=? WHERE token=?',(json.dumps(state),row['token']))
        result=await self.db.arena_interactive_action(row['token'],10,row['revision'],'skill',guards.CONTRACT)
        saved=json.loads(result['state_json'])
        self.assertEqual(result['status'],'finished',saved.get('log'))
        self.assertEqual(saved['guard_captured_name'],'Феникс')
        guard=guards.employees(self.db,-100,10)[0]
        self.assertEqual(guard['name'],'Феникс')
        self.assertEqual(json.loads(guard['source']),enemy)
        with self.db.connection:
            self.db.connection.execute('UPDATE slave_guards SET name=? WHERE id=?',('Воин',guard['id']))
            self.db.connection.execute('INSERT INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(-100,20,10,1)')
        card=guards.public(self.db,-100,10)['guards'][0]
        self.assertEqual((card['name'],card['class_name']),('Феникс','Феникс'))
        await self.guard_action(10,'guard_assign',guard=guard['id'],worker=20)
        self.assertEqual(guards.public(self.db,-100,20)['escape']['guard']['name'],'Феникс')
        escape=await self.guard_action(20,'guard_escape')
        view=await battle_view(self.db,self.db._arena_row_locked(escape['battle']),20)
        self.assertEqual(view['state']['sides']['b']['name'],'Феникс')

    async def test_ransom_is_optional_and_stale_price_cannot_charge(self):
        self.db.connection.execute('INSERT INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(-100,20,10,1)')
        self.db.connection.commit()
        self.assertIsNone(guards.public(self.db,-100,20)['escape']['ransom'])
        await self.guard_action(10,'guard_ransom',worker=20,price=120)
        await self.guard_action(10,'guard_ransom',worker=20,price=140)
        with self.assertRaisesRegex(ValueError,'Цена изменилась'):
            await self.guard_action(20,'guard_pay_ransom',owner=10,acquired=1,price=120)
        self.assertIsNotNone(guards.ownership(self.db,-100,20))
        await self.guard_action(20,'guard_pay_ransom',owner=10,acquired=1,price=140)
        self.assertIsNone(guards.ownership(self.db,-100,20))
        self.assertEqual(self.db.connection.execute('SELECT balance FROM franc_balances WHERE chat_id=-100 AND user_id=10').fetchone()[0],30140)

    def test_contract_probability_is_exact_at_threshold(self):
        actor={'level':10}
        enemy={'level':10,'hp':10,'stats':{'max_hp':100}}
        self.assertEqual(guards.contract_chance(actor,enemy),100)
        enemy['hp']=11
        self.assertLess(guards.contract_chance(actor,enemy),100)
        enemy['hp']=35
        self.assertEqual(guards.contract_chance(actor,enemy),10)
        self.assertEqual(guards.contract_chance({'level':15},enemy),45)

    async def test_escape_halves_the_fight_snapshot_and_surrender_counts_for_a_day(self):
        self.db.connection.execute('INSERT INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(-100,20,10,1)')
        self.db.connection.commit()
        from arena_engine import create_battle_state
        from arena_wasteland import enemy_source
        source=self.db._arena_source_locked(-100,20,20,False,True)
        ordinary=create_battle_state(source,enemy_source(5))['sides']['a']
        ts=int(time.time())
        with patch('arena_slave_guards.time.time',return_value=ts):
            result=await self.guard_action(20,'guard_escape')
            row=self.db._arena_row_locked(result['battle'])
            battle=json.loads(row['state_json'])
            fighter=battle['sides']['a']
            for key,value in ordinary['stats'].items():
                expected=int(value/2) if key in ('max_hp','resource_max','resource_regen') else round(value/2,3)
                self.assertEqual(fighter['stats'][key],expected,key)
            self.assertEqual(fighter['hp'],fighter['stats']['max_hp'])
            self.assertEqual(fighter['resource'],fighter['stats']['resource_max'])
            self.assertEqual(self.db._arena_source_locked(-100,20,20,False,True),source)
            await self.db.arena_interactive_action(row['token'],20,row['revision'],'skill','surrender')
            self.assertEqual(guards.public(self.db,-100,20)['escape']['next'],ts+86400)
        with patch('arena_slave_guards.time.time',return_value=ts+86399):
            with self.assertRaisesRegex(ValueError,'24 часа'):
                await self.guard_action(20,'guard_escape')
        with patch('arena_slave_guards.time.time',return_value=ts+86400):
            self.assertNotEqual((await self.guard_action(20,'guard_escape'))['battle'],result['battle'])

    def test_old_guard_deadline_is_extended_once(self):
        with closing(sqlite3.connect(':memory:')) as connection:
            connection.execute('CREATE TABLE slave_guard_attempts(chat INTEGER,worker INTEGER,next INTEGER,losses INTEGER,PRIMARY KEY(chat,worker))')
            connection.execute('INSERT INTO slave_guard_attempts VALUES(-100,20,?,1)',(20000+8*3600,))
            db=SimpleNamespace(connection=connection)
            guards.connect(db)
            guards.connect(db)
            self.assertEqual(connection.execute('SELECT next,losses,attempted_at FROM slave_guard_attempts').fetchone(),
                             (20000+86400,1,20000))
