"""Mandarin invasion combat rules shared by live arena and preview."""
from copy import deepcopy
import math

from arena_engine import Skill, effect


BOSS = 'Ублюдок ебаный'
PHASES = ('Злая цедра', 'Голая мякоть', 'Последняя долька')
QUOTES = ('Кто, блядь, заказал чистку?', 'А под шапкой была ещё одна шапка, сука!',
          'Всё, пиздец. Теперь я без кожуры и без тормозов.')
MOVES = {
    'roll': ('Куда, блядь, покатился?', 15, 3.90, 'physical', 2, 3.5),
    'juice': ('Щас в глаз брызнет', 16, 3.50, 'magic', 3, 3.5),
    'hat': ('Хули вы тут все встали?', 17, 3.05, 'physical', 2, 3.1),
    'final': ('Всё, пиздец, я почистился', 21, 4.30, 'magic', 2, 3.75),
    'dash': ('Укатился по делам', 8, 2.25, 'physical', 2, 2.6),
    'seeds': ('Косточки без предупреждения*', 11, 3.55, 'physical', 3, 3.75),
    'rot': ('Срок годности вчера', 9, 3.10, 'magic', 2, 3.2),
    'puddle': ('Лужа. Сюрприз.', 8, 2.25, 'magic', 1, 0),
}
HUNT_UNITS = ('dash','seeds','rot','puddle')
# New skill IDs keep previously issued defense proofs and the boss retinue
# on their original choreography, even when a fight survives a deployment.
MOVES.update({f'hunt_{key}': MOVES[key] for key in HUNT_UNITS})
# Versioned patterns avoid changing a QTE already issued on the old rules.
REVISED_RHYTHMS = {
    'roll': (3,3.8), 'hat': (3,3.65), 'final': (3,3.7),
    'hunt_dash': (3,3.85), 'hunt_puddle': (4,4.0),
}
MOVES.update({key+'_v2': (*MOVES[key][:4],*rhythm) for key,rhythm in REVISED_RHYTHMS.items()})
MOBS = {
    'dash': ('Шальной мандарин', 'Мелкий нарушитель', 42, 18, 11),
    'seeds': ('Мандарин с косточками', 'Цитрусовый артиллерист', 64, 17, 14),
    'rot': ('Подгнивший мандарин', 'Сомнительная свежесть', 49, 14, 13),
}
GEAR = {
    'mittens': ('Варежки без пальцев', 'Руки', 34, 'Первый точный блок за бой: +10 энергии.'),
    'pom': ('Шапка с помпоном возмездия', 'Голова', 38, 'Первое чистое уклонение: следующий навык до 1,25 времени стоит на 6 энергии меньше.'),
    'lights': ('Гирлянда на честном слове', 'Талисман', 42, 'Один раз за бой: если каст стоил от 22 энергии и оставил не больше 20, верни 12 энергии на следующем действии.'),
}
SALADS = {'olivier': ('Оливье вчерашнее', 8, 65, 0), 'herring': ('Селёдка под бронёй', 17, 175, 3)}
COSMETICS = {
    'trail': ('Мандариновый след', 19), 'cap': ('Шапка на спрайт', 17),
    'frame': ('Иней на рамке', 21),
    'crown': ('Корона из второй шапки', 0), 'crate': ('Ящик с табличкой «Руки прочь»', 0),
}
TROPHY_PRICES = {'crate': 'stones', 'crown': 'royal_stones'}

SKILLS = {
    'winter_'+key: Skill('winter_'+key, vals[0], 'universal', 1, vals[3], vals[1],
                        87 if key not in ('final','hat') else 92, 0, 0,
                        cast_base=vals[2], description={
                            'seeds': '* Предупреждение всё-таки есть.',
                            'final': 'Дольки вылетают по касательной; за ними идёт волна с прорехой.',
                        }.get(key,'Удар мандаринового нашествия.'))
    for key, vals in MOVES.items()
}
SKILLS['winter_crack'] = Skill('winter_crack','Хлопушка','universal',1,'magic',25,100,23,1,
                               cast_base=2.95,description='Тяжёлый выстрел праздничной хлопушкой.')
SKILLS['winter_tap'] = Skill('winter_tap','Укол шпажкой','universal',1,'physical',11,100,6,0,
                             cast_base=1.54,description='Короткая атака, чтобы успеть в окно.')
