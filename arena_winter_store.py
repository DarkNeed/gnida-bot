"""Persistent season wallet and native raid adapter for the Mandarin Invasion."""

from datetime import date, datetime, timedelta, timezone
import json
import os
import secrets
import time

import arena_winter_combat as winter

MSK = timezone(timedelta(hours=3))
RAID_ID = 'winter_mandarin'
HUNT_PACKS = (('dash','seeds'),('rot','dash'),('seeds','rot','dash'),('seeds','rot'))
ITEMS = {**winter.GEAR, **winter.SALADS, **winter.COSMETICS}
WARDROBE = {'cap':'winter_cap','crown':'winter_crown','frame':'winter_frost','crate':'winter_crate'}
START_OPS = {'hunt','boss','hard_boss','wasteland','open','continue'}


def season(day: date | None = None):
    day = day or datetime.now(MSK).date()
    override = os.environ.get('ARENA_WINTER_EVENT')
    if override == '0' or (override != '1' and not (day.month == 12 or day.month == 1 and day.day <= 14)):
        return None
    return day.year - int(day.month == 1)


def connect(db):
    db.connection.executescript("""
        CREATE TABLE IF NOT EXISTS arena_winter_wallets (
            season INTEGER NOT NULL, actor INTEGER NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(season, actor)
        );
        CREATE TABLE IF NOT EXISTS arena_winter_claims (
            token TEXT NOT NULL, actor INTEGER NOT NULL,
            PRIMARY KEY(token, actor)
        );
        CREATE TABLE IF NOT EXISTS arena_winter_migrations (name TEXT PRIMARY KEY);
    """)
    with db.connection:
        if db.connection.execute("INSERT OR IGNORE INTO arena_winter_migrations VALUES('crate_wardrobe_v1')").rowcount:
            db.connection.execute("""
                INSERT OR IGNORE INTO arena_cosmetic_unlocks
                SELECT DISTINCT actor,'winter_crate' FROM arena_winter_wallets
                WHERE json_extract(payload,'$.pack.crate')>0
            """)
            db.connection.execute("""
                INSERT OR IGNORE INTO arena_prop_equipped
                SELECT w.actor,'winter_crate' FROM arena_winter_wallets w
                WHERE json_extract(w.payload,'$.cosmetic')='crate'
                AND json_extract(w.payload,'$.pack.crate')>0
                AND w.season=(SELECT max(season) FROM arena_winter_wallets WHERE actor=w.actor)
            """)


def wallet(db, year, actor):
    record = db.connection.execute(
        'SELECT payload FROM arena_winter_wallets WHERE season=? AND actor=?', (year, actor),
    ).fetchone()
    today = datetime.now(MSK).date().isoformat()
    value = json.loads(record['payload']) if record else dict(
        slices=0,stones=0,royal_stones=0,xp=0,wins=0,boss_wins=0,hard_wins=0,
        today=0,day=today,hunts=0,pack={},bought={},equipped={},cosmetic='',last={},crate=False,trail=0,
    )
    if value['day'] != today:
        value.update(day=today,today=0)
    return value


def save(db, year, actor, value):
    db.connection.execute("""INSERT INTO arena_winter_wallets VALUES(?,?,?)
        ON CONFLICT(season,actor) DO UPDATE SET payload=excluded.payload""",
        (year,actor,json.dumps(value,ensure_ascii=False)))


def require_open():
    current = season()
    if current is None:
        raise ValueError('Мандариновое нашествие сейчас закрыто.')
    return current


def wardrobe(db, actor):
    return {item['id']:item for item in db._arena_cosmetics_locked(actor)}


def active_token(db, actor):
    row = db.connection.execute("""SELECT r.token FROM arena_raid_players p
        JOIN arena_raids r ON r.token=p.token
        WHERE p.actor_id=? AND r.boss_id=? AND r.status IN ('lobby','active')
        AND (r.status='lobby' AND r.deadline>? OR r.status='active'
            AND NOT json_extract(r.data_json,'$.players."' || p.actor_id || '".withdrawn'))
        ORDER BY r.created_at DESC LIMIT 1""", (actor,RAID_ID,int(time.time()))).fetchone()
    return row['token'] if row else ''


