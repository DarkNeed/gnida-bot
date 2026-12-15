"""Reversible weekly pressure on player settlements, independent of guard pets."""
from hashlib import sha256
import json
import secrets
import time

WEEK = 7 * 86400
NOTICE = 24 * 3600


def connect(db):
    db.connection.execute('''CREATE TABLE IF NOT EXISTS city_invasions(
        town TEXT PRIMARY KEY, next_check INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'quiet',
        deadline INTEGER NOT NULL DEFAULT 0, battle TEXT, pressure INTEGER NOT NULL DEFAULT 0)''')


def _active_orders(db, town, start):
    return db.connection.execute('''SELECT COUNT(DISTINCT s.actor_id) FROM city_guild_passes p
        JOIN guild_runs r ON r.id=p.run JOIN guild_settlements s ON s.run_id=r.id
        WHERE p.city=? AND r.created>=? AND r.status='completed' AND json_extract(s.result_json,'$.won')=1''',
        (town,start)).fetchone()[0]


def state(db, town, now):
    ident=town['id']
    existing=db.connection.execute('SELECT * FROM city_invasions WHERE town=?',(ident,)).fetchone()
    if not existing:
        # Spread first checks out, delay rollout for old and new settlements alike.
        delay=WEEK+int.from_bytes(sha256(ident.encode()).digest()[:2],'big')%86400
        db.connection.execute('INSERT INTO city_invasions(town,next_check) VALUES(?,?)',(ident,now+delay))
        return dict(state='quiet',next_check=now+delay,deadline=0,battle=None,pressure=0)
    row=dict(existing)
    if row['state']=='warning' and now>=row['deadline']:
        db.connection.execute("UPDATE city_invasions SET state='occupied' WHERE town=?",(ident,))
        row['state']='occupied'
    if row['state']=='quiet' and now>=row['next_check']:
        due=row['next_check']+((now-row['next_check'])//WEEK)*WEEK
        defenders=_active_orders(db,ident,due-WEEK)
        from arena_city_guilds import region_at
        area=region_at(town['q'],town['r'])
        risk=max(12, (75 if area['id']=='caldera' else 62 if area['id']=='crypt' else 48)-9*defenders)
        roll=int.from_bytes(sha256(f'{ident}:{due}'.encode()).digest()[:4],'big')%100
        value='occupied' if now>=due+NOTICE else 'warning'
        row.update(state=value if roll<risk else 'quiet',next_check=due+WEEK,
                   deadline=due+NOTICE if roll<risk else 0,pressure=risk)
        db.connection.execute('UPDATE city_invasions SET state=?,next_check=?,deadline=?,pressure=? WHERE town=?',
                              (row['state'],row['next_check'],row['deadline'],risk,ident))
    return row


def defend(db, town, actor, now):
    from arena_city_guilds import region_at
    from arena_encounters import create_encounter, set_intents
    from arena_guild_rules import CONTRACTS, art, mob_templates
    from arena_raid import RAID_ROUND_SECONDS
    from arena_raid_engine import BOSS_SKILLS
    info=state(db,town,now)
    if info['state']=='quiet':raise ValueError('Городу сейчас никто не угрожает.')
    if info['battle']:raise ValueError('Бой за поселение уже идёт.')
    chat=town['chat']
    if db._arena_busy_locked(chat,actor):raise ValueError('Сначала завершите текущий бой.')
    db._arena_require_choice_locked(chat,actor,True)
    source=db._arena_source_locked(chat,actor,actor,False,True)
    area=region_at(town['q'],town['r'])
    rank=min(area['ranks'],key='FEDCBAS'.index)
    template=mob_templates(CONTRACTS[rank.lower()+'_hunt'],dict(kind='boss'),1)
    classes,skills=db._fighter_catalog_locked()
    token=secrets.token_urlsafe(12)
    combat=create_encounter([dict(actor_id=actor,fighter_id=actor,personal=True,slave_owner=actor)],
                             [source],classes,skills,template,actor)
    combat.update(city_invasion=town['id'],unified_version=3,rp_mode=False,
                  qte_modes={str(actor):db._qte_enabled_locked(actor)})
    for enemy, definition in zip(combat['enemies'].values(),template):
        enemy.update(guild_monster=definition['guild_monster'],guild_sprite=art(definition['guild_monster']))
    combat['players'][str(actor)]['character_slot']=db._character_active_locked(actor)
    from arena_unified_queue import initialize
    set_intents(combat,skills)
    initialize(combat,{**BOSS_SKILLS,**skills})
    db.connection.execute('''INSERT INTO arena_raids(token,chat_id,creator_id,status,round,data_json,created_at,deadline,boss_id,silent,encounter_json)
        VALUES(?,?,?,'active',1,?,?,?,'encounter',1,?)''',
        (token,chat,actor,json.dumps(combat,ensure_ascii=False),now,now+RAID_ROUND_SECONDS,
         json.dumps(dict(city_invasion=True,roster=[dict(id=t['guild_monster'],name=t['definition']['name']) for t in template]),ensure_ascii=False)))
    db.connection.execute('INSERT INTO arena_raid_players VALUES(?,?,?,1,?)',(token,actor,actor,actor))
    db.connection.execute('UPDATE city_invasions SET battle=? WHERE town=?',(token,town['id']))
    return token


def finish(db, raid, battle):
    ident=battle['city_invasion']
    if battle['won']:
        db.connection.execute("UPDATE city_invasions SET battle=NULL,state='quiet',deadline=0,next_check=? WHERE town=? AND battle=?",
                              (int(time.time())+WEEK,ident,raid['token']))
        battle['result']='Поселение свободно. Гильдия снова работает.'
    else:
        db.connection.execute('UPDATE city_invasions SET battle=NULL WHERE town=? AND battle=?',(ident,raid['token']))
        battle['result']='Захватчики остались. Другие игроки могут продолжить защиту.'
    battle['rewards']={}