SKILLS['winter_fizz'] = Skill('winter_fizz','Шампанское без градусов','universal',1,None,0,100,0,2,
                              (effect('winter_fizz','resource',26,target='self'),),cast_base=2.05,
                              description='Восстанавливает 26 энергии.')
SKILLS['winter_aid'] = Skill('winter_aid','Перевязаться мишурой','universal',1,None,0,100,19,3,
                             (effect('winter_aid','heal_pct',.24,target='self'),),cast_base=2.45,
                             description='Восстанавливает 24% максимального HP.')
LOADOUT = ['winter_tap','winter_crack','winter_fizz','winter_aid']
HARD_WAVES = (('dash','seeds'), ('seeds','rot'), ('seeds','dash'))
HARD_BUILDS = {
    'warrior': ('warrior_knight', ('steel_charge','armor_split','warrior_execute','arch_warrior_knight'),
                dict(max_hp=330,physical_attack=54,magic_attack=27,physical_defense=36,magic_defense=29,speed=24,evasion=16)),
    'mage': ('mage_archmage', ('mana_shot','mana_blob','mana_focus','arch_mage_archmage'),
             dict(max_hp=255,physical_attack=23,magic_attack=56,physical_defense=23,magic_defense=34,speed=20,evasion=15)),
}


def equip_demo_build(fighter, skills):
    arch, loadout, stats = HARD_BUILDS[fighter['class_id']]
    fighter['stats'].update(stats)
    fighter.update(level=20, hp=stats['max_hp'], archclass_id=arch, archclass_stage=20,
                   loadout=[key for key in loadout if key in skills])


def peel():
    return dict(id='winter_peel',kind='incoming_damage_multiplier',value=.58,
                duration=999,name='Злая цедра',description='Прямой урон снижен на 42%.')


def move_key(kind, hunt=False, revised=False):
    key='hunt_'+kind if hunt and kind in HUNT_UNITS else kind
    return key+'_v2' if revised and key in REVISED_RHYTHMS else key


def enemy(base, key, uid, party=False, hard=False, *, hunt=False, revised=False):
    boss = key == 'boss'
    name, role, hp, speed, power = (BOSS, PHASES[0], 265, 16, 24) if boss else MOBS[key]
    hp = round(hp * (1.63 if boss and party else 1.28 if party else 1))
    fighter = deepcopy(base)
    fighter.update(winter_unit=key, winter_role=role, name=name, hp=hp, resource=100,
                   mob_id='custom', enemy_id=uid, controller_id=0, is_boss=False, rp_sandbox=True,
                   effects=[], passive_details=[], loadout=['winter_'+move_key(i,hunt,revised) for i in
                       (('roll','juice','hat','final') if boss else (key,))],
                   cooldowns={}, mechanics={}, used_skills=[], own_turns=0, npc_tier=0)
    fighter['stats'] = {**base['stats'], 'max_hp':hp, 'resource_max':100, 'speed':speed,
                        'physical_attack':power, 'magic_attack':power,
                        'physical_defense':14 if boss else 4, 'magic_defense':12 if boss else 3, 'evasion':0}
    if hard:
        hp = 1020 if boss else {'dash':112,'seeds':124,'rot':109}[key]
        fighter.update(level=25 if boss else 22, hp=hp, is_boss=boss, winter_hard=True)
        fighter['stats'].update(max_hp=hp, speed=22 if boss else 21,
            physical_attack=55 if boss else 33, magic_attack=57 if boss else 34,
            physical_defense=31 if boss else 16, magic_defense=33 if boss else 17)
    if boss:
        fighter['effects'].append(peel())
        fighter.update(winter_phase=1,winter_phase_at=0)
    return fighter


def update_retinue(data):
    if not data['winter'].get('hard'):
        return
    units=data['enemies']
    boss=units['e1']
    count=sum(units[key]['hp']>0 for key in ('e2','e3'))
    boss['effects']=[e for e in boss['effects'] if e['id']!='winter_retinue']
    if count and boss['hp']>0:
        reduction=18*count
        boss['effects'].append(dict(id='winter_retinue',kind='incoming_damage_multiplier',value=1-reduction/100,
            duration=999,name='Мандариновая свита',stacks=count,
            description=f'Живых приспешников: {count} / 2. Они снижают прямой урон по боссу на {reduction}%.'))


