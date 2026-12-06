"""Seasonal preview rules; do not open the live database."""
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import arena_mirror_effects
import arena_winter_combat as combat
from tools.preview_winter import WinterDB, change_shop, wallet
from database import Database
from arena_assets import render_arena_index


class WinterRules(unittest.TestCase):
    def test_hard_boss_waves_replace_both_slots_and_clear_only_their_pending_casts(self):
        normal=combat.enemy({'stats':{}},'boss','e1',party=True)
        boss=combat.enemy({'stats':{}},'boss','e1',party=True,hard=True)
        self.assertEqual(boss['level'],25)
        self.assertGreater(boss['stats']['max_hp'],normal['stats']['max_hp']*2)
        self.assertGreater(boss['stats']['magic_attack'],normal['stats']['magic_attack']*2)
        units={'e1':boss,'e2':normal,'e3':normal}
        data=dict(winter=dict(hard=True),enemies=units,boss=boss,players={},phase=1,round=1,log=[])
        from arena_unified_queue import clock
        for phase,wave in enumerate(combat.HARD_WAVES,1):
            clock(data)['pending']=[{'actor':key} for key in ('e1','e2','e3','player')]
            combat.summon_pair(data,phase)
            self.assertEqual(tuple(units[k]['winter_unit'] for k in ('e2','e3')),wave)
            self.assertTrue(all(units[k]['hp']>100 for k in ('e2','e3')))
            self.assertEqual([event['actor'] for event in clock(data)['pending']],['e1','player'])
            self.assertEqual(data['log'][-1]['winter_event'],'summon_pair')
            for count,key in ((2,'e2'),(1,'e3')):
                effect=next(e for e in boss['effects'] if e['id']=='winter_retinue')
                self.assertEqual(effect['stacks'],count)
                self.assertAlmostEqual(effect['value'],1-.18*count)
                units[key]['hp']=0
                combat.update_retinue(data)
            self.assertFalse(any(e['id']=='winter_retinue' for e in boss['effects']))

    def test_boss_hats_require_explicit_seasonal_flag(self):
        root=Path(__file__).resolve().parents[1]/'webapp'
        self.assertNotIn('data-winter-boss-hats',render_arena_index(root))
        self.assertIn('data-winter-boss-hats="1"',render_arena_index(root,winter_boss_hats=True))

    def test_shop_separates_experience_coin_and_boss_trophies(self):
        value=wallet();value.update(slices=100,stones=1)
        for _ in range(3):
            change_shop(value,'buy','herring')
        with self.assertRaisesRegex(ValueError,'Лимит'):
            change_shop(value,'buy','herring')
        xp=change_shop(value,'eat','herring')[1]
        self.assertEqual((value['xp'],xp,value['pack']['herring']),(175,175,2))
        change_shop(value,'buy','pom')
        change_shop(value,'equip','pom')
        self.assertEqual(value['equipped'],{'Голова':'pom'})
        change_shop(value,'equip','pom')
        self.assertFalse(value['equipped'])
        with self.assertRaisesRegex(ValueError,'королевская косточка'):
            change_shop(value,'buy','crown')
        change_shop(value,'buy','crate')
        self.assertEqual((value['stones'],value['slices']),(0,11))
        value['royal_stones']=1
        change_shop(value,'buy','crown')
        self.assertEqual((value['royal_stones'],value['pack']['crown']),(0,1))
        with self.assertRaisesRegex(ValueError,'уже в коллекции'):
            change_shop(value,'buy','crown')

    def test_short_cast_discount_keeps_paid_price_after_commit_and_then_clears(self):
        a=dict(stats=dict(speed=21),effects=[],winter_perks={'pom':'ready'})
        quick=combat.SKILLS['winter_tap']
        long=combat.SKILLS['winter_crack']
        with ExitStack() as stack:
            combat.hooks(stack)
            self.assertEqual(arena_mirror_effects.gift_cost(a,quick),0)
            self.assertEqual(arena_mirror_effects.gift_cost(a,long),23)
            a.update(winter_discount=quick.skill_id,winter_perks={'pom':True})
            self.assertEqual(arena_mirror_effects.gift_cost(a,quick),0)
            del a['winter_discount']
            self.assertEqual(arena_mirror_effects.gift_cost(a,quick),6)

    @unittest.skipUnless(shutil.which('node'),'Node needed for browser geometry parity')
    def test_all_authored_patterns_match_browser(self):
        root=Path(__file__).resolve().parents[1]
        js=(root/'tools/winter_patterns.js').read_text(encoding='utf-8')
        samples=[[key,i,x,y,a] for key in combat.MOVES for i,x,y,a in ((0,231,159,.6),(1,66,232,2.5),(0,707,9,.1),(1,9,309,3))]
        script=js.replace('__BLOCK_BOOK__',json.dumps({key:combat.block_pattern(key) for key in combat.MOVES})).replace('__RHYTHM__','{}')
        script+='''
const cases=JSON.parse(require('node:fs').readFileSync(0,'utf-8'));
const result=cases.map(([key,i,x,y,angle])=>{
 const out=[];WinterPatterns.prepare({player:{x,y}},{index:i,angle},(...a)=>out.push(a),'winter_'+key);return out;
});
process.stdout.write(JSON.stringify(result));
'''
        result=json.loads(subprocess.run(['node','-e',script],input=json.dumps(samples),
                                        text=True,capture_output=True,check=True).stdout)
        def compare(a,b):
            if isinstance(a,dict):
                self.assertEqual(set(a),set(b))
                for k in a:compare(a[k],b[k])
            elif isinstance(a,(tuple,list)):
                self.assertEqual(len(a),len(b))
                for x,y in zip(a,b):compare(x,y)
            elif type(a) in (float,int):self.assertAlmostEqual(a,b,places=8)
            else:self.assertEqual(a,b)
        for sample,actual in zip(samples,result):
            with self.subTest(sample=sample): compare(combat.pattern(*sample),actual)

    def test_hunt_projectiles_are_denser_and_faster_without_changing_boss_helpers(self):
        from math import hypot
        for key,count in (('dash',6),('seeds',14),('rot',9),('puddle',6)):
            with self.subTest(key=key):
                shapes=[p for p,_,_ in combat.pattern('hunt_'+key,0,240,170,0) if p['type']=='bullet']
                self.assertEqual(len(shapes),count)
                self.assertGreaterEqual(min(hypot(p['vx'],p['vy']) for p in shapes),330)
                self.assertEqual(combat.block_pattern('hunt_'+key),combat.block_pattern(key))
                if key!='puddle':
                    self.assertEqual(combat.enemy({'stats':{}},key,'e1',hard=True)['loadout'],['winter_'+key])

    def test_revised_waves_are_denser_and_the_puddles_really_grow(self):
        from math import hypot
        from arena_qte_patterns import geometry
        for kind,count,origins in (('hunt_dash_v2',10,5),('roll_v2',12,5),('hat_v2',7,3)):
            shapes=[p for p,_,_ in combat.pattern(kind,0,320,160,.8) if p['type']=='bullet']
            self.assertEqual(len(shapes),count)
            self.assertTrue(all(hypot(h['vx'],h['vy'])>420 for h in shapes))
            self.assertGreaterEqual(len({(h['x'],h['y']) for h in shapes}),origins)
        puddles=combat.pattern('hunt_puddle_v2',0,320,160,.8)
        self.assertEqual(len(puddles),8)
        self.assertGreater(max(p['x'] for p,_,_ in puddles)-min(p['x'] for p,_,_ in puddles),580)
        for shape,at,life in puddles:
            h=dict(shape,start=at)
            self.assertEqual(geometry(h,at)['r'],9)
            self.assertGreater(geometry(h,at+.24)['r'],9)
            self.assertEqual(geometry(h,at+life)['r'],h['growTo'])

    def test_final_punishes_idle_corners_and_drips_can_hit_an_idle_player(self):
        from arena_qte_patterns import defense, defense_step, HZ, profile
        from arena_qte_unique import review_catalog
        stats=dict(accuracy=75,evasion=25,enemyAccuracy=75,enemyEvasion=25)
        entries={s['base_id']:s for s in review_catalog()}
        for sid,spots in (('winter_final_v2',((6,6),(714,6),(714,314),(6,314))),
                          ('winter_hunt_puddle_v2',((230,160),(6,314),(600,52)))):
            for x,y in spots:
                with self.subTest(sid=sid,x=x,y=y):
                    state=defense(profile(entries[sid]),stats,37)
                    state['player'].update(x=x,y=y)
                    for _ in range(round(7.8*HZ)):
                        defense_step(state,{'target':(x,y)})
                    self.assertGreaterEqual(sum(c['weight']>0 for c in state['contacts']),2)