async def state(db, chat, actor):
    async with db._lock:
        db._require_feature_locked(chat,'arena')
        year = require_open()
        value = wallet(db,year,actor)
        value['active'] = active_token(db,actor)
        looks = wardrobe(db,actor)
        for key,cosmetic in WARDROBE.items():
            if looks[cosmetic]['owned']:
                value['pack'][key]=1
        return dict(wallet=value,gear=winter.GEAR,salads=winter.SALADS,cosmetics=winter.COSMETICS,
                    trophy_prices=winter.TROPHY_PRICES,wardrobe=list(looks.values()))


def change_shop(value, op, key):
    if key not in ITEMS:
        raise ValueError('Этого товара нет в лавке.')
    owned=value['pack'].get(key,0)
    if op=='buy':
        coin='slices'
        if key in winter.SALADS:
            _,cost,_,limit=winter.SALADS[key]
            if limit and value['bought'].get(key,0)>=limit:
                raise ValueError('Лимит порций на сезон исчерпан.')
        elif key in winter.GEAR:
            _,_,cost,_=winter.GEAR[key]
            if owned: raise ValueError('Предмет уже в коллекции.')
        else:
            _,cost=winter.COSMETICS[key]
            if owned: raise ValueError('Предмет уже в коллекции.')
            if key in winter.TROPHY_PRICES:coin,cost=winter.TROPHY_PRICES[key],1
        if value[coin]<cost:
            raise ValueError({'slices':'Не хватает долек.','stones':'Нужна косточка за победу над обычным боссом.',
                              'royal_stones':'Нужна королевская косточка за победу над усиленным боссом.'}[coin])
        value[coin]-=cost; value['pack'][key]=owned+1
        value['bought'][key]=value['bought'].get(key,0)+1
        return 'Покупка в сумке.',0
    if op=='eat' and owned and key in winter.SALADS:
        xp=winter.SALADS[key][2]
        value['pack'][key]-=1;value['xp']+=xp
        return f'+{xp} боевого опыта.',xp
    if op=='equip' and owned and key in winter.GEAR:
        slot=winter.GEAR[key][1]
        if value['equipped'].get(slot)==key:
            value['equipped'].pop(slot)
            return 'Снаряжение снято.',0
        value['equipped'][slot]=key
        return 'Снаряжение надето. Эффект действует со следующего боя.',0
    if op=='equip' and owned and key in winter.COSMETICS:
        value['cosmetic']='' if value['cosmetic']==key else key
        return 'Облик обновлён.',0
    raise ValueError('Действие недоступно.')


def validate_entry(db, actor, info):
    year = require_open()
    if year != info['season']:
        raise ValueError('Этот праздничный отряд уже не в текущем сезоне.')
    if info['kind'] == 'hard_boss' and not wallet(db,year,actor)['boss_wins']:
        raise ValueError('Каждому участнику нужно победить обычного босса.')