def summon_pair(data, phase):
    from arena_raid_engine import log_event
    from arena_unified_queue import clock
    units=data['enemies']
    for key,kind in zip(('e2','e3'),HARD_WAVES[phase-1]):
        units[key]=enemy(units[key],kind,key,party=True,hard=True)
    q=clock(data)
    q['pending']=[event for event in q['pending'] if event['actor'] not in ('e2','e3')]
    update_retinue(data)
    log_event(data,'e1','e1','Мандарин призвал двух приспешников. Свита прикрывает босса.',winter_event='summon_pair')


def intents(data):
    from arena_raid_engine import alive_players
    players = list(alive_players(data))
    if not players:
        return
    choices = {}
    for key, unit in data['enemies'].items():
        if unit['hp'] <= 0:
            continue
        kind, turn = unit['winter_unit'], unit['own_turns']
        phase = unit.get('winter_phase',1)
        if kind == 'boss':
            sequence = (('roll','juice','hat'),('hat','juice','roll'),('final','hat','juice'))[phase-1]
            kind = sequence[(turn-unit['winter_phase_at']) % len(sequence)]
        area = kind in ('juice','final','rot','puddle') or kind=='seeds' and data['winter']['boss']
        shift = {'e2':1,'e3':2}.get(key,0) if unit.get('winter_hard') else 0
        target = players[(turn+(kind=='hat')+shift) % len(players)]
        if kind == 'puddle':
            target = unit.get('winter_puddle_target',target)
        move = move_key(kind,data['winter'].get('hunt_patterns',False),data['winter'].get('patterns_v2',False))
        text = MOVES[move][0]+(' · по всему отряду' if area and len(players)>1 else '')
        choices[key] = dict(kind='attack',skill='winter_'+move,targets=players if area else [target],text=text,area=area)
    data['enemy_intents'] = choices
    data['intent'] = dict(kind='encounter',targets=[],text=' · '.join(i['text'] for i in choices.values()))


def advance_phase(data,skills):
    from arena_raid_engine import log_event
    from arena_unified_queue import clock
    units = data['enemies']
    boss = next((f for f in units.values() if f['winter_unit']=='boss'), None)
    if boss is None:
        return
    phase, hp = boss['winter_phase'], boss['stats']['max_hp']
    if boss['hp']<=0:
        return
    next_phase=max(phase,3 if boss['hp']<=round(hp*.30) else 2 if boss['hp']<=round(hp*.66) else 1)
    if next_phase==phase:
        return
    key = boss['enemy_id']
    index=next_phase-1
    boss.update(winter_phase=next_phase,winter_phase_at=boss['own_turns'],winter_role=PHASES[index])
    hard=data['winter'].get('hard')
    boss['stats']['speed'] = ((22,27,33) if hard else (16,22,27))[index]
    boss['effects'] = [e for e in boss['effects'] if not e['id'].startswith(('winter_peel','winter_open'))]
    data['phase'] = next_phase
    data['dialogue'] = dict(speaker=BOSS,text=QUOTES[index],persistent=True,id='winter-phase-'+str(next_phase))
    q = clock(data)
    q['pending'] = [e for e in q['pending'] if e['actor']!=key]
    if hard:
        summon_pair(data,next_phase)
    for other in units.values():
        if other.get('winter_unit') not in ('boss','puddle') and other['hp']<=0 and phase==1:
            # A new independent artillery source arrives in phase two.
            if other.get('winter_reserve'):
                other['hp'] = other['stats']['max_hp']
    intents(data)
    log_event(data,key,key,'Фаза '+str(next_phase)+' · '+PHASES[index]+'. '+QUOTES[index],winter_event='phase')


