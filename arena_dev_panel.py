"""Owner-only adjustments to the operator's own arena account."""
import json
import re
import time

from arena_engine import MAX_FIGHTER_LEVEL, xp_for_next_level
from arena_global import RPG_SCOPE
from arena_guild_rules import RANKS
from bot_config import BOT_OWNER_ID


MAX_FRANCS = 1_000_000
MAX_MATERIALS = 500
MAX_POTIONS = 100


def is_owner(actor):
    return type(actor) is int and actor == BOT_OWNER_ID


def connect(db):
    db.connection.executescript('''
        CREATE TABLE IF NOT EXISTS arena_dev_audit (
            id INTEGER PRIMARY KEY, actor INTEGER NOT NULL, chat INTEGER NOT NULL,
            slot INTEGER NOT NULL, action TEXT NOT NULL, created INTEGER NOT NULL,
            nonce TEXT NOT NULL, request TEXT NOT NULL, changes TEXT NOT NULL,
            UNIQUE(actor,nonce));
        CREATE INDEX IF NOT EXISTS idx_arena_dev_actor_log ON arena_dev_audit(actor,id DESC);
    ''')


def _values(db,chat,actor):
    conn=db.connection
    profile=db._arena_profile_locked(chat,actor,True)
    hunter=db._guild_hunter_locked(actor)
    francs=conn.execute('SELECT balance FROM franc_balances WHERE chat_id=? AND user_id=?',(chat,actor)).fetchone()
    potions=conn.execute("SELECT quantity FROM arena_inventory WHERE chat_id=? AND owner_id=? AND kind='potion' AND content_id='healing'",
                         (RPG_SCOPE,actor)).fetchone()
    materials=dict(conn.execute('SELECT rank,quantity FROM gear_materials WHERE actor=?',(actor,)))
    return dict(level=profile['level'],xp=profile['xp'],rank=RANKS[hunter['rank']],
                francs=francs[0] if francs else 0,potions=potions[0] if potions else 0,
                materials={r:materials.get(r,0) for r in RANKS})


def _view(db,chat,actor,slot,values=None,notice=''):
    rows=db.connection.execute('''SELECT slot,chat,action,created,changes FROM arena_dev_audit
        WHERE actor=? ORDER BY id DESC LIMIT 8''',(actor,))
    return dict(chat=chat,slot=slot,values=values or _values(db,chat,actor),ranks=list(RANKS),
                busy=db._arena_busy_locked(chat,actor),notice=notice,
                limits=dict(level=MAX_FIGHTER_LEVEL,francs=MAX_FRANCS,materials=MAX_MATERIALS,potions=MAX_POTIONS),
                history=[dict(r,changes=json.loads(r['changes'])) for r in rows])


def _integer(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:raise ValueError(f'Введи целое число от {lo} до {hi}.')
    return value


def _change(db,chat,actor,body,before,now):
    action=body['action'];value=body.get('value');conn=db.connection
    if action in ('level','rank','francs'):
        expected=body.get('expected')
        if type(expected) is not type(before[action]) or expected!=before[action]:
            raise ValueError('Значение изменилось. Обнови панель и подтверди новое значение.')
    if action=='level':
        level=_integer(value,1,MAX_FIGHTER_LEVEL)
        if level!=before['level']:
            xp=sum(xp_for_next_level(n) for n in range(1,level))
            if level>before['level']:
                db._grant_profile_xp_locked('personal_profiles',chat,actor,xp-before['xp'])
            # Set exact thresholds, retaining learned moves with their normal level gates.
            conn.execute('UPDATE personal_profiles SET level=?,xp=?,catchup_target_xp=0,updated_at=? WHERE chat_id=? AND user_id=?',
                         (level,xp,now,RPG_SCOPE,actor))
            db._character_save_locked(actor)
    elif action=='rank':
        if not isinstance(value,str) or value not in RANKS:raise ValueError('Неизвестный ранг охотника.')
        grade=RANKS.index(value)
        if value!=before['rank']:
            conn.execute('''UPDATE guild_hunters SET rank=?,peak_rank=MAX(peak_rank,?),reputation=0,
                            streak=0,rank_wins=0,clearance=0,calibrated=1 WHERE actor_id=?''',(grade,grade,actor))
        else:
            conn.execute('UPDATE guild_hunters SET calibrated=1 WHERE actor_id=?',(actor,))
    elif action=='francs':
        amount=_integer(value,0,MAX_FRANCS)
        conn.execute('''INSERT INTO franc_balances(chat_id,user_id,balance,updated_at) VALUES(?,?,?,?)
                        ON CONFLICT(chat_id,user_id) DO UPDATE SET balance=excluded.balance,updated_at=excluded.updated_at''',
                     (chat,actor,amount,now))
    elif action=='materials':
        amount=_integer(value,1,MAX_MATERIALS);rank=body.get('rank')
        if not isinstance(rank,str) or rank not in RANKS:raise ValueError('Выбери ранг материалов.')
        db._gear_material_locked(actor,rank,amount);db._gear_touch_locked(actor)
    elif action=='potions':
        amount=_integer(value,1,MAX_POTIONS)
        db._arena_add_item_locked(chat,actor,'potion','healing','common',amount)
    else:raise ValueError('Неизвестная операция.')


async def access(db,chat,actor,body=None,*,clock=time.time):
    if not is_owner(actor):raise ValueError('Панель доступна только владельцу бота.')
    async with db._lock:
        with db.connection:
            db._require_feature_locked(chat,'arena')
            slot=db._character_require_locked(actor)
            if body is None:return _view(db,chat,actor,slot)
            if not isinstance(body,dict) or set(body)-{'action','value','rank','expected','slot','nonce','confirm'}:
                raise ValueError('Некорректный запрос.')
            action=body.get('action');nonce=body.get('nonce')
            if (not isinstance(action,str) or action not in ('level','rank','francs','materials','potions') or
                not isinstance(nonce,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{12,64}',nonce) or body.get('confirm') is not True):
                raise ValueError('Подтверди операцию.')
            if type(body.get('slot')) is not int:raise ValueError('Обнови панель разработчика.')
            mark=json.dumps(body,sort_keys=True,ensure_ascii=False)
            previous=db.connection.execute('SELECT request,chat FROM arena_dev_audit WHERE actor=? AND nonce=?',(actor,nonce)).fetchone()
            if previous:
                if previous['request']!=mark or previous['chat']!=chat:raise ValueError('Этот номер операции уже использован.')
                return _view(db,chat,actor,slot,notice='Операция уже применена.')
            db._character_require_locked(actor,body['slot'])
            if db._arena_busy_locked(chat,actor):raise ValueError('Сначала заверши бой, рейд или поход.')
            now=int(clock());before=_values(db,chat,actor)
            _change(db,chat,actor,body,before,now)
            after=_values(db,chat,actor)
            changes={k:[before[k],v] for k,v in after.items() if before[k]!=v}
            conn=db.connection
            conn.execute('INSERT INTO arena_dev_audit(actor,chat,slot,action,created,nonce,request,changes) VALUES(?,?,?,?,?,?,?,?)',
                         (actor,chat,slot,action,now,nonce,mark,json.dumps(changes,ensure_ascii=False)))
            return _view(db,chat,actor,slot,after,'Изменение сохранено.' if changes else 'Значение не изменилось.')
