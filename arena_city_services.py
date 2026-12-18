"""Interactive city inn and smithy. Called under the same DB lock as arena and land actions."""
import json
import time

import arena_city_guilds as cities
import arena_city_invasions as invasions
import arena_kingdom_finance as finance
from arena_equipment import AFFIXES, CATALOG, STATS, public_item
from arena_guild_rules import MONSTERS, SKILLS

MEALS = {
    'reserve': ('Похлёбка следопыта','Запас энергии на этот поход +15%.', 120),
    'ward': ('Хлеб с горькими травами','Защита от первого вражеского ослабления в походе.', 140),
    'restore': ('Рагу у очага','После первой победы +20% от максимума HP и энергии, без воскрешения.', 160),
}
DEFENSE = {
    'barricades': ('Укрепления','Защитники получают +15% максимального HP на первый бой.', 1200),
    'traps': ('Капканы','Противники в первом бою теряют 15% скорости.', 1050),
    'wards': ('Обереги','Магическая атака захватчиков в первом бою снижается на 20%.', 1150),
}
TEMPER = {'mines':'Жильный флюс','forest':'Смола Чёрного леса','crypt':'Прах рун','caldera':'Пепельная соль'}


def connect(db):
    db.connection.executescript('''
        CREATE TABLE IF NOT EXISTS city_meals(chat INTEGER,actor INTEGER,meal TEXT,expires INTEGER,
            free_day TEXT NOT NULL DEFAULT '',feast_until INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat,actor));
        CREATE TABLE IF NOT EXISTS city_feasts(town TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS city_scouts(town TEXT,actor INTEGER,day TEXT, PRIMARY KEY(town,actor));
        CREATE TABLE IF NOT EXISTS city_defense_kits(town TEXT PRIMARY KEY, deadline INTEGER, kind TEXT, used INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS city_defense_help(town TEXT,deadline INTEGER,actor INTEGER,PRIMARY KEY(town,deadline,actor));
        CREATE TABLE IF NOT EXISTS city_defense_parties(town TEXT PRIMARY KEY, leader INTEGER, deadline INTEGER, expires INTEGER, members TEXT);
        CREATE TABLE IF NOT EXISTS city_temper(actor INTEGER, region TEXT, quantity INTEGER NOT NULL,
            PRIMARY KEY(actor,region));
        CREATE TABLE IF NOT EXISTS city_service_requests(chat INTEGER,actor INTEGER,nonce TEXT,created INTEGER,result TEXT,
            PRIMARY KEY(chat,actor,nonce));
        CREATE INDEX IF NOT EXISTS city_service_requests_expiry ON city_service_requests(created);
    ''')


def _has(db, town, building):
    return bool(db.connection.execute('SELECT 1 FROM city_public_buildings WHERE town=? AND kind=?',(town,building)).fetchone())


def grant_temper(db,chat,city,actor,biome):
    """Regional bonus on full successful contracts issued by that region's city."""
    row=db.connection.execute('SELECT q,r FROM kingdom_towns WHERE id=? AND chat=?',(city,chat)).fetchone()
    if not row or biome not in TEMPER or cities.region_at(row['q'],row['r'])['id']!=biome:return None
    db.connection.execute('''INSERT INTO city_temper VALUES(?,?,1)
        ON CONFLICT(actor,region) DO UPDATE SET quantity=MIN(99,quantity+1)''',(actor,biome))
    return TEMPER[biome]


def _meal(db,chat,actor):
    return db.connection.execute('SELECT * FROM city_meals WHERE chat=? AND actor=?',(chat,actor)).fetchone()


def consume_meal(db,chat,actor,now,f):
    row=_meal(db,chat,actor)
    if not row or not row['meal'] or row['expires']<=now:return None
    meal=row['meal']
    db.connection.execute("UPDATE city_meals SET meal='' WHERE chat=? AND actor=?",(chat,actor))
    if meal=='reserve':
        extra=max(1,round(f['stats']['resource_max']*.15))
        f['stats']['resource_max']+=extra;f['resource']+=extra
    elif meal=='ward':f['city_meal_ward']=True
    elif meal=='restore':f['city_meal_restore']=True
    return MEALS[meal][0]


def after_guild_win(players):
    for p in players.values():
        f=p['fighter']
        if f.pop('city_meal_restore',False) and f['hp']>0 and not p.get('withdrawn'):
            for key,maximum in (('hp','max_hp'),('resource','resource_max')):
                cap=f['stats'][maximum];f[key]=min(cap,f[key]+round(cap*.2))