def guard_perks(data,released,guards):
    from arena_raid_engine import alive_players, log_event
    for key,p in alive_players(data).items():
        f=p['fighter']; perks=f.setdefault('winter_perks',{})
        mode=f.get('defense_mode','dodge')
        for r in released:
            source=r['source']
            guard=guards.get(key,{}).get(source,{})
            proof=guard.get('pattern_dodge',{})
            if 'contacts' not in proof or proof.get('aborted'):
                continue
            contacts=proof['contacts']
            perfect=any(c.get('outcome')=='perfect' for c in contacts)
            clean=not any(c.get('weight',0)>0 for c in contacts)
            if mode=='block':
                clean=perfect
            if mode=='block' and perfect and 'mittens' in perks and not perks['mittens']:
                perks['mittens']=True; gain=restore(f,10)
                log_event(data,key,key,f'Варежки без пальцев: точный блок · +{gain} энергии.')
            if mode=='dodge' and clean and 'pom' in perks and not perks['pom']:
                perks['pom']='ready'
                log_event(data,key,key,'Шапка с помпоном: следующий быстрый каст дешевле на 6.')
            if clean and r['fighter'].get('winter_unit')=='boss' and data.get('phase',1)==1:
                boss=data['enemies'][source]
                if boss['hp']<=0 or any(e['id']=='winter_open' for e in boss['effects']):
                    continue
                boss['effects']=[e for e in boss['effects'] if e['id']!='winter_peel']
                boss['effects'].append(dict(id='winter_open',kind='damage_taken_pct',value=.18,duration=1,
                                           name='Содранная цедра',description='До следующего действия босса входящий урон +18%.'))
                log_event(data,key,source,'Цедра треснула: окно до следующего действия босса.',winter_event='opening')


def restore(f,amount):
    gain=max(0,min(amount,f['stats']['resource_max']-f['resource']))
    f['resource']+=gain
    return gain


