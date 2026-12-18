"""City boards share adventurer ranks, but have local stock and city budgets."""
from hashlib import sha256

from arena_guild_rules import CONTRACTS, RANKS
from arena_kingdom_rules import distance

STARTER = 'starter'
STARTER_POINT = (2, 5)  # Existing neutral junction; never insert an ownership row.
REGIONS = (
    dict(id='mines', name='Старые копи', q=1, r=2, ranks='FE'),
    dict(id='forest', name='Чёрный лес', q=5, r=8, ranks='DE'),
    dict(id='crypt', name='Пояс склепов', q=6, r=1, ranks='CBA'),
    dict(id='caldera', name='Пепельная кальдера', q=12, r=8, ranks='AS'),
)
UPGRADE_COSTS = (4500, 9000, 16000)
MOVE_COOLDOWN = 24 * 60 * 60
BUILDINGS = {
    'forge': dict(name='Кузня', price=12000, art='guild', text='Перековка, разбор снаряжения и комплекты для обороны города.'),
    'casino': dict(name='Игорный дом', price=10000, art='house-blue', text='Рулетка, кости, блэкджек и ставки на общегородские бои монстров.'),
    'inn': dict(name='Таверна', price=7000, art='house-wood', text='Ужины перед походом, разведка и сбор отрядов.'),
}


def connect(db):
    db.connection.executescript("""
        CREATE TABLE IF NOT EXISTS city_guilds(
            town TEXT PRIMARY KEY, name TEXT NOT NULL, level INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS city_guild_passes(
            run TEXT PRIMARY KEY, chat INTEGER NOT NULL, city TEXT NOT NULL,
            day TEXT NOT NULL, contract TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS city_guild_stock
            ON city_guild_passes(chat,city,day,contract);
        CREATE TABLE IF NOT EXISTS city_guild_attempts(
            actor INTEGER NOT NULL, day TEXT NOT NULL, band TEXT NOT NULL,
            used INTEGER NOT NULL, PRIMARY KEY(actor,day,band));
        CREATE TABLE IF NOT EXISTS city_homes(
            chat INTEGER NOT NULL, actor INTEGER NOT NULL, town TEXT NOT NULL,
            plot INTEGER NOT NULL, style TEXT NOT NULL DEFAULT 'wood',
            move_ready_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(chat,actor), UNIQUE(chat,town,plot));
        CREATE TABLE IF NOT EXISTS city_public_buildings(
            town TEXT NOT NULL REFERENCES kingdom_towns(id), plot INTEGER NOT NULL, kind TEXT NOT NULL,
            PRIMARY KEY(town,plot), UNIQUE(town,kind));
    """)
    columns={row['name'] for row in db.connection.execute('PRAGMA table_info(city_homes)')}
    if 'move_ready_at' not in columns:
        db.connection.execute('ALTER TABLE city_homes ADD COLUMN move_ready_at INTEGER NOT NULL DEFAULT 0')
    if 'rent_day' not in columns:
        db.connection.execute("ALTER TABLE city_homes ADD COLUMN rent_day TEXT NOT NULL DEFAULT ''")


def home_for(db, chat, actor):
    row=db.connection.execute('SELECT town,plot,style,move_ready_at FROM city_homes WHERE chat=? AND actor=?',
                              (chat,actor)).fetchone()
    return dict(row) if row else None