def start_combat(db, row, members, sources, classes, skills, info):
    from arena_encounters import create_encounter
    from arena_unified_queue import initialize
    from arena_unified_store import catalog, drive
    hard = info['kind'] == 'hard_boss'
    boss = info['kind'] in {'boss','hard_boss'}
    for member in members:
        validate_entry(db,member['actor_id'],info)
    variants = info['pack']
    data = create_encounter(members,sources,classes,skills,['goblin']*len(variants),row['creator_id'])
    slots = len(members)
    data.update(rp_mode=False, unified_version=3, phase=1, winter=dict(
        season=info['season'], actor=row['creator_id'], kind=info['kind'], boss=boss,
        hard=hard, foes=len(variants), hunt_patterns=not boss, patterns_v2=True,
    ))
    sample = data['enemies']['e1']
    data['enemies'] = {
        f'e{i}':winter.enemy(sample,key,f'e{i}',slots>1,hard=hard,hunt=not boss,revised=True) for i,key in enumerate(variants,1)
    }
    data['boss'] = data['enemies']['e1']
    data['qte_modes'] = {}
    for p in data['players'].values():
        actor = p['actor_id']
        value = wallet(db,info['season'],actor)
        p['fighter']['winter_perks'] = dict.fromkeys(value['equipped'].values(),False)
        p['fighter']['winter_cosmetic'] = value['cosmetic']
        p['character_slot'] = db._character_active_locked(actor)
        data['qte_modes'][str(actor)] = True
    if boss:
        data['dialogue'] = dict(speaker=winter.BOSS,text=winter.QUOTES[0],persistent=True,id='winter-phase-1')
        if hard:
            winter.summon_pair(data,1)
        else:
            reserve = data['enemies']['e3']
            reserve.update(hp=0,winter_reserve=True)
            data['enemies']['e2']['stats']['max_hp'] = data['enemies']['e2']['hp'] = 46 if slots>1 else 36
            for side in (data['enemies']['e2'],reserve):
                side['stats']['speed'] = 21
    else:
        speed = {}
        for key,unit in data['enemies'].items():
            speed[key] = unit['stats']['speed']
            skill = winter.SKILLS[unit['loadout'][0]]
            unit['stats']['speed'] = (skill.cast_base/1.95-1)/.035
    winter.intents(data)
    initialize(data,catalog(db))
    if not boss:
        for key,unit in data['enemies'].items():
            unit['stats']['speed'] = speed[key]
    db._raid_save_locked(row,data,'active')
    active = db._raid_row_locked(row['token'])
    drive(db,'raid',active,data)


def create(db, chat, actor, year, kind, value, party):
    from arena_raid import RAID_LOBBY_SECONDS
    hard = kind == 'hard_boss'
    pack = (('boss', *winter.HARD_WAVES[0]) if hard else
            ('boss','dash','seeds') if kind == 'boss' else
            ('dash','rot','seeds') if kind == 'crate' else HUNT_PACKS[value['hunts']%len(HUNT_PACKS)])
    info = dict(season=year,kind=kind,pack=pack)
    validate_entry(db,actor,info)
    db._raid_validate_fighter_locked(chat,actor,actor,True,'')
    db._arena_require_choice_locked(chat,actor,True)
    token,now = secrets.token_urlsafe(12),int(time.time())
    db.connection.execute("""INSERT INTO arena_raids
        (token,chat_id,creator_id,created_at,deadline,boss_id,silent,encounter_json)
        VALUES(?,?,?,?,?,?,1,?)""",
        (token,chat,actor,now,now+RAID_LOBBY_SECONDS,RAID_ID,json.dumps({'winter':info})))
    db.connection.execute('INSERT INTO arena_raid_players VALUES(?,?,?,?,?)',(token,actor,actor,1,actor))
    if not hard and not party:
        row = db._raid_row_locked(token)
        classes,skills = db._fighter_catalog_locked()
        source = db._arena_source_locked(chat,actor,actor,False,True)
        start_combat(db,row,row['participants'],[source],classes,skills,info)
    return token