def pattern(kind, i, x, y, angle):
    """Shared vocabulary: walls, aimed fans, curved shots and orbit launches."""
    out=[]; sign=1 if i%2==0 else -1
    side=32 if sign>0 else 688
    center=max(78,min(242,y))
    orange='#ffa54e'; pale='#ffe4a3'; mint='#a4d899'
    def add(shape, delay, life, weight, color=orange):
        out.append((dict(shape,weight=weight,color=color,
                         tier='heavy' if weight>=.5 else 'normal' if weight>=.25 else 'minor'), delay, life))
    def shot(bx,by,a,v,r,delay=0,life=2,weight=.18,motif='winter_seed',color=pale,**extra):
        add(dict(type='bullet',x=bx,y=by,vx=math.cos(a)*v,vy=math.sin(a)*v,r=r,motif=motif,**extra),
            delay,life,weight,color)
    def fan(bx,by,tx,ty,n,gap,v,delay=0,motif='winter_seed',weight=.17,color=pale):
        aim=math.atan2(ty-by,tx-bx)
        for j in range(n):
            shot(bx,by,aim+(j-(n-1)/2)*gap,v,7,delay,2.15,weight,motif,color)
    def disc(cx,cy,r,delay,life,weight,color=orange):
        add(dict(type='circle',x=cx,y=cy,r=r,motif='winter_pulp'),delay,life,weight,color)
    def growing_disc(cx,cy,r,delay,life,weight,color,group):
        add(dict(type='circle',x=cx,y=cy,r=9,growTo=r,growSpeed=(r-9)/.54,
                 motif='winter_drip',damageGroup=group),delay,life,weight,color)
    def aimed(bx,by,tx,ty,v,r,delay,life,weight,motif,color,**extra):
        shot(bx,by,math.atan2(ty-by,tx-bx),v,r,delay,life,weight,motif,color,**extra)
    if kind in ('roll','dash'):
        a=0 if sign>0 else math.pi
        shot(side,center,a,380 if kind=='roll' else 300,19 if kind=='roll' else 12,
             0,1.88,.54 if kind=='roll' else .31,'winter_fruit',orange)
        if kind=='roll':
            shot(720-side,center,a+math.pi,305,17,1.24,2.19,.49,'winter_fruit',orange,turn=sign*(-1 if i%2 else 1)*.57)
            fan(720-side,center,360,320-center,3,.30,285,1.12)
    elif kind=='juice':
        fan(side,center,x,y,9,.145,390,0,'winter_juice',.24,orange)
        fan(720-side,320-center,x,y,6,.19,326,.60)
    elif kind=='hat':
        aim=math.atan2(y-(48 if sign>0 else 272),x-side)
        shot(side,48 if sign>0 else 272,aim,330,18,0,2.54,.58,'winter_hat','#ff7271',waveA=31*sign,waveF=4.2)
        disc(max(52,min(668,x+sign*45)),center,53,.72,.32,.30)
    elif kind=='final':
        gap_angle=angle+.35
        radial=math.tau/8
        for j in range(8):
            a=gap_angle+(j+.5)*radial
            leave=.66+j*.095
            shot(360+math.cos(a)*85,160+math.sin(a)*85,a,0,11,0,leave,.22,'winter_slice',orange,
                 orbit=True,cx=360,cy=160,orbitAngle=a,orbitSpeed=1.58*sign,orbitRadius=85,spiral=0)
            b=a+1.58*sign*leave
            shot(360+math.cos(b)*85,160+math.sin(b)*85,b+sign*math.pi/2,375,12,
                 leave,1.96,.32,'winter_slice',orange)
        add(dict(type='ring',x=360,y=160,r=19,speed=240,gap=gap_angle,gapWidth=1.48,thickness=12),
            1.22,1.26,.66,orange)
    elif kind=='seeds':
        fan(side,320-center,x,y,6,.23,308)
    elif kind=='rot':
        disc(max(60,min(660,x+sign*40)),center,51,0,.65,.35,mint)
        fan(side,center,x,320-y,3,.21,225,.23,'winter_juice',.13,mint)
    elif kind=='puddle':
        disc(360,160,68,0,2.95,.43,mint)
    elif kind=='hunt_dash':
        a=0 if sign>0 else math.pi
        offset=48 if center<160 else -48
        shot(side,center,a,430,15,0,1.88,.35,'winter_fruit',orange)
        shot(720-side,center+offset,a+math.pi,390,13,.56,1.94,.28,'winter_fruit',orange,turn=sign*.21)
        for j in range(4):
            shot(side,center+offset*(j-1.5)*.52,a+sign*(j-1.5)*.095,365,6,.24+j*.045,1.85,.13)
    elif kind=='hunt_seeds':
        fan(side,320-center,x,y,9,.13,410,0)
        fan(720-side,center,x,y,5,.19,365,.60,weight=.14)
    elif kind=='hunt_rot':
        disc(max(60,min(660,x+sign*35)),center,51,0,.61,.32,mint)
        fan(side,center,x,320-y,5,.18,340,.19,'winter_juice',.13,mint)
        fan(720-side,320-center,x,y,4,.22,355,.66,'winter_juice',.13,mint)
    elif kind=='hunt_puddle':
        disc(360,160,68,0,2.95,.43,mint)
        # The gap points toward the player when the puddle appears. Aim
        # changes between hazards, but never while this wave is flying.
        gap=math.atan2(y-160,x-360)
        for j in range(6):
            a=gap+(j+1)*math.tau/7
            shot(360+math.cos(a)*55,160+math.sin(a)*55,a,345,7,.36,1.32,.16,'winter_juice',mint)
    elif kind=='hunt_dash_v2':
        gap=(2+i*2)%5
        for j in range(5):
            if j==gap:
                continue
            bx=side if j%2==0 else 720-side
            a=0 if bx<360 else math.pi
            shot(bx,24+68*j,a,550-17*j,17,(j%3)*.10,1.37,.30,'winter_fruit',orange)
            shot(bx,24+68*j,a+sign*(j-2)*.065,480,7,.24+j*.075,1.28,.14)
        for j,bx in enumerate((154,564)):
            by=12 if (i+j)%2==0 else 308
            aimed(bx,by,bx+sign*(76-152*j),320-by,490,12,.49+j*.17,.87,.23,'winter_fruit',orange)
    elif kind=='hunt_puddle_v2':
        for j in range(6):
            cx=43+125*j+sign*(17 if j%2==0 else -13)
            cy=(40,158,280)[(j+2*i)%3]
            growing_disc(cx,cy,70,.06+(j%3)*.18,1.20,.22,mint,'drizzle:'+str(j%2))
        growing_disc(max(18,min(702,x)),max(18,min(302,y)),76,.22,1.26,.37,mint,'drip_aim')
        growing_disc(360+sign*135,160,61,.64,1.02,.18,mint,'drizzle:0')
    elif kind=='roll_v2':
        gap=(i*2+1)%5
        for j in range(5):
            if j==gap:
                continue
            lane=28+j*66
            for n,bx in enumerate((side,720-side)):
                a=0 if bx<360 else math.pi
                shot(bx,lane,a,525-22*n,15 if n else 20,(j%2)*.105+n*.32,1.45,.27,
                     'winter_fruit',orange,damageGroup='rush:'+str(j))
        for j,bx in enumerate((107,275,445,613)):
            by=12 if (i+j)%2==0 else 308
            aimed(bx,by,bx+sign*(126 if j%2==0 else -126),320-by,505,13,.18+j*.09,1,.20,'winter_fruit',orange)
    elif kind=='hat_v2':
        wiggle=48*math.sin(angle)
        for j,(bx,by) in enumerate(((side,46),(720-side,274))):
            twist=sign*(1-2*j)
            aimed(bx,by,max(18,min(702,x+wiggle*twist)),max(18,min(302,y+twist*35)),
                  512-29*j,16,j*.24,1.53,.39,'winter_hat','#ff7271',turn=.37*twist,waveA=19*twist,waveF=5.1)
        by=12 if sign>0 else 308
        fan(360+wiggle*2,by,x,y,5,.16,430,.32,'winter_juice',.14,'#ffb194')
        growing_disc(max(20,min(700,x-wiggle*.5)),max(18,min(302,y)),67,.61,1.03,.28,'#ff7271','hat_landing')
    elif kind=='final_v2':
        gap=angle+.35+i*.67
        for j in range(10):
            a=gap+(j+.5)*math.tau/10
            leave=.43+j*.052
            shot(360+math.cos(a)*86,160+math.sin(a)*86,a,0,9,0,leave,.18,'winter_slice',orange,
                 orbit=True,cx=360,cy=160,orbitAngle=a,orbitSpeed=1.81*sign,orbitRadius=86,spiral=0)
            b=a+1.81*sign*leave
            shot(360+math.cos(b)*86,160+math.sin(b)*86,b+sign*math.pi/2,438,11,
                 leave,1.45,.25,'winter_slice',orange)
        add(dict(type='ring',x=360,y=160,r=23,speed=265,gap=gap,gapWidth=1.58,thickness=12),.86,1.43,.56,orange)
        for j,(cx,cy) in enumerate(((32,27),(688,27),(688,293),(32,293))):
            growing_disc(cx,cy,91,.31+((j+i)%3)*.15,1.16,.33,'#ff8b67','edge')
    return out