def move_home(db, chat, actor, ident, plot, now):
    from arena_raid import raid_day
    home=home_for(db,chat,actor)
    if home and (home['town'],home['plot'])==(ident,plot):
        return 'Ты уже живёшь в этом доме.'
    if home and home['move_ready_at']>now:
        hours,minutes=divmod((home['move_ready_at']-now+59)//60,60)
        wait=f'{hours} ч {minutes} мин' if hours else f'{minutes} мин'
        raise ValueError(f'Переезжать можно раз в сутки. До следующего переезда: {wait}.')
    rent_day=(db.connection.execute('SELECT rent_day FROM city_homes WHERE chat=? AND actor=?',
                                   (chat,actor)).fetchone()['rent_day'] if home else raid_day(now))
    db.connection.execute('''INSERT INTO city_homes(chat,actor,town,plot,move_ready_at,rent_day) VALUES(?,?,?,?,?,?)
        ON CONFLICT(chat,actor) DO UPDATE SET town=excluded.town,plot=excluded.plot,
        move_ready_at=excluded.move_ready_at,rent_day=excluded.rent_day''',
        (chat,actor,ident,plot,now+MOVE_COOLDOWN,rent_day))
    return 'Ты переехал.' if home else 'Дом выбран.'


def is_resident(db, chat, actor, city):
    return bool(db.connection.execute('SELECT 1 FROM city_homes WHERE chat=? AND actor=? AND town=?',
                                      (chat,actor,city)).fetchone())


def rent_cost(stage):
    return 10*stage


def collect_rent(db, day, *, chat=None, actor=None):
    """Only charge the current day; insufficient wallets never go into debt."""
    sql='''SELECT h.chat,h.actor,h.town,t.owner,json_extract(t.data,'$.stage') stage
        FROM city_homes h JOIN kingdom_towns t ON t.id=h.town AND t.chat=h.chat
        JOIN franc_balances w ON w.chat_id=h.chat AND w.user_id=h.actor
        WHERE h.rent_day<>? AND h.actor<>t.owner AND w.balance>=10*json_extract(t.data,'$.stage')'''
    args=[day]
    if chat is not None:sql+=' AND h.chat=?';args.append(chat)
    if actor is not None:sql+=' AND h.actor=?';args.append(actor)
    from arena_kingdom_finance import credit
    towns={}
    for row in db.connection.execute(sql,args).fetchall():
        if not db._feature_enabled_locked(row['chat'],'arena'):continue
        cost=rent_cost(row['stage'])
        if not db.connection.execute('UPDATE franc_balances SET balance=balance-? WHERE chat_id=? AND user_id=? AND balance>=?',
                                     (cost,row['chat'],row['actor'],cost)).rowcount:continue
        towns[row['town']]=towns.get(row['town'],0)+cost
        db.connection.execute('UPDATE city_homes SET rent_day=? WHERE chat=? AND actor=?',(day,row['chat'],row['actor']))
    for ident,total in towns.items():
        town=db._kingdom_row_locked(ident)
        credit(db,town,total)
        db._kingdom_save_locked(town)


def residence_view(db, chat, actor, city, day):
    home=db.connection.execute('''SELECT h.rent_day,t.owner,json_extract(t.data,'$.stage') stage FROM city_homes h
        LEFT JOIN kingdom_towns t ON t.id=h.town AND t.chat=h.chat WHERE h.chat=? AND h.actor=? AND h.town=?''',
        (chat,actor,city)).fetchone()
    if not home:return dict(resident=False,rent=0,rent_due=False)
    rent=rent_cost(home['stage']) if home['stage'] and home['owner']!=actor else 0
    return dict(resident=True,rent=rent,rent_due=bool(rent and home['rent_day']!=day))


def territory_size(db, town):
    return max(1,db.connection.execute('SELECT COUNT(*) FROM kingdom_tiles WHERE town=?',(town,)).fetchone()[0])


def region_at(q, r):
    return min(REGIONS, key=lambda a: distance((q, r), (a['q'], a['r'])))


def city_name(db, chat):
    row = db.connection.execute('SELECT title FROM chats WHERE chat_id=?', (chat,)).fetchone()
    return (row['title'] if row else None) or 'Стартовый город'


def board_info(db, chat, city):
    if city == STARTER:
        title = city_name(db, chat)
        return dict(id=city, title=title, name='Гильдия · ' + title, ranks='FED', level=1, neutral=True)
    home = db.connection.execute('''SELECT t.id,t.name AS title,t.q,t.r,g.name,g.level
        FROM kingdom_towns t JOIN city_guilds g ON g.town=t.id WHERE t.chat=? AND t.id=?''',
        (chat, city)).fetchone()
    if not home:
        raise ValueError('В этом городе нет гильдии.')
    area = region_at(home['q'], home['r'])
    from arena_city_invasions import state
    from arena_kingdom import kingdom_now
    occupied=state(db,home,kingdom_now())['state']=='occupied'
    return dict(home, ranks=area['ranks'], region=area['name'], neutral=False,occupied=occupied,
                territory=territory_size(db,city))


def boards(db, chat):
    ids = db.connection.execute('SELECT id FROM kingdom_towns t JOIN city_guilds g ON g.town=t.id WHERE t.chat=? ORDER BY t.name,t.id',(chat,))
    return [board_info(db,chat,city) for city in (STARTER, *(row['id'] for row in ids))]


def tax_rate(db, chat, actor, city, day=None):
    if city in (STARTER,'survey',None):
        return 0
    return 5 if resident_privileges(db,chat,actor,city,day) else 50


def resident_privileges(db, chat, actor, city, day):
    if day is None:return is_resident(db,chat,actor,city)
    home=residence_view(db,chat,actor,city,day)
    return home['resident'] and not home['rent_due']


def stock(board, chat, day, key):
    contract = CONTRACTS.get(key)
    if board.get('occupied') or not contract or contract['rank'] not in board['ranks']:
        return 0
    salt = sha256(f"{chat}:{board['id']}:{day}:{key}".encode()).digest()[0]
    if board['neutral'] and contract['rank']=='D':
        return int(contract['kind']=='hunt' and salt % 3 != 0)
    return board['level'] + 1 + salt % 2 + max(0,board.get('territory',1)-1)


def remaining(db, board, chat, day, key, now, exclude=''):
    used = db.connection.execute('''SELECT COUNT(*) FROM city_guild_passes p
        JOIN guild_runs r ON r.id=p.run WHERE p.chat=? AND p.city=? AND p.day=? AND p.contract=?
        AND p.run<>? AND (r.status IN ('active','completed','retreated','failed') OR
            (r.status='lobby' AND r.expires>?))''',
        (chat,board['id'],day,key,exclude,now)).fetchone()[0]
    return max(0, stock(board,chat,day,key)-used)


def quota(db, actor, day, chat=None, city=None):
    used = dict(db.connection.execute('SELECT band,used FROM city_guild_attempts WHERE actor=? AND day=?',
                                      (actor, day)).fetchall())
    resident=chat is not None and city is not None and resident_privileges(db,chat,actor,city,day)
    same,lower=(10,6) if resident else (5,3)
    return dict(same=max(0,same-used.get('same',0)), lower=max(0,lower-used.get('lower',0)))


def band(rank, contract):
    idx = RANKS.index(contract['rank'])
    if idx > rank:
        raise ValueError('На городской доске нельзя взять заказ выше своего ранга.')
    return 'same' if idx == rank else 'lower'


def check_quota(db, actor, day, contract, chat=None, city=None):
    selected = band(db._guild_hunter_locked(actor)['rank'], contract)
    if not quota(db,actor,day,chat,city)[selected]:
        raise ValueError('Дневной лимит этого ранга уже исчерпан.')
    return selected


def start(db, run, now, day):
    row = db.connection.execute('SELECT * FROM city_guild_passes WHERE run=?',(run['id'],)).fetchone()
    if not row:
        return
    if row['day'] != day:
        raise ValueError('Суточная доска обновилась. Возьми новый заказ.')
    contract = run['data']['contract']
    if row['city'] != 'survey':
        board = board_info(db,row['chat'],row['city'])
        if not remaining(db,board,row['chat'],day,row['contract'],now,run['id']):
            raise ValueError('Заказы этого типа закончились.')
    for actor in run['members']:
        collect_rent(db,day,chat=row['chat'],actor=actor)
        category = check_quota(db,actor,day,contract,row['chat'],row['city'])
        db.connection.execute('''INSERT INTO city_guild_attempts VALUES(?,?,?,1)
            ON CONFLICT(actor,day,band) DO UPDATE SET used=used+1''',(actor,day,category))
    run['data']['city_tax_rates']={str(actor):tax_rate(db,row['chat'],actor,row['city'],day) for actor in run['members']}


def manage(db, row, action, data):
    from arena_kingdom_finance import spend
    existing = db.connection.execute('SELECT * FROM city_guilds WHERE town=?',(row['id'],)).fetchone()
    if action=='city_guild_name':
        name = data.get('name')
        if not existing or not isinstance(name,str) or not 2 <= len(name.strip()) <= 36:
            raise ValueError('Сначала построй гильдию. Название — от 2 до 36 символов.')
        db.connection.execute('UPDATE city_guilds SET name=? WHERE town=?',(name.strip(),row['id']))
        return 'Гильдия переименована.'
    level = existing['level'] if existing else 0
    if level >= len(UPGRADE_COSTS):
        raise ValueError('Доска уже максимально расширена.')
    spend(db,row,UPGRADE_COSTS[level])
    db.connection.execute('''INSERT INTO city_guilds VALUES(?,?,1)
        ON CONFLICT(town) DO UPDATE SET level=level+1''',(row['id'],('Гильдия · '+row['name'])[:36]))
    return 'Гильдия открыта.' if level==0 else 'Дневная доска расширена.'


def housing(town, db=None):
    if town is None:
        return dict(stage=1, plots=6, expansion_cost=None)
    data=town['data']
    stage=data['stage'];expansions=data.get('housing_expansions',0)
    territory=territory_size(db,town['id']) if db is not None else 1
    plots=6+4*(stage-1)+2*expansions+2*(territory-1)
    if db is not None:
        # A siege can shrink unoccupied edges; never evict a resident or remove a building.
        used=db.connection.execute('''SELECT MAX(plot) FROM (
            SELECT plot FROM city_homes WHERE town=? AND chat=?
            UNION ALL SELECT plot FROM city_public_buildings WHERE town=?)''',
            (town['id'],town['chat'],town['id'])).fetchone()[0]
        plots=max(plots,used or 0)
    return dict(stage=stage, plots=plots,
                expansion_cost=7500*(expansions+1) if expansions<stage else None)


def expand_housing(db, town, spend):
    cost=housing(town)['expansion_cost']
    if cost is None:raise ValueError('Жилые кварталы уже достигли предела этого этапа.')
    spend(db,town,cost)
    data=town['data'];data['housing_expansions']=data.get('housing_expansions',0)+1
    return 'Построен новый квартал: открыты два жилых участка.'


def interior(db, chat, actor, ident, town=None):
    places = housing(town,db)['plots']
    residents = {row['plot']:dict(row) for row in db.connection.execute('''SELECT h.actor,h.plot,h.style,
        COALESCE(u.display_name,'Житель') AS name FROM city_homes h LEFT JOIN users u
        ON u.chat_id=h.chat AND u.user_id=h.actor WHERE h.chat=? AND h.town=?''',(chat,ident))}
    buildings={row['plot']:dict(kind=row['kind'],**BUILDINGS[row['kind']]) for row in db.connection.execute(
        'SELECT plot,kind FROM city_public_buildings WHERE town=?',(ident,))} if town else {}
    return [dict(plot=i, resident=residents.get(i), own=residents.get(i,{}).get('actor')==actor, building=buildings.get(i))
            for i in range(1,places+1)]


def build_on_plot(db,town,actor,plot,kind):
    from arena_kingdom_finance import spend
    if not isinstance(kind,str) or kind not in BUILDINGS:raise ValueError('Выбери постройку.')
    places=interior(db,town['chat'],actor,town['id'],town)
    if type(plot) is not int or not 1<=plot<=len(places):raise ValueError('Выбери свободный участок.')
    if places[plot-1]['resident'] or places[plot-1]['building']:raise ValueError('Участок уже занят.')
    if db.connection.execute('SELECT 1 FROM city_public_buildings WHERE town=? AND kind=?',(town['id'],kind)).fetchone():
        raise ValueError('Такая постройка уже есть в этом поселении.')
    spend(db,town,BUILDINGS[kind]['price'])
    db.connection.execute('INSERT INTO city_public_buildings VALUES(?,?,?)',(town['id'],plot,kind))
    return 'Построено: '+BUILDINGS[kind]['name']+'.'
