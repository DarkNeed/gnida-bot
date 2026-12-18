import json
import math
from pathlib import Path
import random
import subprocess
import unittest
from unittest.mock import Mock

import arena_aventurine as aven
import arena_slave_guards as guards
from arena_engine import BUILTIN_SKILLS, create_battle_state, resolve_skill
from arena_raid_engine import pair_state
from arena_unified_queue import advance, choice, initialize, submit
from arena_web import battle_view
from database import Database


class AventurineCombatTests(unittest.TestCase):
    def setUp(self):
        human=dict(class_id='warrior',level=20,owner_id=10,slave_id=10)
        enemy=dict(class_id='mage',level=23,owner_id=0,slave_id=0)
        self.battle=create_battle_state(human,enemy,action_queue_version=True)
        self.player,self.boss=self.battle['sides'].values()
        self.player['hp']=self.player['stats']['max_hp']=600
        aven.prepare(self.boss)
        self.skills=aven.battle_catalog(BUILTIN_SKILLS,self.battle)

    def test_shield_absorbs_only_remaining_hp_and_grants_one_charge(self):
        self.assertEqual(aven.absorb(self.boss,30),(0,30))
        left=aven.STARTING_WARD_HP-30
        self.assertEqual(aven.effect(self.boss,'aven_ward')['value'],left)
        self.assertEqual(self.boss['aventurine']['blind'],3)
        self.assertTrue(aven.resist(self.boss,{'kind':'stun'}))
        self.assertFalse(aven.resist(self.boss,{'kind':'stun'}))
        self.assertEqual(aven.absorb(self.boss,70),(70-left,left))
        self.assertIsNone(aven.effect(self.boss,'aven_ward'))
        self.assertEqual(aven.absorb(self.boss,120),(120,0))
        self.assertEqual(self.boss['aventurine']['blind'],4)

    def test_seven_hit_counter_and_qte_use_one_damage_budget(self):
        from arena_qte_live import challenge
        from arena_qte_patterns import profile, replay
        self.boss['aventurine']['blind']=7
        self.assertEqual(aven.choose(self.boss),aven.LOADED)
        skill=self.skills[aven.LOADED]
        stage=challenge('defense',self.boss,self.player,skill,10,skills=self.skills)
        self.assertEqual(stage['strikes'],7)
        self.assertEqual(profile(stage['profile'])['kind'],'casino_jackpot')
        self.assertEqual(profile(stage['profile'])['strikes'],7)
        self.assertEqual(set(c['strike'] for c in replay(stage,{'abort':True},999)['contacts']),set(range(7)))
        before=self.player['hp']
        report=resolve_skill(pair_state(self.boss,self.player),'a',aven.LOADED,self.skills,random.Random(1),
                             advance_turn=False,qte=dict(dodge=[False]*7,luck_accuracy=False))
        self.assertEqual(len(report['hit_results']),7)
        self.assertEqual(before-self.player['hp'],report['damage'])
        self.assertEqual(self.boss['aventurine']['blind'],0)

    def test_seven_hit_defense_replays_the_same_in_browser(self):
        from arena_qte_live import challenge
        from arena_qte_combined import combine, duration, replay
        move=challenge('defense',self.boss,self.player,self.skills[aven.LOADED],10,skills=self.skills)
        move.update(encounter_enemy='b',seed=711)
        stage=combine([move],10,self.player['hp'])
        proof=dict(ticks=math.ceil(duration(stage)*120-1e-7),inputs=[])
        server=replay(stage,proof,999)['sources']['b']['pattern_dodge']['contacts']
        client=subprocess.run(['node','tests/qte_combined_trace.cjs'],input=json.dumps(dict(stage=stage,proof=proof)),
                              text=True,encoding='utf-8',capture_output=True,check=True)
        observed=json.loads(client.stdout)['b']
        self.assertTrue(server)
        self.assertEqual(observed,server)

    def test_defense_uses_gambler_patterns_without_wagering_money(self):
        from arena_qte_live import challenge
        from arena_qte_patterns import profile
        families={aven.FOUNTAIN:'casino_cards',aven.STAKES:'casino_dice',aven.INVEST:'casino_slots',
                  aven.ROULETTE:'casino_roulette',aven.LOADED:'casino_jackpot',aven.COLLECT:'casino_dice'}
        for move,family in families.items():
            stage=challenge('defense',self.boss,self.player,self.skills[move],10,skills=self.skills)
            self.assertEqual(profile(stage['profile'])['kind'],family)
            self.assertNotIn('casino_mode',stage)

    def test_wager_win_breaks_the_shield_and_loss_queues_punishment(self):
        self.player['resource']=40
        self.boss['aventurine']['wager']=6
        good=Mock();good.randint.side_effect=[4,5]
        self.assertIn('Выигрыш',aven.settle_wager(self.player,self.boss,2,good))
        self.assertEqual(self.player['resource'],60)
        self.assertIsNone(aven.effect(self.boss,'aven_ward'))
        self.assertIsNotNone(aven.effect(self.player,'aven_lucky'))
        self.assertEqual(aven.settle_wager(self.player,self.boss,2,good),'')
        self.boss['aventurine']['wager']=6
        tie=Mock();tie.randint.side_effect=[3,3]
        self.assertIn('Проигрыш',aven.settle_wager(self.player,self.boss,2,tie))
        self.assertEqual(aven.choose(self.boss),aven.COLLECT)

    def test_second_phase_and_real_queue_play(self):
        self.boss['hp']=120
        aven.after_action(self.player,self.boss,BUILTIN_SKILLS['bum_punch'],False,None,random.Random(3))
        self.assertEqual(self.boss['aventurine']['phase'],2)
        initialize(self.battle,self.skills)
        rng=random.Random(23)
        for _ in range(12):
            if self.battle['finished']:break
            submit(self.battle,'a','defend','b',self.skills,ident=choice(self.battle,'a'))
            advance(self.battle,self.skills,rng)
        self.assertTrue(any(event.get('skill_id')==aven.WAGER for event in self.battle['log']),self.battle['log'])
        self.assertTrue(any('против' in event['text'] and 'Всё или ничего' in event['text'] for event in self.battle['log']))


class AventurineGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_personal_owner_can_assign_and_view_is_boss_level_23(self):
        db=Database(':memory:')
        await db.connect()
        self.addAsyncCleanup(db.close)
        chat=-100
        await db.upsert_chat(chat,'Тест')
        for actor in (aven.OWNER_ID,10,20):
            await db.upsert_user(chat,actor,str(actor),str(actor))
        db.connection.execute('INSERT INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(?,?,?,1)',(chat,20,aven.OWNER_ID))
        db.connection.commit()
        personal=guards.public(db,chat,aven.OWNER_ID)['guards'][0]
        self.assertEqual((personal['personal'],personal['level']),(True,23))
        self.assertFalse(guards.public(db,chat,10)['guards'])
        self.assertEqual(db.connection.execute('SELECT count(*) FROM slave_guards').fetchone()[0],0)
        with self.assertRaisesRegex(ValueError,'не твой'):
            await guards.action(db,chat,10,dict(action='guard_assign',nonce='fake-owner',guard=personal['id'],worker=20))
        self.assertEqual(guards.occupied_slots(db,chat,aven.OWNER_ID),0)
        self.assertEqual(guards.public(db,chat,20)['escape']['guard']['name'],aven.NAME)
        with db.connection:
            db.connection.execute('INSERT INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(?,?,?,1)',(chat,10,aven.OWNER_ID))
            db.connection.execute('INSERT INTO slave_guard_attempts(chat,worker,next,losses,attempted_at) VALUES(?,?,0,2,0)',(chat,20))
        await guards.action(db,chat,aven.OWNER_ID,dict(action='guard_assign',nonce='pin-guard',guard=personal['id'],worker=10))
        self.assertEqual(guards.public(db,chat,20)['escape']['guard']['name'],'Дежурный')
        self.assertEqual(guards.public(db,chat,10)['escape']['guard']['name'],aven.NAME)
        await guards.action(db,chat,aven.OWNER_ID,dict(action='guard_assign',nonce='auto-guard',guard=personal['id'],worker=None))
        self.assertEqual(guards.public(db,chat,20)['escape']['guard']['name'],aven.NAME)
        self.assertNotIn(aven.LOADED,(await db.get_fighter_catalog())[1])
        await db.arena_combat_settings(20,enabled=False)
        result=await guards.action(db,chat,20,dict(action='guard_escape',nonce='escape-test'))
        row=db._arena_row_locked(result['battle'])
        view=(await battle_view(db,row,20))['state']['sides']['b']
        self.assertEqual((view['name'],view['level'],view['sprite_url']),(aven.NAME,23,aven.sprite(1)))
        self.assertTrue(all(Path(art.replace('/static/','webapp/')).is_file() for art in aven.PHASE_SPRITES))
        self.assertIn(aven.WAGER,[s['skill_id'] for s in view['skill_details']])
        with self.assertRaisesRegex(ValueError,'Навык недоступен'):
            await db.arena_interactive_action(row['token'],20,row['revision'],'skill',aven.LOADED)
        acted=await db.arena_interactive_action(row['token'],20,row['revision'],'skill','bum_punch')
        self.assertTrue(json.loads(acted['state_json'])['log'])
        phase_two=json.loads(acted['state_json'])
        phase_two['sides']['b']['aventurine']['phase']=2
        view=(await battle_view(db,dict(acted,state_json=json.dumps(phase_two)),20))['state']['sides']['b']
        self.assertEqual(view['sprite_url'],aven.sprite(2))
