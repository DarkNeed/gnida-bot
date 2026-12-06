from copy import deepcopy
import json
import unittest

import arena_cultist as cult
import arena_summons as summons
import arena_unified_queue as queue
from arena_encounters import create_encounter
from arena_engine import BUILTIN_SKILLS, FIGHTER_CLASSES, create_battle_state
from arena_raid_engine import BOSS_SKILLS, create_raid_state

SKILLS = {**BUILTIN_SKILLS, **BOSS_SKILLS}


class Hits:
    def random(self):
        return .4

    def uniform(self, *_):
        return 1


def source(uid, klass='cultist'):
    branch = 'cultist_shub' if klass == 'cultist' else ''
    return dict(slave_id=uid, owner_id=uid, class_id=klass, level=20,
                archclass_id=branch, archclass_stage=20,
                loadout=cult.branch_loadout(branch) if branch else ['bum_punch'])


def summon(owner, target, *, predator=False, hp=None):
    cult.after_action(owner, target, SKILLS['cult_brood'], True)
    unit = owner['rpg_state']['cult_brood']
    unit['predator'] = predator
    if hp is not None:
        unit['hp'] = hp
    return unit


def action(data, actor, skill, target, end=None):
    event = queue.submit(data, actor, skill, target, SKILLS, ident=queue.choice(data, actor))
    if end is not None:
        event['end'] = end
    return event


def encounter(count=1):
    data = create_encounter([dict(actor_id=10, fighter_id=10, personal=True, slave_owner=10)],
                            [source(10)], FIGHTER_CLASSES, SKILLS, ['goblin']*count, 30)
    data.update(unified_version=3, qte_modes={})
    for fighter in [data['players']['10']['fighter'], *data['enemies'].values()]:
        fighter['hp'] = fighter['stats']['max_hp'] = 1000
    return data


