"""Reversible weekly pressure on player settlements, independent of guard pets."""
from hashlib import sha256
import json
import secrets

WEEK = 7 * 86400
NOTICE = 24 * 3600


def connect(db):
    db.connection.execute('''CREATE TABLE IF NOT EXISTS city_invasions(
        town TEXT PRIMARY KEY, next_check INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'quiet',
        deadline INTEGER NOT NULL DEFAULT 0, battle TEXT, pressure INTEGER NOT NULL DEFAULT 0)''')
    if not any(row['name']=='loss_json' for row in db.connection.execute('PRAGMA table_info(city_invasions)')):
        db.connection.execute("ALTER TABLE city_invasions ADD COLUMN loss_json TEXT NOT NULL DEFAULT '{}'")


def difficulty(db,town):
    from arena_city_guilds import region_at,territory_size
    order='FEDCBAS'
    ranks=sorted(region_at(town['q'],town['r'])['ranks'],key=order.index)
    lands=territory_size(db,town['id'])
    rank=ranks[min(len(ranks)-1,(lands-1)//2)]
    return dict(rank=rank,territory=lands,monsters=min(3,1+(lands-1)//3+int(rank in 'AS')))


def suffer_losses(db,town,threat,now):
    from arena_kingdom_finance import balance
    row=town if 'data' in town else db._kingdom_row_locked(town['id'])
    data=row['data'];rank='FEDCBAS'.index(threat['rank'])
    severity=min(36,8+rank*3+(threat['territory']-1)*2)
    resources={key:value*severity//100 for key,value in data['resources'].items()}
    for key,value in resources.items():data['resources'][key]-=value
    francs=balance(db,row)*severity//100
    db.connection.execute('UPDATE kingdom_budgets SET balance=balance-? WHERE town=?',(francs,row['id']))
    morale=min(data['order'],5+rank+threat['territory'])
    data['order']-=morale
    loss=dict(resources=resources,francs=francs,order=morale)
    db._kingdom_log(row,f"Набег {threat['rank']}: потеряно {francs} ₣, припасы и {morale} порядка.",now)
    db._kingdom_save_locked(row)
    return loss


def _active_orders(db, town, start):
    return db.connection.execute('''SELECT COUNT(DISTINCT s.actor_id) FROM city_guild_passes p
        JOIN guild_runs r ON r.id=p.run JOIN guild_settlements s ON s.run_id=r.id
        WHERE p.city=? AND r.created>=? AND r.status='completed' AND json_extract(s.result_json,'$.won')=1''',
        (town,start)).fetchone()[0]


def state(db, town, now):
    ident=town['id']
    existing=db.connection.execute('SELECT * FROM city_invasions WHERE town=?',(ident,)).fetchone()
    threat=difficulty(db,town)
    if not existing:
        # Spread first checks out, delay rollout for old and new settlements alike.
        delay=WEEK+int.from_bytes(sha256(ident.encode()).digest()[:2],'big')%86400
        db.connection.execute('INSERT INTO city_invasions(town,next_check) VALUES(?,?)',(ident,now+delay))
        return dict(state='quiet',next_check=now+delay,deadline=0,battle=None,pressure=0,**threat,loss={})
    row=dict(existing)
    loss=json.loads(row.pop('loss_json') or '{}')
    if row['state']=='warning' and now>=row['deadline']:
        loss=suffer_losses(db,town,threat,now)
        db.connection.execute("UPDATE city_invasions SET state='occupied',loss_json=? WHERE town=?",(json.dumps(loss),ident))
        row['state']='occupied'
    if row['state']=='quiet' and now>=row['next_check']:
        due=row['next_check']+((now-row['next_check'])//WEEK)*WEEK
        defenders=_active_orders(db,ident,due-WEEK)
        from arena_city_guilds import region_at
        area=region_at(town['q'],town['r'])
        risk=max(12,min(90,(75 if area['id']=='caldera' else 62 if area['id']=='crypt' else 48)
                        +2*(threat['territory']-1)-9*defenders))
        roll=int.from_bytes(sha256(f'{ident}:{due}'.encode()).digest()[:4],'big')%100
        value='occupied' if now>=due+NOTICE else 'warning'
        row.update(state=value if roll<risk else 'quiet',next_check=due+WEEK,
                   deadline=due+NOTICE if roll<risk else 0,pressure=risk)
        loss=suffer_losses(db,town,threat,now) if row['state']=='occupied' else {}
        db.connection.execute('UPDATE city_invasions SET state=?,next_check=?,deadline=?,pressure=?,loss_json=? WHERE town=?',
                              (row['state'],row['next_check'],row['deadline'],risk,json.dumps(loss),ident))
    return dict(row,**threat,loss=loss)


def _templates(info, size=1):
    from arena_guild_rules import CONTRACTS, mob_templates
    rank=info['rank'];contract=CONTRACTS[rank.lower()+'_hunt']
    template=[]
    for i in range(info['monsters']):
        mob=mob_templates(contract,dict(kind='boss'),size)[0]
        stats=mob['definition']['stats'];growth=info['territory']-1
        stats['max_hp']=round(stats['max_hp']*(1+growth*.07)*(1 if i==0 else .60))
        for key in ('physical_attack','magic_attack'):
            stats[key]=round(stats[key]*(1+growth*.04)*(1 if i==0 else .85))
        if i==0:mob['definition']['name']+=' · вожак набега'
        template.append(mob)
    return template


def wave(info):
    return [dict(name=t['definition']['name'],id=t['guild_monster']) for t in _templates(info)]


def defend(db, town, actor, now, *, party=None):
    from arena_encounters import create_encounter, set_intents
    from arena_guild_rules import art
    from arena_raid import RAID_ROUND_SECONDS
    from arena_raid_engine import BOSS_SKILLS
    from arena_city_services import kit_for
    info=state(db,town,now)
    if info['state']=='quiet':raise ValueError('Городу сейчас никто не угрожает.')
    if info['battle']:raise ValueError('Бой за поселение уже идёт.')
    chat=town['chat'];users=list(dict.fromkeys(party or [actor]));members=[];sources=[]
    if actor not in users or len(users)>3:raise ValueError('Нужен отряд до трёх игроков.')
    for user in users:
        if db._arena_busy_locked(chat,user):raise ValueError('Один из защитников уже в другом бою.')
        db._arena_require_choice_locked(chat,user,True)
        sources.append(db._arena_source_locked(chat,user,user,False,True))
        members.append(dict(actor_id=user,fighter_id=user,personal=True,slave_owner=user))
    template=_templates(info,len(users))
    kit=kit_for(db,town['id'],info['deadline'])
    kit=kit['kind'] if kit and not kit['used'] else None
    for mob in template:
        stats=mob['definition']['stats']
        if kit=='traps':stats['speed']*=.85
        if kit=='wards':stats['magic_attack']*=.8
    classes,skills=db._fighter_catalog_locked()
    token=secrets.token_urlsafe(12)
    combat=create_encounter(members,sources,classes,skills,template,actor)
    combat.update(city_invasion=town['id'],unified_version=3,rp_mode=False,
                  qte_modes={str(user):db._qte_enabled_locked(user) for user in users})
    for enemy, definition in zip(combat['enemies'].values(),template):
        enemy.update(guild_monster=definition['guild_monster'],guild_sprite=art(definition['guild_monster']))
    for user in users:
        p=combat['players'][str(user)];p['character_slot']=db._character_active_locked(user)
        if kit=='barricades':
            f=p['fighter'];extra=max(1,round(f['stats']['max_hp']*.15));f['stats']['max_hp']+=extra;f['hp']+=extra
    if kit:db.connection.execute('UPDATE city_defense_kits SET used=1 WHERE town=?',(town['id'],))
    from arena_unified_queue import initialize
    set_intents(combat,skills)
    initialize(combat,{**BOSS_SKILLS,**skills})
    db.connection.execute('''INSERT INTO arena_raids(token,chat_id,creator_id,status,round,data_json,created_at,deadline,boss_id,silent,encounter_json)
        VALUES(?,?,?,'active',1,?,?,?,'encounter',1,?)''',
        (token,chat,actor,json.dumps(combat,ensure_ascii=False),now,now+RAID_ROUND_SECONDS,
         json.dumps(dict(city_invasion=True,roster=[dict(id=t['guild_monster'],name=t['definition']['name']) for t in template]),ensure_ascii=False)))
    for user in users:db.connection.execute('INSERT INTO arena_raid_players VALUES(?,?,?,1,?)',(token,user,user,user))
    db.connection.execute('UPDATE city_invasions SET battle=? WHERE town=?',(token,town['id']))
    return token


def finish(db, raid, battle):
    from arena_kingdom import kingdom_now
    ident=battle['city_invasion']
    now=kingdom_now()
    state(db,db._kingdom_row_locked(ident),now)
    if battle['won']:
        from arena_city_services import feast
        feast(db,ident,now)
        db.connection.execute("UPDATE city_invasions SET battle=NULL,state='quiet',deadline=0,loss_json='{}',next_check=? WHERE town=? AND battle=?",
                              (now+WEEK,ident,raid['token']))
        battle['result']='Поселение свободно. Гильдия снова работает.'
    else:
        db.connection.execute('UPDATE city_invasions SET battle=NULL WHERE town=? AND battle=?',(ident,raid['token']))
        battle['result']='Захватчики остались. Другие игроки могут продолжить защиту.'
    battle['rewards']={}
