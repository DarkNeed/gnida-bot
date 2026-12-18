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
            PRIMARY KEY(chat,actor), UNIQUE(chat,town,plot));
    """)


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
    return dict(home, ranks=area['ranks'], region=area['name'], neutral=False,occupied=occupied)


def boards(db, chat):
    ids = db.connection.execute('SELECT id FROM kingdom_towns t JOIN city_guilds g ON g.town=t.id WHERE t.chat=? ORDER BY t.name,t.id',(chat,))
    return [board_info(db,chat,city) for city in (STARTER, *(row['id'] for row in ids))]


def tax_rate(db, chat, actor, city):
    if city in (STARTER,'survey',None):
        return 0
    resident=db.connection.execute('SELECT 1 FROM city_homes WHERE chat=? AND actor=? AND town=?',
                                   (chat,actor,city)).fetchone()
    return 5 if resident else 10


def stock(board, chat, day, key):
    contract = CONTRACTS.get(key)
    if board.get('occupied') or not contract or contract['rank'] not in board['ranks']:
        return 0
    salt = sha256(f"{chat}:{board['id']}:{day}:{key}".encode()).digest()[0]
    if board['neutral'] and contract['rank']=='D':
        return int(contract['kind']=='hunt' and salt % 3 != 0)
    return board['level'] + 1 + salt % 2


def remaining(db, board, chat, day, key, now, exclude=''):
    used = db.connection.execute('''SELECT COUNT(*) FROM city_guild_passes p
        JOIN guild_runs r ON r.id=p.run WHERE p.chat=? AND p.city=? AND p.day=? AND p.contract=?
        AND p.run<>? AND (r.status IN ('active','completed','retreated','failed') OR
            (r.status='lobby' AND r.expires>?))''',
        (chat,board['id'],day,key,exclude,now)).fetchone()[0]
    return max(0, stock(board,chat,day,key)-used)


def quota(db, actor, day):
    used = dict(db.connection.execute('SELECT band,used FROM city_guild_attempts WHERE actor=? AND day=?',
                                      (actor, day)).fetchall())
    return dict(same=max(0,5-used.get('same',0)), lower=max(0,3-used.get('lower',0)))


def band(rank, contract):
    idx = RANKS.index(contract['rank'])
    if idx > rank:
        raise ValueError('На городской доске нельзя взять заказ выше своего ранга.')
    return 'same' if idx == rank else 'lower'


def check_quota(db, actor, day, contract):
    selected = band(db._guild_hunter_locked(actor)['rank'], contract)
    if not quota(db,actor,day)[selected]:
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
        category = check_quota(db,actor,day,contract)
        db.connection.execute('''INSERT INTO city_guild_attempts VALUES(?,?,?,1)
            ON CONFLICT(actor,day,band) DO UPDATE SET used=used+1''',(actor,day,category))
    run['data']['city_tax_rates']={str(actor):tax_rate(db,row['chat'],actor,row['city']) for actor in run['members']}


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


def housing(town):
    if town is None:
        return dict(stage=1, plots=6, expansion_cost=None)
    data=town['data']
    stage=data['stage'];expansions=data.get('housing_expansions',0)
    return dict(stage=stage, plots=6+4*(stage-1)+2*expansions,
                expansion_cost=7500*(expansions+1) if expansions<stage else None)


def expand_housing(db, town, spend):
    cost=housing(town)['expansion_cost']
    if cost is None:raise ValueError('Жилые кварталы уже достигли предела этого этапа.')
    spend(db,town,cost)
    data=town['data'];data['housing_expansions']=data.get('housing_expansions',0)+1
    return 'Построен новый квартал: открыты два жилых участка.'


def interior(db, chat, actor, ident, town=None):
    places = housing(town)['plots']
    residents = {row['plot']:dict(row) for row in db.connection.execute('''SELECT h.actor,h.plot,h.style,
        COALESCE(u.display_name,'Житель') AS name FROM city_homes h LEFT JOIN users u
        ON u.chat_id=h.chat AND u.user_id=h.actor WHERE h.chat=? AND h.town=?''',(chat,ident))}
    return [dict(plot=i, resident=residents.get(i), own=residents.get(i,{}).get('actor')==actor)
            for i in range(1,places+1)]