class SummonTests(unittest.TestCase):
    def test_pvp_can_target_enemy_brood_no_qte_or_player_slot(self):
        data = create_battle_state(source(10), source(20, 'warrior'), action_queue_version=True)
        data['qte_modes'] = {'10': True, '20': True}
        owner, rival = data['sides'].values()
        summon(owner, rival, hp=1)
        target, = summons.units(data)
        self.assertEqual(queue.ready(data), ['a', 'b'])
        with self.assertRaisesRegex(ValueError, 'живого противника'):
            action(data, 'a', 'bum_punch', target)
        health = owner['hp']
        action(data, 'b', 'bum_punch', target, .5)
        action(data, 'a', 'defend', 'b', 1.5)
        queue.advance(data, SKILLS, Hits())
        self.assertEqual(owner['hp'], health)
        self.assertFalse(summons.units(data))
        self.assertNotIn('_queue_wait', data)
        self.assertGreaterEqual(owner['cooldowns']['cult_brood'], 3)
        self.assertTrue(any(e.get('source') == 'b' and e.get('target') == target for e in data['log']))
        summon(owner, rival)
        self.assertNotIn(target, summons.units(data))

    def test_predator_has_a_persisted_autocast_and_dies_with_owner(self):
        data = encounter()
        owner, enemy = data['players']['10']['fighter'], data['enemies']['e1']
        summon(owner, enemy, predator=True)
        queue.initialize(data, SKILLS)
        data = json.loads(json.dumps(data))
        ident, = summons.units(data)
        pending = [e for e in queue.public(data, 10)['entries'] if e['actor'] == ident]
        self.assertEqual([e['skill'] for e in pending], [summons.BITE])
        action(data, '10', 'defend', 'e1', 4.)
        queue.advance(data, SKILLS, Hits())
        strikes = [e for e in data['log'] if e['actor'] == ident and e.get('skill') == summons.BITE]
        self.assertTrue(strikes)
        self.assertGreater(strikes[0]['damage'], 1, 'root grasp is not a one-point tick')
        self.assertEqual(queue.ready(data), ['10'])
        data['players']['10']['fighter']['hp'] = 0
        queue.advance(data, SKILLS, Hits())
        self.assertTrue(data['finished'])
        self.assertNotIn(ident, summons.troop(data))
        self.assertEqual(queue.clock(data)['pending'], [])

    def test_wounded_or_exposed_brood_gets_native_enemy_cast(self):
        data = encounter()
        enemy, owner = data['enemies']['e1'], data['players']['10']['fighter']
        unit = summon(owner, enemy, hp=1)
        before = owner['hp']
        queue.initialize(data, SKILLS)
        key, = summons.units(data)
        self.assertEqual(data['enemy_intents']['e1']['targets'], [key])
        action(data, '10', 'defend', 'e1', queue.clock(data)['pending'][0]['end'] + .2)
        queue.advance(data, SKILLS, Hits())
        self.assertEqual(unit['hp'], 0)
        self.assertEqual(owner['hp'], before)
        self.assertTrue(any(e['target'] == key and e.get('damage',0) > 0 for e in data['log']))

    def test_only_one_mob_at_a_time_prepares_a_direct_hit_on_a_summon(self):
        data = encounter(3)
        owner = data['players']['10']['fighter']
        summon(owner, data['enemies']['e1'], hp=8)
        for enemy in data['enemies'].values():
            enemy['own_turns'] = 1
        key, = summons.units(data)
        queue.initialize(data, SKILLS)
        planned = queue.clock(data)['pending']
        self.assertEqual(sum(e['target'] == key for e in planned), 1)
        self.assertEqual(sum(e['target'] == '10' for e in planned), 2)
        queue.intercept(data, 10, 'e1', SKILLS)
        # A redirect reserves the existing attack; subsequent hostile casts
        # shouldn't pile onto its original target either.
        planned.pop(1)
        queue.initialize(data, SKILLS)
        replanned = queue.clock(data)['pending']
        self.assertEqual(len(replanned), 3)
        self.assertTrue(all(e['target'] == '10' for e in replanned))

    def test_solo_can_intercept_brood_cast_and_cancel_before_committing(self):
        data = encounter()
        enemy, owner = data['enemies']['e1'], data['players']['10']['fighter']
        enemy['own_turns'] = 1
        unit = summon(owner, enemy)
        queue.initialize(data, SKILLS)
        key, = summons.units(data)
        event, = queue.clock(data)['pending']
        self.assertEqual(event['target'], key)
        queue.intercept(data, 10, 'e1', SKILLS)
        self.assertEqual(event['target'], '10')
        self.assertEqual(data['enemy_intents']['e1']['original_target'], key)
        queue.intercept(data, 10, 'e1', SKILLS)
        self.assertEqual(event['target'], key)
        self.assertNotIn('interceptor', data['enemy_intents']['e1'])
        queue.intercept(data, 10, 'e1', SKILLS)
        resource = owner['resource']
        action(data, '10', 'defend', 'e1', event['end'] + .2)
        self.assertEqual(owner['resource'], resource - 8)
        queue.advance(data, SKILLS, Hits())
        self.assertLess(owner['hp'], 1000)
        self.assertEqual(unit['hp'], unit['max_hp'])

    def test_pve_redirects_to_player_without_cover_in_defense_forecast(self):
        data = create_battle_state(source(10), source(0, 'warrior'), action_queue_version=True)
        data['qte_modes'] = {'10': True}
        owner, rival = data['sides'].values()
        rival['own_turns'] = 1
        summon(owner, rival)
        queue.initialize(data, SKILLS)
        npc, = queue.clock(data)['pending']
        self.assertTrue(npc['target'].startswith('brood:a:'))
        queue.intercept(data, 10, 'b', SKILLS)
        resource = owner['resource']
        action(data, 'a', 'defend', 'b', npc['end'] + .2)
        self.assertEqual(owner['resource'], resource - 8)
        queue.advance(data, SKILLS, Hits())
        stage, = queue.stages(data, 'a', SKILLS)
        self.assertNotIn('cult_cover', stage['members'][0])

    def test_raid_snapshot_marks_real_removal_instead_of_missing_data(self):
        from arena_raid_engine import raid_snapshot
        data = encounter()
        owner = data['players']['10']['fighter']
        self.assertEqual(raid_snapshot(data)['_summons'], {})
        unit = summon(owner, data['enemies']['e1'])
        previous = raid_snapshot(data)['_summons']
        unit['hp'] = 0
        self.assertEqual(raid_snapshot(data)['_summons'], {})
        self.assertEqual(next(iter(previous.values()))['hp'], unit['max_hp'])

    def test_area_hits_both_even_solo_without_using_protector_twice(self):
        base = encounter()
        base['enemy_intents']['e1']['area'] = True
        with_brood = deepcopy(base)
        owner = with_brood['players']['10']['fighter']
        summon(owner, with_brood['enemies']['e1'])
        key, = summons.units(with_brood)
        for state in [base, with_brood]:
            queue.initialize(state, SKILLS)
            action(state, '10', 'defend', 'e1', queue.clock(state)['pending'][0]['end'] + .2)
            queue.advance(state, SKILLS, Hits())
        self.assertEqual(owner['hp'], base['players']['10']['fighter']['hp'])
        self.assertTrue(any(e['target'] == key and e.get('damage',0) > 0 for e in with_brood['log']))
        self.assertEqual(base['enemies']['e1']['own_turns'], with_brood['enemies']['e1']['own_turns'])

    def test_shared_defense_forecast_disables_cover_for_area_only(self):
        data = encounter(2)
        data['qte_modes']['10'] = True
        data['enemy_intents']['e1']['area'] = True
        summon(data['players']['10']['fighter'], data['enemies']['e1'])
        queue.initialize(data, SKILLS)
        for event in queue.clock(data)['pending']:
            event['end'] = 1.
        action(data, '10', 'defend', 'e1', 4.)
        queue.advance(data, SKILLS, Hits())
        stage, = queue.stages(data, '10', SKILLS)
        exposures = {m['encounter_enemy']: 'cult_cover' in m for m in stage['members']}
        self.assertEqual(exposures, {'e1': False, 'e2': True})
        self.assertEqual(stage['cult_cover']['percent'], 30)

    def test_scripted_raid_sweep_also_hits_the_brood(self):
        data = create_raid_state([dict(actor_id=10, fighter_id=10, personal=True, slave_owner=10)],
                                 [source(10)], FIGHTER_CLASSES, BUILTIN_SKILLS, 'iron', unified=True)
        data['qte_modes'] = {}
        owner, boss = data['players']['10']['fighter'], data['boss']
        owner['hp'] = owner['stats']['max_hp'] = 1000
        self.assertTrue(data['intent']['area'])
        summon(owner, boss)
        key, = summons.units(data)
        action(data, '10', 'defend', 'boss', 4.)
        queue.advance(data, SKILLS, Hits())
        self.assertTrue(any(e['actor'] == 'boss' and e['target'] == key and e.get('damage',0) > 0 for e in data['log']))


