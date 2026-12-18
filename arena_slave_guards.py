"""Player-owned guards. No dependency on kingdoms, municipal barracks or guilds."""
import json
import secrets
import time

CONTRACT = 'guard_contract'
PRICE = 150
SLOTS = (3, 5, 7)
UPGRADES = (1200, 3000)
COOLDOWN = 24 * 3600
ESCAPE_STAT_FACTOR = .5


def connect(db):
    db.connection.executescript("""
        CREATE TABLE IF NOT EXISTS slave_guard_accounts(
            chat INTEGER NOT NULL, owner INTEGER NOT NULL, contracts INTEGER NOT NULL DEFAULT 0,
            stage INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat,owner));
        CREATE TABLE IF NOT EXISTS slave_guards(
            id TEXT PRIMARY KEY, chat INTEGER NOT NULL, owner INTEGER NOT NULL,
            source TEXT NOT NULL, name TEXT NOT NULL, worker INTEGER, acquired INTEGER,
            UNIQUE(chat,owner,worker));
        CREATE INDEX IF NOT EXISTS slave_guards_owner ON slave_guards(chat,owner);
        CREATE TABLE IF NOT EXISTS slave_guard_attempts(
            chat INTEGER NOT NULL, worker INTEGER NOT NULL, next INTEGER NOT NULL,
            losses INTEGER NOT NULL DEFAULT 0, attempted_at INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat,worker));
        CREATE TABLE IF NOT EXISTS slave_guard_requests(
            chat INTEGER NOT NULL, actor INTEGER NOT NULL, nonce TEXT NOT NULL, body TEXT NOT NULL,
            result TEXT NOT NULL, PRIMARY KEY(chat,actor,nonce));
        CREATE TABLE IF NOT EXISTS slave_guard_ransoms(
            chat INTEGER NOT NULL, worker INTEGER NOT NULL, owner INTEGER NOT NULL,
            acquired INTEGER NOT NULL, price INTEGER NOT NULL, PRIMARY KEY(chat,worker));
        CREATE TABLE IF NOT EXISTS slave_guard_grace(
            chat INTEGER NOT NULL, worker INTEGER NOT NULL, until INTEGER NOT NULL,
            PRIMARY KEY(chat,worker));
    """)
    # Migrate the former eight-hour cooldown exactly once, including attempts
    # already past the old deadline but less than one day old.
    if not any(row[1]=='attempted_at' for row in db.connection.execute('PRAGMA table_info(slave_guard_attempts)')):
        with db.connection:
            db.connection.execute('SAVEPOINT guard_cooldown_upgrade')
            db.connection.execute('ALTER TABLE slave_guard_attempts ADD COLUMN attempted_at INTEGER NOT NULL DEFAULT 0')
            db.connection.execute('UPDATE slave_guard_attempts SET attempted_at=MAX(0,next-?),next=next+? WHERE next>0',
                                  (8*3600,COOLDOWN-8*3600))
            db.connection.execute('RELEASE guard_cooldown_upgrade')


def scale_escape_fighter(fighter):
    """Apply to the new fight snapshot after gear; never to the saved profile."""
    stats=fighter['stats']
    fighter['stats']={key:round(value*ESCAPE_STAT_FACTOR,3) for key,value in stats.items()}
    for key in ('max_hp','resource_max','resource_regen'):
        fighter['stats'][key]=max(1 if key!='resource_regen' else 0,int(fighter['stats'][key]))
    fighter['hp']=min(fighter['stats']['max_hp'],max(int(fighter['hp']>0),int(fighter['hp']*ESCAPE_STAT_FACTOR)))
    fighter['resource']=min(fighter['stats']['resource_max'],int(fighter['resource']*ESCAPE_STAT_FACTOR))
    fighter['escape_stat_factor']=ESCAPE_STAT_FACTOR


def contract_chance(actor, enemy):
    hp, maximum = max(0, enemy['hp']), max(1, enemy['stats']['max_hp'])
    if not hp:
        return 0
    percent = 100 * hp / maximum
    if percent <= 10:
        return 100
    base = 70 if percent <= 20 else 40 if percent < 30 else 10 if percent < 50 else 2
    return max(1,min(90,base + 7*(actor['level']-enemy['level'])))


def profile(db, chat, user):
    account=db.connection.execute('SELECT contracts,stage FROM slave_guard_accounts WHERE chat=? AND owner=?',(chat,user)).fetchone()
    stage=account['stage'] if account else 0
    return (account['contracts'] if account else 0, stage, SLOTS[stage])


