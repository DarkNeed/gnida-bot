"""Opt-in, account-wide asynchronous arena ladder. Only the challenger is scored."""
import json
import secrets
import time

from leaderboards import MSK, RATING_START, TOP_PAGE_SIZE, elo_delta, rating_season
from datetime import datetime

DAILY = 5
REMATCH = 86400


def connect(db):
    db.connection.executescript('''
        CREATE TABLE IF NOT EXISTS arena_echo_builds(actor INTEGER PRIMARY KEY,name TEXT NOT NULL,
            build TEXT NOT NULL,saved INTEGER NOT NULL,active INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS arena_echo_points(season TEXT,actor INTEGER,rating INTEGER NOT NULL DEFAULT 1000,
            wins INTEGER NOT NULL DEFAULT 0,losses INTEGER NOT NULL DEFAULT 0,draws INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(season,actor));
        CREATE INDEX IF NOT EXISTS idx_echo_points_order ON arena_echo_points(season,rating DESC,wins DESC,actor);
        CREATE TABLE IF NOT EXISTS arena_echo_matches(token TEXT PRIMARY KEY,actor INTEGER,target INTEGER,season TEXT,
            started INTEGER,opponent_rating INTEGER,reward INTEGER,result TEXT);
        CREATE INDEX IF NOT EXISTS idx_echo_matches_recent ON arena_echo_matches(actor,started);
        CREATE INDEX IF NOT EXISTS idx_echo_matches_pair ON arena_echo_matches(actor,target,started);
    ''')