class OtherSummonsTests(unittest.TestCase):
    def duel(self, klass='mage', branch='mage_necromancer'):
        loadout = ['mana_barrier','mana_focus','mana_shot','arch_mage_necromancer'] if klass=='mage' else [
            'arch_ring_fauvist','first_stroke','unfinished_portrait','last_stroke']
        first = dict(source(10, klass), archclass_id=branch, loadout=loadout)
        data = create_battle_state(first, source(0, 'warrior'), action_queue_version=True)
        for side in data['sides'].values():
            side['hp'] = side['stats']['max_hp'] = 1000
        queue.initialize(data, SKILLS)
        queue.clock(data)['pending'][0]['end'] = 100
        return data

    def act(self, data, skill, period=1.5, rng=None):
        action(data, 'a', skill, 'b', queue.clock(data)['time']+period)
        queue.advance(data, SKILLS, rng or Hits())

    def test_necromancer_builds_souls_even_after_summon_dies(self):
        class Miss(Hits):
            def random(self):
                return .999

        data = self.duel()
        owner = data['sides']['a']
        self.act(data, 'mana_barrier', .75)
        self.assertEqual(owner['rpg_state']['souls'], 1)
        owner['summon_entities'][summons.SKELETON]['hp'] = 0
        self.act(data, 'mana_shot', rng=Miss())
        self.assertNotIn('soul_fragments', owner['rpg_state'])
        self.act(data, 'mana_shot')
        self.assertEqual(owner['rpg_state']['soul_fragments'], 1)
        self.act(data, 'mana_focus')
        self.act(data, 'mana_barrier', .75)
        self.assertEqual(owner['rpg_state']['souls'], 1, 'recasting does not grant another free soul')
        owner['summon_entities'][summons.SKELETON]['hp'] = 0
        self.act(data, 'mana_shot')
        self.assertEqual(owner['rpg_state']['souls'], 2)
        self.assertFalse(summons.units(data))
        self.act(data, 'arch_mage_necromancer')
        self.assertEqual(owner['rpg_state']['souls'], 0)
        self.assertNotIn('soul_fragments', owner['rpg_state'], 'spending souls does not start the next charge')

    def test_soul_progress_cannot_be_duplicated_by_multiple_hits_in_a_cast(self):
        owner = self.duel()['sides']['a']
        self.assertFalse(summons.soul_from_spell(owner))
        self.assertFalse(summons.soul_from_spell(owner))
        owner['own_turns'] += 1
        self.assertEqual(summons.soul_from_spell(owner), 'души 1/3')

    def test_summon_hp_scales_with_owner_and_caps_for_extreme_stats(self):
        data = encounter()
        owner = data['players']['10']['fighter']
        kinds = (*summons.UNDEAD, summons.EFFIGY)
        owner['stats']['max_hp'] = 100
        summons.raise_units(owner, kinds)
        summon(owner, data['enemies']['e1'])
        low = {u['kind']:u['hp'] for u in summons.public(data).values()}
        self.assertGreater(low[summons.WARDEN], low[summons.SKELETON])
        self.assertGreaterEqual(min(low.values()), 46)
        self.assertEqual(len(low), 5)
        owner['stats']['max_hp'] = 250
        summons.raise_units(owner, kinds)
        summon(owner, data['enemies']['e1'])
        for u in summons.public(data).values():
            self.assertGreater(u['hp'], low[u['kind']])
        owner['stats']['max_hp'] = 10_000
        summons.raise_units(owner, kinds)
        summon(owner, data['enemies']['e1'])
        self.assertLessEqual(max(u['hp'] for u in summons.public(data).values()), 106)

    def test_skeleton_switches_from_a_fallen_enemy_without_restarting_cast(self):
        data = encounter(2)
        owner = data['players']['10']['fighter']
        summons.raise_units(owner, (summons.SKELETON,))
        queue.initialize(data, SKILLS)
        key, = summons.units(data)
        cast, = [e for e in queue.clock(data)['pending'] if e['actor'] == key]
        self.assertEqual(cast['target'], 'e1')
        action(data, '10', 'defend', 'e2', cast['end'] + .6)
        data['enemies']['e1']['hp'] = 0
        queue.advance(data, SKILLS, Hits())
        strike, = [e for e in data['log'] if e['actor'] == key and e.get('damage', 0)]
        self.assertEqual(strike['target'], 'e2')
        self.assertEqual(strike['cast_at'], cast['end'])

    def test_mid_fight_migration_keeps_remaining_charges_without_duplicate_follow_up(self):
        old=self.duel()
        owner=old['sides']['a']
        owner.pop('board_summons')
        owner['rpg_state']={'summon':2,'summon_power':6,'summon_fresh':False,'souls':1}
        old['_queue_wait']={'pending_test':True}
        queue.initialize(old,SKILLS)
        self.assertEqual(owner['rpg_state']['summon'],2)
        self.assertFalse(summons.public(old))
        old.pop('_queue_wait')
        queue.initialize(old,SKILLS)
        unit_key, = summons.units(old)
        self.assertEqual(summons.public(old)[unit_key]['remaining'],2)
        self.assertNotIn('summon',owner['rpg_state'])
        old=json.loads(json.dumps(old))
        queue.initialize(old,SKILLS)
        self.assertEqual(list(summons.units(old)),[unit_key])
        self.assertEqual(sum(e['actor']==unit_key for e in queue.clock(old)['pending']),1)
        self.act(old,'defend',2.4)
        self.assertEqual(summons.public(old)[unit_key]['remaining'],1)
        self.assertEqual(old['sides']['a']['rpg_state']['souls'],2)

    def test_player_can_destroy_the_warden_without_targeting_necromancer(self):
        mage=dict(source(10,'mage'),archclass_id='mage_necromancer',loadout=['mana_barrier','mana_focus'])
        data=create_battle_state(mage,source(20,'warrior'),action_queue_version=True)
        owner=data['sides']['a']
        hp=owner['hp']
        summons.enable(data)
        summons.raise_units(owner,(summons.WARDEN,summons.EXECUTIONER))
        owner['summon_entities'][summons.WARDEN]['hp']=1
        guard,= [k for k,u in summons.public(data).items() if u['kind']==summons.WARDEN]
        action(data,'b','bum_punch',guard,.5)
        action(data,'a','defend','b',1.)
        queue.advance(data,SKILLS,Hits())
        self.assertEqual(owner['hp'],hp)
        self.assertNotIn(guard,summons.public(data))
        self.assertEqual([u['kind'] for u in summons.public(data).values()],[summons.EXECUTIONER])

    def test_live_skeleton_attack_is_independent_and_three_is_the_limit(self):
        data = self.duel()
        self.act(data, 'mana_barrier', 1.)
        owner = data['sides']['a']
        key, = summons.units(data)
        self.assertTrue(key.startswith('summon:a:skeleton:'))
        self.assertNotIn('summon',owner.get('rpg_state',{}))
        self.assertEqual(queue.ready(data),['a'])
        for _ in range(3):
            self.act(data, 'defend', 2.2)
        attacks = [e for e in data['log'] if e.get('source')==key and e.get('skill')=='summon_skeleton']
        self.assertEqual(len(attacks),3)
        self.assertEqual(owner['rpg_state']['souls'],3)
        self.assertNotIn(key,summons.units(data))

    def test_death_servants_keep_independent_hp_guards_and_queue(self):
        data = self.duel()
        owner = data['sides']['a']
        owner['rpg_state']={'souls':3}
        self.act(data, 'mana_barrier', 1.)
        live = {u['kind']:(k,u) for k,(_,_,u) in summons.units(data).items()}
        warden, executor = live[summons.WARDEN], live[summons.EXECUTIONER]
        self.assertEqual([warden[1]['hp'],executor[1]['hp']],[106,79])
        self.assertEqual(owner['rpg_state']['souls'],0)
        self.assertEqual(cult.incoming(owner,40),(26,14))
        self.assertEqual(warden[1]['hp'],92)
        warden[1]['hp']=0
        self.assertEqual(cult.incoming(owner,40),(40,0))
        self.act(data,'defend',3.)
        self.assertTrue(any(e.get('source')==executor[0] for e in data['log']))
        self.assertNotIn(warden[0],summons.units(data))

    def test_effigy_only_bites_after_native_attack_and_guards_after_support(self):
        data = self.duel('ring','ring_fauvist')
        owner = data['sides']['a']
        self.act(data,'arch_ring_fauvist')
        key, = summons.units(data)
        self.assertFalse(any(e['actor']==key for e in queue.clock(data)['pending']))
        self.act(data,'unfinished_portrait')
        self.assertEqual(cult.incoming(owner,25),(20,5))
        self.act(data,'first_stroke')
        self.assertEqual(cult.incoming(owner,25),(25,0))
        self.assertTrue(any(e['actor']==key for e in queue.clock(data)['pending']))
        self.act(data,'defend',2)
        self.assertEqual(sum(e.get('source')==key and e.get('skill')=='summon_effigy' for e in data['log']),1)
        self.assertFalse(summons.effigy_active(owner))

    def test_scripted_aoe_hits_both_servants(self):
        mage = dict(source(10,'mage'),archclass_id='mage_necromancer',loadout=['mana_barrier'])
        data = create_raid_state([dict(actor_id=10, fighter_id=10, personal=True, slave_owner=10)],
                                 [mage],FIGHTER_CLASSES,BUILTIN_SKILLS,'iron',unified=True)
        data['qte_modes'] = {}
        owner = data['players']['10']['fighter']
        owner['hp'] = owner['stats']['max_hp'] = 1000
        summons.enable(data)
        summons.raise_units(owner,(summons.WARDEN,summons.EXECUTIONER))
        expected=set(summons.units(data))
        action(data,'10','defend','boss',4)
        queue.advance(data,SKILLS,Hits())
        targets={e['target'] for e in data['log'] if e['actor']=='boss' and e.get('damage',0)>0}
        self.assertTrue(expected|{'10'} <= targets)

    def test_splash_is_weaker_than_the_same_attack_targeting_the_summon(self):
        from arena_raid_engine import native_attack
        data = encounter()
        owner = data['players']['10']['fighter']
        summons.raise_units(owner, (summons.SKELETON,))
        key, = summons.units(data)
        unit = summons.troop(data)[key]
        enemy = data['enemies']['e1']
        enemy['stats']['physical_attack'] = 52
        skill = 'bum_punch'
        direct = native_attack(deepcopy(enemy), deepcopy(unit), skill, SKILLS, Hits())['damage']
        data.update(_scripted_brood_areas={skill: ('e1', [key])}, _qte_boss_phase=True)
        native_attack(enemy, owner, skill, SKILLS, Hits(), raid_context=data)
        splash = data['log'][-1]
        self.assertEqual(splash['target'], key)
        self.assertGreater(splash['damage'], 0)
        self.assertLess(splash['damage'], direct)