def employees(db, chat, actor):
    return db.connection.execute('SELECT * FROM slave_guards WHERE chat=? AND owner=? ORDER BY rowid',(chat,actor)).fetchall()


def personal_guard(chat, actor):
    import arena_aventurine as aven
    if actor != aven.OWNER_ID:
        return None
    return dict(id=f'personal-aventurine-{chat}', name=aven.NAME,
                source=json.dumps(dict(class_id='mage',level=aven.LEVEL,slave_id=0,owner_id=0,loadout=[],passive_details=[],boss='aventurine')),
                worker=None, acquired=None, owner=actor)


def occupied_slots(db, chat, actor):
    personal = personal_guard(chat, actor)
    return sum(not personal or guard['id'] != personal['id'] for guard in employees(db,chat,actor))


def ownership(db, chat, worker):
    return db.connection.execute('SELECT * FROM ownership WHERE chat_id=? AND slave_id=?',(chat,worker)).fetchone()


def protected(db, chat, worker):
    return bool(db.connection.execute('SELECT 1 FROM slave_guard_grace WHERE chat=? AND worker=? AND until>?',
                                      (chat,worker,int(time.time()))).fetchone())


def guard_for(db, row):
    return db.connection.execute('''SELECT * FROM slave_guards WHERE chat=? AND owner=? AND worker=? AND acquired=?''',
        (row['chat_id'],row['owner_id'],row['slave_id'],row['acquired_at'])).fetchone()


def escape_guard(db, row, attempt):
    assigned=guard_for(db,row)
    personal=personal_guard(row['chat_id'],row['owner_id'])
    if assigned:
        if personal and assigned['id']==personal['id']:
            return assigned
        # Two losses still ease ordinary guard battles, but not the personal boss.
        return assigned if not attempt or attempt['losses']<2 else None
    if personal:
        pinned=db.connection.execute('''SELECT 1 FROM slave_guards g JOIN ownership o
            ON o.chat_id=g.chat AND o.owner_id=g.owner AND o.slave_id=g.worker AND o.acquired_at=g.acquired
            WHERE g.id=? AND g.chat=? AND g.owner=?''',
            (personal['id'],row['chat_id'],row['owner_id'])).fetchone()
        if not pinned:
            return personal
    return None


def ransom_for(db, row):
    return db.connection.execute('SELECT price FROM slave_guard_ransoms WHERE chat=? AND worker=? AND owner=? AND acquired=?',
        (row['chat_id'],row['slave_id'],row['owner_id'],row['acquired_at'])).fetchone()


def ransom_range(db, row):
    from slave_finance import VALUES
    details=db.connection.execute('''SELECT report_json FROM slave_trader_reports
        WHERE chat_id=? AND owner_id=? AND worker_id=? AND acquired_at=?''',
        (row['chat_id'],row['owner_id'],row['slave_id'],row['acquired_at'])).fetchone()
    identity=(json.loads(details['report_json']).get('identity') or {}) if details else {}
    base=VALUES.get(identity.get('rarity'),100)
    return base//2,base*2


def guard_class_title(source, fallback='Страж', classes=None):
    from arena_engine import FIGHTER_CLASSES
    from arena_archclasses import class_title
    base=(FIGHTER_CLASSES if classes is None else classes).get(source['class_id'])
    return class_title(source,base.name if base else fallback)


def public(db, chat, actor):
    from arena_aventurine import CLASS, TITLE
    count, stage, capacity=profile(db,chat,actor)
    def card(r):
        source=json.loads(r['source']);worker=r['worker']
        own=ownership(db,chat,worker) if worker else None
        assigned=bool(own and own['owner_id']==r['owner'] and own['acquired_at']==r['acquired'])
        personal=source.get('boss')=='aventurine'
        title=TITLE if personal else guard_class_title(source,r['name'])
        return dict(id=r['id'],name=r['name'] if personal else title,level=source['level'],
            class_id=CLASS if personal else source['class_id'],class_name=title,worker=worker if assigned else None,personal=personal)
    owned=ownership(db,chat,actor)
    attempt=db.connection.execute('SELECT * FROM slave_guard_attempts WHERE chat=? AND worker=?',(chat,actor)).fetchone()
    escape=None
    if owned and not db._npc_reserved_locked(chat,actor):
        guard=escape_guard(db,owned,attempt)
        ransom=ransom_for(db,owned)
        escape=dict(guard=card(guard) if guard else dict(name='Дежурный',level=5),next=attempt['next'] if attempt else 0,
                    stat_factor=ESCAPE_STAT_FACTOR,cooldown_seconds=COOLDOWN,
                    ransom=ransom['price'] if ransom else None,owner=owned['owner_id'],acquired=owned['acquired_at'])
    guards=employees(db,chat,actor)
    personal=personal_guard(chat,actor)
    if personal and not any(g['id']==personal['id'] for g in guards):guards.append(personal)
    return dict(contracts=count, capacity=capacity, price=PRICE,
                upgrade=UPGRADES[stage] if stage<len(UPGRADES) else None,
                guards=[card(g) for g in guards],escape=escape)