def allow_effect(actor,recipient,effect):
    if recipient is not actor and recipient.get('city_meal_ward'):
        from arena_fingers import negative_effect
        if negative_effect(effect):
            recipient.pop('city_meal_ward');return False
    return True


def feast(db,town,now):
    if _has(db,town,'inn'):
        db.connection.execute('INSERT OR REPLACE INTO city_feasts VALUES(?,?)',(town,now+86400))


def kit_for(db,town,deadline):
    return db.connection.execute('SELECT * FROM city_defense_kits WHERE town=? AND deadline=?',(town,deadline)).fetchone()


def _party(db,town,info,now):
    row=db.connection.execute('SELECT * FROM city_defense_parties WHERE town=? AND deadline=? AND expires>?',
                              (town,info['deadline'],now)).fetchone()
    return {**dict(row),'members':json.loads(row['members'])} if row else None


def _discount(n,resident):return n*3//4 if resident else n


def _fees(db,town,actor,price):
    if price:
        db._forge_spend_francs_locked(town['chat'],actor,price)
        finance.credit(db,town,price//4)
        db._kingdom_save_locked(town)


def _forge_items(db,actor):
    used={r[0] for r in db.connection.execute('SELECT item FROM gear_loadouts WHERE actor=?',(actor,))}
    return [dict(public_item(item), equipped=item['id'] in used) for row in db.connection.execute(
        'SELECT data FROM gear_items WHERE actor=? ORDER BY rowid DESC',(actor,)) if (item:=json.loads(row[0]))]


def _reforge_choices(item):
    return [k for k in AFFIXES if k!=CATALOG[item['key']]['main'] and k not in item['affixes']]


def _gear_price(item,resident):
    return _discount(180+60*'FEDCBAS'.index(item['rank']),resident)


def _help(db,town,deadline):
    return {r[0] for r in db.connection.execute('SELECT actor FROM city_defense_help WHERE town=? AND deadline=?',(town,deadline))}


def _scout_info(db,town,info):
    region=cities.region_at(town['q'],town['r'])
    mobs=[dict(name=m['name'],rank=m['rank'],role=m['role'],skills=[SKILLS[k].name for k in m['skills']])
          for m in MONSTERS.values() if m['rank'] in region['ranks']]
    return dict(region=region['name'],mobs=mobs,wave=invasions.wave(info) if info['state']!='quiet' else [])


def _view(db,town,actor,kind,now,day,resident,info,result):
    conn=db.connection;ident=town['id'];chat=town['chat']
    flow=conn.execute('SELECT balance FROM franc_balances WHERE chat_id=? AND user_id=?',(chat,actor)).fetchone()
    p=_party(db,ident,info,now)
    members={r['user_id']:r['display_name'] for r in conn.execute('SELECT user_id,display_name FROM users WHERE chat_id=? AND user_id IN (?,?,?)',
                 (chat,*((p['members']+[0,0,0])[:3] if p else [0,0,0])))}
    base=dict(kind=kind, name=town['name'], balance=flow[0] if flow else 0, resident=resident, owner=actor==town['owner'],
              invasion={k:info[k] for k in ('state','deadline','rank','battle')}, result=result)
    if kind=='forge':
        kit=kit_for(db,ident,info['deadline']);area=cities.region_at(town['q'],town['r'])['id']
        items=_forge_items(db,actor)
        for i in items:
            i.update(choices=_reforge_choices(i),price=_gear_price(i,resident),
                     return_material=i['salvage']+int(i['biome']==area and i['rarity'] in ('rare','epic','legendary')))
        donors=_help(db,ident,info['deadline']);discount=min(300,100*len(donors))
        temper=conn.execute('SELECT quantity FROM city_temper WHERE actor=? AND region=?',(actor,area)).fetchone()
        return dict(base, items=items,stat_names=STATS,revision=db._gear_revision_locked(actor),
                    temper=TEMPER[area],temper_count=temper[0] if temper else 0,
                    kits={k:[n,desc,price-discount] for k,(n,desc,price) in DEFENSE.items()},
                    donors=len(donors),contributed=actor in donors,
                    active_kit=dict(kit) if kit else None,materials=dict(conn.execute('SELECT rank,quantity FROM gear_materials WHERE actor=?',(actor,))))
    meal=_meal(db,chat,actor)
    celebration=conn.execute('SELECT expires FROM city_feasts WHERE town=? AND expires>?',(ident,now)).fetchone()
    feast_until=celebration[0] if celebration else 0
    daily=resident and (not meal or meal['free_day']!=day)
    extra=resident and feast_until>0 and (not meal or meal['feast_until']!=feast_until)
    known=conn.execute('SELECT 1 FROM city_scouts WHERE town=? AND actor=? AND day=?',(ident,actor,day)).fetchone()
    lobbies=conn.execute('''SELECT r.id,r.leader,r.data_json,COUNT(m.actor_id) AS members FROM city_guild_passes p
         JOIN guild_runs r ON r.id=p.run JOIN guild_members m ON m.run_id=r.id
         WHERE p.chat=? AND p.city=? AND r.status='lobby' AND r.expires>? GROUP BY r.id ORDER BY r.created DESC LIMIT 25''',(chat,ident,now))
    board=conn.execute('SELECT 1 FROM city_guilds WHERE town=?',(ident,)).fetchone()
    return dict(base,meal=meal['meal'] if meal and meal['expires']>now else '',
                meals={k:[n,d,0 if daily or extra else _discount(c,resident)] for k,(n,d,c) in MEALS.items()},
                feast=bool(feast_until),scout=_scout_info(db,town,info) if known else None,scout_price=_discount(80,resident),
                board=bool(board and info['state']!='occupied'),
                lobbies=[dict(id=r['id'],name=json.loads(r['data_json'])['contract']['name'],members=r['members']) for r in lobbies],
                party=dict(mine=p['leader']==actor,joined=actor in p['members'],names=[members.get(a,'Игрок') for a in p['members']]) if p else None)


def _perform(db,town,actor,kind,body,now,day,resident,info):
    conn=db.connection;ident=town['id'];chat=town['chat'];action=body.get('action');choice=body.get('choice')
    if kind=='inn' and action=='meal':
        if not isinstance(choice,str) or choice not in MEALS:raise ValueError('Выбери ужин.')
        old=_meal(db,chat,actor)
        if old and old['meal'] and old['expires']>now:raise ValueError('У тебя уже есть ужин на следующий поход.')
        celebration=conn.execute('SELECT expires FROM city_feasts WHERE town=? AND expires>?',(ident,now)).fetchone()
        free=old['free_day'] if old else '';used=old['feast_until'] if old else 0
        if resident and free!=day:free=day
        elif resident and celebration and used!=celebration[0]:used=celebration[0]
        else:_fees(db,town,actor,_discount(MEALS[choice][2],resident))
        conn.execute('INSERT OR REPLACE INTO city_meals VALUES(?,?,?,?,?,?)',(chat,actor,choice,now+86400,free,used))
        return dict(notice='Ужин сохранён для следующего похода гильдии.')
    if kind=='inn' and action=='scout':
        previous=conn.execute('SELECT 1 FROM city_scouts WHERE town=? AND actor=? AND day=?',(ident,actor,day)).fetchone()
        if not previous:
            _fees(db,town,actor,_discount(80,resident))
            conn.execute('INSERT OR REPLACE INTO city_scouts VALUES(?,?,?)',(ident,actor,day))
        return dict(notice='Разведчик поделился сведениями.')
    if kind=='inn' and action in ('gather','join','leave','defend'):
        if info['state']=='quiet' or info['battle']:raise ValueError('Сейчас нельзя собрать отряд на защиту.')
        p=_party(db,ident,info,now)
        if action=='gather' and not p:
            conn.execute('INSERT OR REPLACE INTO city_defense_parties VALUES(?,?,?,?,?)',
                         (ident,actor,info['deadline'],now+600,json.dumps([actor])))
        elif action=='join' and p and actor not in p['members'] and len(p['members'])<3:
            conn.execute('UPDATE city_defense_parties SET members=? WHERE town=?',(json.dumps(p['members']+[actor]),ident))
        elif action=='leave' and p and actor in p['members']:
            if p['leader']==actor:conn.execute('DELETE FROM city_defense_parties WHERE town=?',(ident,))
            else:conn.execute('UPDATE city_defense_parties SET members=? WHERE town=?',(json.dumps([u for u in p['members'] if u!=actor]),ident))
        elif action=='defend' and p and p['leader']==actor:
            if body.get('verified_members')!=p['members']:raise ValueError('Состав отряда изменился. Обнови сбор.')
            token=invasions.defend(db,town,actor,now,party=p['members'])
            conn.execute('DELETE FROM city_defense_parties WHERE town=?',(ident,))
            return dict(battle=token)
        else:raise ValueError('Сбор изменился или в нём нет свободных мест.')
        return dict(notice='Сбор обновлён.')
    if kind=='forge' and action=='kit':
        if town['owner']!=actor or info['state']!='warning' or info['battle'] or kit_for(db,ident,info['deadline']):
            raise ValueError('Один заказ на набег: оформить его может правитель до начала боя.')
        if not isinstance(choice,str) or choice not in DEFENSE:raise ValueError('Выбери оборонный комплект.')
        finance.spend(db,town,DEFENSE[choice][2]-min(300,100*len(_help(db,ident,info['deadline']))))
        conn.execute('INSERT OR REPLACE INTO city_defense_kits(town,deadline,kind,used) VALUES(?,?,?,0)',(ident,info['deadline'],choice))
        return dict(notice='Заказ принят. Комплект сработает в первом бою за город.')
    if kind=='forge' and action=='contribute':
        donors=_help(db,ident,info['deadline'])
        if not resident or info['state']!='warning' or info['battle'] or kit_for(db,ident,info['deadline']) or actor in donors or len(donors)>=3:
            raise ValueError('Вклад сейчас недоступен.')
        db._gear_material_locked(actor,info['rank'],-1);db._gear_touch_locked(actor)
        conn.execute('INSERT INTO city_defense_help VALUES(?,?,?)',(ident,info['deadline'],actor))
        return dict(notice='Вклад принят. Цена оборонного комплекта снижена на 100 ₣.')
    if kind=='forge' and action in ('salvage','reforge'):
        if db._arena_busy_locked(chat,actor):raise ValueError('Заверши бой или поход перед работой со снаряжением.')
        if type(body.get('revision')) is not int or body['revision']!=db._gear_revision_locked(actor):raise ValueError('Инвентарь изменился. Обнови витрину.')
        item=db._gear_item_locked(actor,body.get('item'));i=public_item(item)
        if action=='salvage':
            if item['favorite'] or conn.execute('SELECT 1 FROM gear_loadouts WHERE actor=? AND item=?',(actor,item['id'])).fetchone():
                raise ValueError('Сними снаряжение и убери его из избранного перед разбором.')
            if body.get('confirm') is not True:raise ValueError('Подтверди разбор снаряжения.')
            area=cities.region_at(town['q'],town['r'])['id']
            gain=i['salvage']+int(i['biome']==area and i['rarity'] in ('rare','epic','legendary'))
            db._gear_material_locked(actor,item['rank'],gain)
            conn.execute('DELETE FROM gear_items WHERE id=? AND actor=?',(item['id'],actor))
            message=f'Получено материалов {item["rank"]}: {gain}.'
        else:
            index=body.get('index')
            if item['rerolled'] or type(index) is not int or not 0<=index<len(item['affixes']) or choice not in _reforge_choices(item):
                raise ValueError('Недоступная замена свойства.')
            _fees(db,town,actor,_gear_price(item,resident))
            regional=body.get('temper') is True
            if regional:
                area=cities.region_at(town['q'],town['r'])['id']
                if not conn.execute('UPDATE city_temper SET quantity=quantity-1 WHERE actor=? AND region=? AND quantity>0',(actor,area)).rowcount:
                    raise ValueError('Не хватает местного реагента. Его дают за победы на местных заказах.')
            db._gear_material_locked(actor,item['rank'],-(2 if regional else 4))
            item['affixes'][index]=choice;item['rerolled']=True;db._gear_save_locked(actor,item)
            message='Свойство заменено. Основное свойство и уникальный эффект сохранены.'
        db._gear_touch_locked(actor);return dict(notice=message)
    raise ValueError('Неизвестная услуга.')


async def access(db,chat,actor,town_id,kind,body=None,*,clock=time.time):
    from arena_raid import raid_day
    async with db._lock:
        with db.connection:
            now=int(clock());day=raid_day(now)
            if kind not in ('inn','forge'):raise ValueError('Неизвестная постройка.')
            town=db._kingdom_row_locked(town_id)
            if town['chat']!=chat or not _has(db,town_id,kind):raise ValueError('В городе нет этой постройки.')
            info=invasions.state(db,town,now)
            resident=cities.resident_privileges(db,chat,actor,town_id,day)
            result={}
            if body is not None:
                nonce=body.get('nonce')
                if not isinstance(nonce,str) or not 8<=len(nonce)<=80:raise ValueError('Некорректный номер запроса.')
                previous=db.connection.execute('SELECT result FROM city_service_requests WHERE chat=? AND actor=? AND nonce=?',(chat,actor,nonce)).fetchone()
                if previous:result=json.loads(previous[0])
                else:
                    result=_perform(db,town,actor,kind,body,now,day,resident,info)
                    db.connection.execute('INSERT INTO city_service_requests VALUES(?,?,?,?,?)',(chat,actor,nonce,now,json.dumps(result)))
            return _view(db,town,actor,kind,now,day,resident,info,result)