class WinterTrophyTests(unittest.IsolatedAsyncioTestCase):
    async def test_royal_stone_only_drops_for_full_hard_boss_win(self):
        with tempfile.TemporaryDirectory() as directory:
            db=WinterDB(Path(directory)/'winter.sqlite3')
            await db.connect()
            try:
                db.connection.execute('CREATE TABLE winter_wallet(actor INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
                with patch.object(Database,'_raid_finish_locked'):
                    for hard,training,won in ((False,False,True),(True,True,True),(True,False,False)):
                        db._raid_finish_locked({'token':'previous'},dict(
                            won=won,winter=dict(actor=10,boss=True,hard=hard,practice=training,kind='boss')))
                        self.assertEqual(db.load_wallet(10)['royal_stones'],0)
                    result=dict(won=True,winter=dict(actor=10,boss=True,hard=True,practice=False,kind='hard_boss'))
                    db._raid_finish_locked({'token':'hard'},result)
                value=db.load_wallet(10)
                self.assertEqual((value['stones'],value['royal_stones'],value['last']['royal_stones']),(1,1,1))
                change_shop(value,'buy','crown')
                self.assertEqual((value['stones'],value['royal_stones']),(1,0))
            finally:
                await db.close()


if __name__=='__main__':unittest.main()