def quote(db, chat, actor, data):
    if not data.get('guard_recruit') or data['finished'] or not db._feature_enabled_locked(chat,'slavery'):
        return None
    count, _, slots=profile(db,chat,actor)
    spent=bool(data.get('guard_contract_result'))
    return dict(quantity=count,chance=contract_chance(data['sides']['a'],data['sides']['b']),spent=spent,
                slots=slots,used=occupied_slots(db,chat,actor))


def validate(db, row, actor, key, data, target):
    if row['mode']!='wasteland' or key!='a' or row['a_owner']!=actor or target is not None:
        raise ValueError('Контракт доступен только в обычной Пустоши.')
    view=quote(db,row['chat_id'],actor,data)
    if not view or view['spent'] or not view['quantity'] or not view['chance']:
        raise ValueError('Нет применимого контракта или попытка уже потрачена.')
    if view['used']>=view['slots']:
        raise ValueError('Все слоты стражей заняты.')


def resolve(data, target, rng):
    chance=contract_chance(data['sides']['a'],target)
    won=chance==100 or rng.random()*100<chance
    data['guard_contract_result']='signed' if won else 'rejected'
    if won:
        data.update(finished=True,winner='a',finish_reason='guard_recruited')
    return 'Контракт стража принят.' if won else 'Враг отказался от контракта. Бой продолжается.'


def account_capture(db, row, state):
    if not state.get('guard_contract_result') or state.get('guard_contract_accounted'):
        return
    chat,user=row['chat_id'],row['a_owner']
    if not db.connection.execute('UPDATE slave_guard_accounts SET contracts=contracts-1 WHERE chat=? AND owner=? AND contracts>0',
                                 (chat,user)).rowcount:
        raise ValueError('Контракт уже потрачен.')
    if state['guard_contract_result']=='signed':
        source=state['guard_recruit']
        if occupied_slots(db,chat,user)>=profile(db,chat,user)[2]:raise ValueError('Все слоты стражей заняты.')
        title=guard_class_title(source,classes=db._fighter_catalog_locked()[0])
        db.connection.execute('INSERT INTO slave_guards(id,chat,owner,source,name) VALUES(?,?,?,?,?)',
            (row['token'],chat,user,json.dumps(source,ensure_ascii=False),title))
        state['guard_captured_name']=title
    state['guard_contract_accounted']=True