async def action(db, chat, actor, body):
    if not isinstance(body,dict):
        raise ValueError('Некорректное действие.')
    op,key = body.get('op'),body.get('key','')
    if not isinstance(op,str) or not isinstance(key,str):
        raise ValueError('Некорректное действие.')
    async with db._lock:
        with db.connection:
            db._require_feature_locked(chat,'arena')
            year = require_open()
            value = wallet(db,year,actor)
            if op in START_OPS:
                if body.get('phase',0) != 0:
                    raise ValueError('В сезонном бою нельзя пропускать фазы.')
                if (token := active_token(db,actor)):
                    return dict(token=token)
                if op == 'continue':
                    last = value['last']
                    if not last.get('won') or not last.get('slices') or last.get('boss') or last.get('token') != body.get('previous'):
                        raise ValueError('Продолжить можно после последней победы на охоте.')
                    op = 'hunt'
                elif op == 'hunt' and not value['crate'] and value['hunts']%5==2:
                    value['crate'] = True
                    save(db,year,actor,value)
                    return dict(notice='В снегу шевелится ящик. Можно открыть его или пройти мимо.')
                if op == 'wasteland':
                    if value['trail']<2 and secrets.randbelow(3)==0:
                        value['trail']+=1
                        save(db,year,actor,value)
                        return dict(notice='На тракте пусто. Под снегом только косточки и ветка.')
                    value['trail']=0
                if op == 'open':
                    if not value['crate']:
                        raise ValueError('Ящика пока нет.')
                    value['crate']=False
                    value['hunts']+=1
                    if secrets.randbelow(2)==0:
                        value['slices']+=12
                        save(db,year,actor,value)
                        return dict(notice='В ящике 12 долек и накладная на тебя.')
                    op='crate'
                token=create(db,chat,actor,year,op,value,op=='boss' and body.get('party') is True)
                if op in {'hunt','wasteland'}:
                    value['hunts']+=1
                value['crate']=False
                save(db,year,actor,value)
                return dict(token=token)
            if key in WARDROBE and op in {'buy','equip'}:
                cosmetic = WARDROBE[key]
                item = wardrobe(db,actor)[cosmetic]
                if item['owned']:
                    if op == 'buy':
                        raise ValueError('Предмет уже в коллекции.')
                    return dict(notice=db._arena_cosmetic_equip_locked(actor,item['slot'],'' if item['equipped'] else cosmetic))
            notice,xp = change_shop(value,op,key)
            if op=='buy' and key in WARDROBE:
                db._grant_arena_cosmetic_locked(actor,WARDROBE[key])
            if xp:
                from arena_engine import fighter_xp_limit
                before=db._arena_profile_locked(chat,actor,True)['xp']
                granted=max(0,min(xp,fighter_xp_limit()-before))
                if not granted:
                    raise ValueError('У активного персонажа уже максимум опыта. Салат остался в сумке.')
                db._grant_profile_xp_locked('personal_profiles',chat,actor,granted)
                value['xp']-=xp-granted
                notice=f'+{granted} боевого опыта.'
            save(db,year,actor,value)
            return dict(notice=notice)


def finish(db, row, data):
    info = data['winter']
    hard,boss,year = info['hard'],info['boss'],info['season']
    payout = 64 if hard else 32 if boss else 15 if info['kind']=='crate' else 6+info['foes']*2
    data['result'] = ('Усиленный мандарин повержен!' if hard else 'Мандарин повержен!' if boss else 'Мандарины собраны!') if data['won'] else 'Урожай победил. Дольки и покупки сохранены.'
    for key,p in data['players'].items():
        if p['withdrawn']:
            continue
        actor = p['actor_id']
        if not db.connection.execute('INSERT OR IGNORE INTO arena_winter_claims VALUES(?,?)',(row['token'],actor)).rowcount:
            continue
        value = wallet(db,year,actor)
        reward = dict(won=data['won'],slices=0,stones=0,royal_stones=0,bonus=0,boss=boss,hard=hard,
                      token=row['token'],kind=info['kind'])
        if data['won'] and p['manual_turns']>=1 and not p['reward_blocked']:
            reward.update(slices=payout,stones=int(boss and not hard),royal_stones=int(hard))
            if hard:
                value['hard_wins']+=1
            elif boss:
                value['boss_wins']+=1
                db._grant_arena_cosmetic_locked(actor,'winter_cleaned')
            else:
                value['wins']+=1
                value['today']+=1
                if value['today']<=3:
                    reward['slices']+=4
                    reward['bonus']=4
            for field in ('slices','stones','royal_stones'):
                value[field]+=reward[field]
            data['rewards'][key]=reward
        value['last']=reward
        save(db,year,actor,value)