def block_pattern(kind):
    kind=kind.removeprefix('hunt_').removesuffix('_v2')
    if kind=='puddle':
        return [(2.25,0,'wave',.43)]
    n = {'roll':8,'juice':13,'hat':9,'final':16,'dash':7,'seeds':10,'rot':8}[kind]
    result=[]
    for i in range(n):
        at = 1.74+i*(6.87/(n-1))+(i%3)*.065
        direction = (i*(3 if kind in ('hat','final') else 1)+ (i//3)*2)%8*math.pi/4
        wave = kind in ('rot','final','roll') and (i%4==2 or i==n-1)
        feint = kind in ('hat','final') and i%5==3
        form = 'wave' if wave else 'feint' if feint else 'bolt' if kind in ('juice','seeds') else 'slash'
        result.append((at,direction,form,.57 if wave else .32 if i%3==0 else .16))
    return result


ENEMY_SKILLS = {key: SKILLS[key] for key in ('winter_'+move for move in MOVES)}
RHYTHM = {'winter_'+key: (values[4],values[5]) for key,values in MOVES.items()}


def after_enemy_actions(data,released,guards,skills):
    import arena_unified_queue as queue
    from arena_raid_engine import log_event, alive_players
    guard_perks(data,released,guards)
    for f in data['enemies'].values():
        if f['winter_unit']=='boss' and f.get('winter_phase')==1 and not any(e['id'] in ('winter_open','winter_peel') for e in f['effects']):
            f['effects'].append(peel())
        if f['winter_unit']=='puddle' and any(r['source']==f['enemy_id'] for r in released):
            f['hp']=0
    advance_phase(data,skills)
    update_retinue(data)
    if not alive_players(data):
        return
    living=[f for f in data['enemies'].values() if f['hp']>0 and f['winter_unit']!='puddle']
    for key, f in data['enemies'].items():
        if living and f['winter_unit']=='rot' and f['hp']<=0 and not data['winter'].get('hard'):
            skill='winter_'+move_key('puddle',data['winter'].get('hunt_patterns',False),data['winter'].get('patterns_v2',False))
            f.update(winter_unit='puddle',winter_role='Осталась после гибели',name='Подгнившая лужа',
                     hp=1,loadout=[skill],effects=[],cooldowns={},winter_puddle_target=str(data['winter']['actor']))
            f['stats']['max_hp']=1
            q=queue.clock(data)
            q['pending']=[e for e in q['pending'] if e['actor']!=key]
            previous=dict(data['enemy_intents'])
            intents(data)
            for other in q['pending']:
                if other['actor'] in previous:
                    data['enemy_intents'][other['actor']]=previous[other['actor']]
            cast=next(iter(sorted((e for e in q['pending'] if e['actor'] in {u['enemy_id'] for u in living}),key=lambda e:e['end'])),None)
            if cast:
                # A one-shot environmental hazard joins the next existing enemy release.
                target=data['enemy_intents'][key]['targets'][0]
                if target not in alive_players(data):
                    target=next(iter(alive_players(data)),None)
                if target is None:
                    continue
                data['enemy_intents'][key]['targets']=[target]
                event=queue.schedule(q,key,skill,target,cast['end']-q['time'])
                event['intent']=deepcopy(data['enemy_intents'][key])
            log_event(data,key,key,'Подгнил окончательно: лужа войдёт в следующую защиту.')


def prepare(s,e,add,ident):
    key=(ident or '').removeprefix('winter_')
    if key not in MOVES or not ident.startswith('winter_'):
        return False
    for shape,delay,life in pattern(key,e['index'],s['player']['x'],s['player']['y'],e['angle']):
        add(shape,delay,life)
    return True


def block(p,seed,params):
    ident=p['skill'].get('base_id','')
    key=ident.removeprefix('winter_')
    if not ident.startswith('winter_') or key not in MOVES:
        return None
    return [dict(id=f'block:{i}',at=at,angle=angle+(seed%8)*math.pi/4,kind=kind,
                 weight=w,warning=max(.49,params['warning'])+(.10 if kind=='wave' else 0),
                 tier='heavy' if w>=.5 else 'normal' if w>=.25 else 'minor',strike=0,resolved=False)
            for i,(at,angle,kind,w) in enumerate(block_pattern(key))]


def after_submit(data,key,fighter,skill,event):
    from arena_unified_queue import duration
    from arena_raid_engine import log_event
    perks=fighter.get('winter_perks',{})
    if perks.get('pom')=='ready' and skill.cost>0 and duration(fighter,skill)<=1.25:
        perks['pom']=True
        fighter['winter_discount']=skill.skill_id
        log_event(data,key,key,'Шапка с помпоном возмездия: −6 к стоимости каста.')
    if perks.get('lights') is False and event['reserved']>=22 and fighter['resource']<=20:
        perks['lights']='ready'


def begin(data,key,fighter):
    fighter.pop('winter_discount',None)
    if fighter.get('winter_perks',{}).get('lights')=='ready':
        from arena_raid_engine import log_event
        fighter['winter_perks']['lights']=True
        log_event(data,key,key,'Гирлянда на честном слове: +'+str(restore(fighter,12))+' энергии.')


def hooks(stack):
    """Only the preview has a scripted ally and test-only player skills."""
    from unittest.mock import patch
    import arena_raid_engine as raid
    import arena_unified_queue as queue
    native_advance=queue.advance

    def advance(data, skills, rng=None):
        result=native_advance(data,skills,rng)
        if not data.get('winter'):
            return result
        actor, ally = str(data['winter']['actor']),str(data['winter']['ally'])
        for _ in range(40):
            ready = queue.ready(data)
            if data['finished'] or data.get('_queue_wait') or actor in ready or ally not in ready:
                return data
            targets=[k for k,f in data['enemies'].items() if f['hp']>0]
            if not targets:
                return data
            hard=data['winter'].get('hard')
            target=next((k for k in targets if hard and k!='e1'),targets[0]) if hard else next((k for k in targets if data['enemies'][k]['winter_unit']=='boss'),targets[0])
            fighter=data['players'][ally]['fighter']
            # The helper's choices are real queue actions; a human can still
            # intercept attacks until committing their own choice.
            preferred='winter_aid' if fighter['hp']<fighter['stats']['max_hp']*.42 else 'winter_tap'
            choices=(('mana_focus',) if fighter['resource']<20 else ('arch_mage_archmage','mana_blob','mana_shot'))+('defend',) if hard else (preferred,'winter_tap','defend')
            for choice in choices:
                try:
                    queue.submit(data,ally,choice,target,skills,ident=queue.choice(data,ally))
                    break
                except ValueError:
                    continue
            result=native_advance(data,skills,rng)
        return result

    stack.enter_context(patch.object(queue,'advance',advance))
    stack.enter_context(patch.dict(raid.BOSS_SKILLS,SKILLS))