def _escape(db, chat, actor):
    from arena_engine import create_battle_state
    from arena_unified_queue import initialize
    from arena_wasteland import enemy_source
    db._require_feature_locked(chat,'arena')
    owned=ownership(db,chat,actor)
    if not owned or db._npc_reserved_locked(chat,actor):
        raise ValueError('Для этого владения бой за побег недоступен.')
    if db._arena_busy_locked(chat,actor):
        raise ValueError('Сначала завершите текущий бой.')
    now=int(time.time())
    attempt=db.connection.execute('SELECT * FROM slave_guard_attempts WHERE chat=? AND worker=?',(chat,actor)).fetchone()
    if attempt and attempt['next']>now:raise ValueError('Бой со стражем доступен один раз за 24 часа.')
    assigned=escape_guard(db,owned,attempt)
    enemy=json.loads(assigned['source']) if assigned else enemy_source(5,enabled_classes={'warrior'})
    db._arena_require_choice_locked(chat,actor,True)
    slot=db._character_active_locked(actor)
    source=db._arena_source_locked(chat,actor,actor,False,True)
    classes,skills=db._fighter_catalog_locked()
    state=create_battle_state(source,enemy,classes=classes,skills=skills,action_queue_version=True)
    scale_escape_fighter(state['sides']['a'])
    if enemy.get('boss')=='aventurine':
        from arena_aventurine import prepare, battle_catalog
        prepare(state['sides']['b'])
        skills=battle_catalog(skills,state)
    guard_name='Дежурный' if not assigned else (
        assigned['name'] if enemy.get('boss')=='aventurine' else guard_class_title(enemy,assigned['name'],classes))
    state.update(guard_escape=dict(owner=owned['owner_id'],acquired=owned['acquired_at'],name=guard_name),
                 turn_timer_seconds=0,qte_modes={str(actor):db._qte_enabled_locked(actor)})
    initialize(state,skills)
    token=secrets.token_urlsafe(16)
    db.connection.execute('''INSERT INTO arena_battles(token,chat_id,mode,a_owner,b_owner,a_fighter,b_fighter,
        a_control,b_accepted,status,state_json,floor,created_at,deadline,personal_solo,a_character_slot)
        VALUES(?,?,'wasteland',?,0,?,0,0,1,'active',?,1,?,0,1,?)''',
        (token,chat,actor,actor,json.dumps(state,ensure_ascii=False),now,slot))
    db.connection.execute('''INSERT INTO slave_guard_attempts(chat,worker,next,losses,attempted_at) VALUES(?,?,?,0,?)
        ON CONFLICT(chat,worker) DO UPDATE SET next=excluded.next,attempted_at=excluded.attempted_at''',
                          (chat,actor,now+COOLDOWN,now))
    return dict(notice='Побег начат.', battle=token)


def finish_escape(db,row,state):
    chat,actor=row['chat_id'],row['a_owner']
    info=state['guard_escape']
    owner=ownership(db,chat,actor)
    same=owner and owner['owner_id']==info['owner'] and owner['acquired_at']==info['acquired']
    if same and state['winner']=='a':
        release(db,owner)
        state['escaped']=True
    elif same and state.get('finish_reason')!='surrender':
        db.connection.execute('UPDATE slave_guard_attempts SET losses=losses+1 WHERE chat=? AND worker=?',(chat,actor))


def release(db, own):
    chat,user,owner=own['chat_id'],own['slave_id'],own['owner_id']
    db._settle_materials_locked(chat,owner)
    db.connection.execute('DELETE FROM ownership WHERE chat_id=? AND slave_id=?',(chat,user))
    db.connection.execute('DELETE FROM business_workers WHERE chat_id=? AND owner_id=? AND worker_id=?',
                          (chat,owner,user))
    db.connection.execute('UPDATE slave_guard_attempts SET losses=0 WHERE chat=? AND worker=?',(chat,user))
    db.connection.execute('DELETE FROM slave_guard_ransoms WHERE chat=? AND worker=?',(chat,user))
    db.connection.execute('''INSERT INTO slave_guard_grace VALUES(?,?,?)
        ON CONFLICT(chat,worker) DO UPDATE SET until=excluded.until''',(chat,user,int(time.time())+86400))
    db.connection.execute('UPDATE slave_guards SET worker=NULL,acquired=NULL WHERE chat=? AND owner=? AND worker=?',
                          (chat,owner,user))


def pay_ransom(db, chat, actor, body):
    own=ownership(db,chat,actor)
    if not own or db._npc_reserved_locked(chat,actor) or own['owner_id']!=body.get('owner') or own['acquired_at']!=body.get('acquired'):
        raise ValueError('Владение изменилось. Обнови меню.')
    offered=ransom_for(db,own)
    if not offered or type(body.get('price')) is not int or offered['price']!=body['price']:
        raise ValueError('Цена изменилась или выкуп снят. Обнови меню.')
    db._forge_spend_francs_locked(chat,actor,offered['price'])
    db._add_francs_locked(chat,own['owner_id'],offered['price'])
    release(db,own)
    db._queue_slave_buyout_notice_locked(chat,own['owner_id'],actor,actor,offered['price'])
    return dict(notice='Выкуп оплачен. Ты свободен.')