def prize(rating):
    return 200 + 100 * max(0,min(8,(rating-RATING_START)//100))


def _midnight(now):
    return int(datetime.fromtimestamp(now,MSK).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())


def _rating(db,season,actor):
    row=db.connection.execute('SELECT rating FROM arena_echo_points WHERE season=? AND actor=?',(season,actor)).fetchone()
    return row[0] if row else RATING_START


def _active(db,actor):
    return db.connection.execute('SELECT * FROM arena_echo_builds WHERE actor=? AND active=1',(actor,)).fetchone()


def _used(db,actor,now):
    return db.connection.execute('SELECT COUNT(*) FROM arena_echo_matches WHERE actor=? AND started>=?',(actor,_midnight(now))).fetchone()[0]


def _source(db,chat,actor):
    source=db._arena_source_locked(chat,actor,actor,False,True)
    source.pop('pharmacy_boost',None)
    return source


async def registration(db,chat,actor,action,slot=None,*,clock=time.time):
    async with db._lock:
        with db.connection:
            db._require_feature_locked(chat,'arena')
            if action=='exit':
                db.connection.execute('UPDATE arena_echo_builds SET active=0 WHERE actor=?',(actor,))
                return 'Твой ИИ-боец больше не доступен для вызова. Очки сезона сохранены.'
            if action not in ('join','refresh'):raise ValueError('Неизвестное действие рейтинга.')
            db._character_require_locked(actor,slot);db._arena_require_choice_locked(chat,actor,True)
            if db._arena_busy_locked(chat,actor):raise ValueError('Сначала заверши текущий бой.')
            user=db.connection.execute('SELECT display_name FROM users WHERE chat_id=? AND user_id=?',(chat,actor)).fetchone()
            if not user:raise ValueError('Сначала появись в чате.')
            now=int(clock());source=_source(db,chat,actor);name=user[0]
            db.connection.execute('''INSERT INTO arena_echo_builds VALUES(?,?,?,?,1)
                ON CONFLICT(actor) DO UPDATE SET name=excluded.name,build=excluded.build,saved=excluded.saved,active=1''',
                (actor,name,json.dumps(source,ensure_ascii=False),now))
            db.connection.execute('INSERT OR IGNORE INTO arena_echo_points(season,actor) VALUES(?,?)',(rating_season(now),actor))
            return 'Сборка сохранена. Другие игроки могут вызвать её под управлением ИИ.'


async def start(db,chat,actor,target,slot=None,*,clock=time.time):
    from arena_engine import create_battle_state
    from arena_unified_queue import initialize
    if type(target) is not int or target<=0 or actor==target:raise ValueError('Выбери другого участника рейтинга.')
    async with db._lock:
        with db.connection:
            db._require_feature_locked(chat,'arena')
            now=int(clock());season=rating_season(now)
            if not _active(db,actor):raise ValueError('Сначала запишись в рейтинг.')
            foe=_active(db,target)
            if not foe:raise ValueError('Соперник больше не участвует в рейтинге.')
            if db._arena_busy_locked(chat,actor):raise ValueError('Сначала заверши текущий бой.')
            if _used(db,actor,now)>=DAILY:raise ValueError('Дневные попытки закончились. Они обновляются в полночь МСК.')
            if db.connection.execute('SELECT 1 FROM arena_echo_matches WHERE actor=? AND target=? AND started>?',
                                     (actor,target,now-REMATCH)).fetchone():raise ValueError('Этого соперника уже вызывали за последние 24 часа.')
            slot=db._character_require_locked(actor,slot);db._arena_require_choice_locked(chat,actor,True)
            source=_source(db,chat,actor);echo=json.loads(foe['build'])
            # Zero controller means native AI; do not reserve or act for the owner of the copy.
            echo.update(slave_id=0,owner_id=0,controlled=False)
            echo.pop('pharmacy_boost',None)
            classes,skills=db._fighter_catalog_locked()
            if not db._arena_class_enabled_locked(chat,echo['class_id']):raise ValueError('Класс этого соперника отключён в чате.')
            for key in ('loadout','granted_skills','known_skills'):
                echo[key]=[s for s in echo.get(key,[]) if db._arena_content_enabled_locked(chat,'skill',s)]
            rating=_rating(db,season,target);amount=prize(rating);token=secrets.token_urlsafe(16)
            state=create_battle_state(source,echo,classes=classes,skills=skills,action_queue_version=True)
            state.update(rank_echo=dict(name=foe['name'],rating=rating,prize=amount,season=season),
                         turn_timer_seconds=0,qte_modes={str(actor):db._qte_enabled_locked(actor)})
            initialize(state,skills)
            db.connection.execute('''INSERT INTO arena_battles(token,chat_id,mode,a_owner,b_owner,a_fighter,b_fighter,
                a_control,b_accepted,status,state_json,floor,created_at,deadline,personal_solo,a_character_slot)
                VALUES(?,?,'wasteland',?,0,?,0,0,1,'active',?,1,?,0,1,?)''',
                (token,chat,actor,actor,json.dumps(state,ensure_ascii=False),now,slot))
            db.connection.execute('INSERT INTO arena_echo_matches VALUES(?,?,?,?,?,?,?,NULL)',(token,actor,target,season,now,rating,amount))
            db.connection.execute('INSERT OR IGNORE INTO arena_echo_points(season,actor) VALUES(?,?)',(season,actor))
            return db._arena_row_locked(token)


def finish(db,row,state):
    match=db.connection.execute('SELECT * FROM arena_echo_matches WHERE token=?',(row['token'],)).fetchone()
    state['rewards']={}
    if match and not match['result']:
        actor,season=match['actor'],match['season'];before=_rating(db,season,actor)
        outcome='win' if state['winner']=='a' else 'loss' if state['winner']=='b' else 'draw'
        earned=match['reward'] if outcome=='win' else 0
        delta=elo_delta(before,match['opponent_rating'],int(outcome=='win')) if outcome!='draw' else 0
        rating=max(0,before+delta)
        result=dict(season=season,rating=rating,delta=rating-before,francs=earned,outcome=outcome)
        db.connection.execute('''UPDATE arena_echo_points SET rating=?,wins=wins+?,losses=losses+?,draws=draws+?
                                 WHERE season=? AND actor=?''',(rating,int(outcome=='win'),int(outcome=='loss'),int(outcome=='draw'),season,actor))
        db.connection.execute('UPDATE arena_echo_matches SET result=? WHERE token=?',(json.dumps(result),row['token']))
        if earned:db._add_francs_locked(row['chat_id'],actor,earned)
        state['echo_result']=result
    elif match:state['echo_result']=json.loads(match['result'])
    db.connection.execute("UPDATE arena_battles SET status='finished',finished_at=? WHERE id=?",(int(time.time()),row['id']))


async def board(db,actor,*,season=None,page=0,mine=False,clock=time.time):
    now=int(clock());current=rating_season(now);season=season or current
    try:
        if datetime.strptime(season,'%Y-%m').strftime('%Y-%m')!=season or season>current or type(page) is not int or page<0:raise ValueError
    except (ValueError,TypeError):raise ValueError('Некорректная страница рейтинга.') from None
    live=season==current
    async with db._lock:
        conn=db.connection;registered=_active(db,actor)
        sql=('FROM arena_echo_builds b LEFT JOIN arena_echo_points p ON p.actor=b.actor AND p.season=? WHERE b.active=1' if live else
             'FROM arena_echo_builds b JOIN arena_echo_points p ON p.actor=b.actor AND p.season=? WHERE 1=1')
        score='COALESCE(p.rating,1000)';wins='COALESCE(p.wins,0)'
        total=conn.execute('SELECT COUNT(*) '+sql,(season,)).fetchone()[0]
        points=conn.execute('SELECT * FROM arena_echo_points WHERE season=? AND actor=?',(season,actor)).fetchone()
        own=dict(points) if points else dict(actor=actor,rating=RATING_START,wins=0,losses=0,draws=0)
        own['actor_id']=actor
        own['place']=None
        if (live and registered) or (not live and points):
            own['place']=1+conn.execute(f'''SELECT COUNT(*) {sql} AND ({score}>? OR
                ({score}=? AND ({wins}>? OR ({wins}=? AND b.actor<?))))''',
                (season,own['rating'],own['rating'],own['wins'],own['wins'],actor)).fetchone()[0]
        pages=max(1,(total+TOP_PAGE_SIZE-1)//TOP_PAGE_SIZE)
        page=min((own['place']-1)//TOP_PAGE_SIZE if mine and own['place'] else page,pages-1);offset=page*TOP_PAGE_SIZE
        left=max(0,DAILY-_used(db,actor,now))
        rows=conn.execute(f'''SELECT b.actor AS actor_id,b.name,json_extract(b.build,'$.level') AS level,
            {score} AS rating,{wins} AS wins,COALESCE(p.losses,0) AS losses,COALESCE(p.draws,0) AS draws {sql}
            ORDER BY rating DESC,wins DESC,b.actor LIMIT ? OFFSET ?''',(season,TOP_PAGE_SIZE,offset)).fetchall()
        recent={r[0] for r in conn.execute('SELECT target FROM arena_echo_matches WHERE actor=? AND started>?',(actor,now-REMATCH))} if live else set()
        entries=[dict(r,place=offset+i,prize=prize(r['rating']),can_fight=bool(live and registered and left and r['actor_id']!=actor and r['actor_id'] not in recent)) for i,r in enumerate(rows,1)]
        seasons=sorted({current,season}|{r[0] for r in conn.execute('SELECT DISTINCT season FROM arena_echo_points')},reverse=True)
        return dict(echo=True,registered=bool(registered),season=season,current_season=current,archived=not live,
                    entries=entries,own=own,total=total,page=page,pages=pages,seasons=seasons,left=left,daily=DAILY)