async def action(db, chat, actor, body):
    cmd=body.get('action');nonce=body.get('nonce')
    if not isinstance(nonce,str) or not 8<=len(nonce)<=80:raise ValueError('Обнови меню и повтори действие.')
    mark=json.dumps(body,sort_keys=True,ensure_ascii=False)
    async with db._lock:
        with db.connection:
            db._require_feature_locked(chat,'slavery')
            old=db.connection.execute('SELECT body,result FROM slave_guard_requests WHERE chat=? AND actor=? AND nonce=?',
                                      (chat,actor,nonce)).fetchone()
            if old:
                if old['body']!=mark:raise ValueError('Запрос уже использован.')
                return json.loads(old['result'])
            if cmd=='guard_escape':
                result=_escape(db,chat,actor)
            elif cmd=='guard_pay_ransom':
                result=pay_ransom(db,chat,actor,body)
            elif cmd=='guard_ransom':
                worker,price=body.get('worker'),body.get('price')
                own=ownership(db,chat,worker) if type(worker) is int and worker>0 else None
                if not own or own['owner_id']!=actor or db._npc_reserved_locked(chat,worker):
                    raise ValueError('Выбери своего работника.')
                if price is None:
                    db.connection.execute('DELETE FROM slave_guard_ransoms WHERE chat=? AND worker=?',(chat,worker))
                else:
                    low,high=ransom_range(db,own)
                    if type(price) is not int or not low<=price<=high:
                        raise ValueError(f'Цена для этого работника: от {low} до {high} ₣.')
                    db.connection.execute('''INSERT INTO slave_guard_ransoms VALUES(?,?,?,?,?)
                        ON CONFLICT(chat,worker) DO UPDATE SET owner=excluded.owner,acquired=excluded.acquired,price=excluded.price''',
                        (chat,worker,actor,own['acquired_at'],price))
                result=dict(notice='Цена выкупа сохранена.' if price is not None else 'Самостоятельный выкуп отключён.')
            elif cmd in ('guard_buy','guard_upgrade'):
                db.connection.execute('INSERT OR IGNORE INTO slave_guard_accounts(chat,owner) VALUES(?,?)',(chat,actor))
                count,stage,_=profile(db,chat,actor)
                if cmd=='guard_upgrade' and stage>=len(UPGRADES):raise ValueError('Больше мест открыть нельзя.')
                if cmd=='guard_buy' and count>=20:raise ValueError('Можно хранить до 20 контрактов.')
                db._forge_spend_francs_locked(chat,actor,PRICE if cmd=='guard_buy' else UPGRADES[stage])
                column='contracts' if cmd=='guard_buy' else 'stage'
                db.connection.execute(f'UPDATE slave_guard_accounts SET {column}={column}+1 WHERE chat=? AND owner=?',(chat,actor))
                result=dict(notice='Контракт добавлен.' if cmd=='guard_buy' else 'Открыты дополнительные слоты.')
            elif cmd in ('guard_assign','guard_release'):
                ident=body.get('guard')
                if not isinstance(ident,str):raise ValueError('Страж не найден.')
                personal=personal_guard(chat,actor)
                personal=personal if personal and ident==personal['id'] else None
                guard=db.connection.execute('SELECT * FROM slave_guards WHERE id=? AND chat=? AND owner=?',(ident,chat,actor)).fetchone()
                if not guard and not personal:raise ValueError('Это не твой страж.')
                if cmd=='guard_release':
                    if personal:raise ValueError('Личного стража нельзя отпустить. Его можно снять с поста.')
                    db.connection.execute('DELETE FROM slave_guards WHERE id=?',(ident,))
                else:
                    worker=body.get('worker')
                    own=ownership(db,chat,worker) if type(worker) is int and worker>0 else None
                    if worker is not None and (not own or own['owner_id']!=actor):
                        raise ValueError('Выбери своего работника.')
                    if own:
                        db.connection.execute('UPDATE slave_guards SET worker=NULL,acquired=NULL WHERE chat=? AND owner=? AND worker=?',
                                              (chat,actor,worker))
                    acquired=own['acquired_at'] if own else None
                    if guard:
                        db.connection.execute('UPDATE slave_guards SET worker=?,acquired=? WHERE id=?',(worker,acquired,ident))
                    elif own and personal:
                        db.connection.execute('INSERT INTO slave_guards(id,chat,owner,source,name,worker,acquired) VALUES(?,?,?,?,?,?,?)',
                                              (ident,chat,actor,personal['source'],personal['name'],worker,acquired))
                result=dict(notice='Страж отпущен.' if cmd=='guard_release' else 'Назначение сохранено.')
            else:raise ValueError('Неизвестное действие стражей.')
            db.connection.execute('INSERT INTO slave_guard_requests VALUES(?,?,?,?,?)',(chat,actor,nonce,mark,json.dumps(result)))
            return result
