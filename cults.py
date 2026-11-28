"""Chat-local cults. Shared XP and spendable individual contributions never mix."""

import json
import re
import secrets
import time
from bisect import bisect_right
from datetime import datetime, timedelta, timezone


SIDES = {
    'light': dict(name='Светлый', mark='✦', motto='Оберегайте живых. Мёртвые уже вступили в другой культ.', favored='guild'),
    'dark': dict(name='Тёмный', mark='☾', motto='Бездна смотрит в ответ. Предъявите членский билет.', favored='raid'),
}
DIRECTIONS = {
    'war': dict(name='Воинственное', note='Больше вклада за победы над рейдовыми боссами.', favored='raid'),
    'secret': dict(name='Тайное', note='Больше вклада за завершённые заказы гильдии.', favored='guild'),
    'craft': dict(name='Ремесленное', note='Больше вклада за изготовление трактатов и взносы страниц.', favored='forge'),
}
LEVELS = (0, 100, 300, 700, 1400)
FOUND_COST = 5000
WEEK_LIMIT = 60
PAGE_LIMIT = 10
MEMBER_LIMIT = 60
MSK = timezone(timedelta(hours=3))


def week_key(now):
    today = datetime.fromtimestamp(now, MSK).date()
    return (today - timedelta(days=today.weekday())).isoformat()


def level_for(xp):
    return bisect_right(LEVELS, xp)


def cult_text(body, field, title, limit, required=False, multiline=False):
    raw = body.get(field, '')
    if not isinstance(raw, str):
        raise ValueError(f'«{title}» должно быть текстом.')
    raw = raw.replace('\r\n', '\n').strip()
    if not multiline:
        raw = ' '.join(raw.split())
    if len(raw) > limit or (required and not raw) or any(ord(c) < 32 and c != '\n' for c in raw):
        raise ValueError(f'«{title}»: {"от 1 до" if required else "не более"} {limit} символов.')
    return raw


def shop(side, direction):
    from arena_guild_rules import SUPPLIES
    from arena_equipment import CATALOG

    def supply(item, level, price):
        return dict(id=item, kind='supply', item=item, level=level, price=price,
                    name=SUPPLIES[item]['name'], description=SUPPLIES[item]['description'])

    light = side == 'light'
    pages = {'war': 3, 'secret': 4, 'craft': 5}[direction]
    relic = 'cult_dawn' if light else 'cult_eclipse'
    return [
        supply('bandage' if light else 'ration', 1, 5),
        dict(id='pages', kind='pages', item='common', quantity=pages, level=2, price=12,
             name=f'Обычные страницы ×{pages}', description='Поступают в кузницу трактатов.'),
        supply({'war': 'camp' if light else 'antidote', 'secret': 'scout', 'craft': 'antidote' if light else 'camp'}[direction], 3, 18),
        supply('revive' if light else 'balm', 4, 32),
        dict(id=relic, kind='relic', item=relic, level=5, price=150, name=CATALOG[relic]['name'],
             description='Редкая реликвия B-ранга. Один экземпляр каждой реликвии на аккаунт.'),
    ]


class CultMixin:
    def _connect_cults(self):
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS cults (
                id TEXT PRIMARY KEY, chat INTEGER NOT NULL, name TEXT NOT NULL, name_key TEXT NOT NULL,
                patron TEXT NOT NULL, description TEXT NOT NULL, dogmas TEXT NOT NULL,
                side TEXT NOT NULL, direction TEXT NOT NULL, xp INTEGER NOT NULL DEFAULT 0,
                recruiting INTEGER NOT NULL DEFAULT 0, posted INTEGER NOT NULL DEFAULT 0,
                emblem BLOB, emblem_version INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL,
                UNIQUE(chat,name_key), UNIQUE(chat,id));
            CREATE INDEX IF NOT EXISTS cult_directory ON cults(chat,recruiting,xp DESC,id);
            CREATE TABLE IF NOT EXISTS cult_members (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, cult TEXT NOT NULL, role TEXT NOT NULL,
                joined REAL NOT NULL, balance INTEGER NOT NULL DEFAULT 0, total INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(chat,actor), FOREIGN KEY(chat,cult) REFERENCES cults(chat,id) ON DELETE CASCADE);
            CREATE INDEX IF NOT EXISTS cult_member_list ON cult_members(cult,role,total DESC,actor);
            CREATE TABLE IF NOT EXISTS cult_invites (
                cult TEXT NOT NULL REFERENCES cults(id) ON DELETE CASCADE, target INTEGER NOT NULL,
                expires INTEGER NOT NULL, PRIMARY KEY(cult,target));
            CREATE INDEX IF NOT EXISTS cult_invites_target ON cult_invites(target,expires);
            CREATE TABLE IF NOT EXISTS cult_limits (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, week TEXT NOT NULL,
                earned INTEGER NOT NULL, pages INTEGER NOT NULL, PRIMARY KEY(chat,actor));
            CREATE TABLE IF NOT EXISTS cult_requests (
                chat INTEGER NOT NULL, actor INTEGER NOT NULL, nonce TEXT NOT NULL, fingerprint TEXT NOT NULL,
                created INTEGER NOT NULL, PRIMARY KEY(chat,actor,nonce));
            CREATE TABLE IF NOT EXISTS cult_relics (actor INTEGER NOT NULL, relic TEXT NOT NULL, PRIMARY KEY(actor,relic));
            CREATE TABLE IF NOT EXISTS cult_wallpapers (
                cult TEXT PRIMARY KEY REFERENCES cults(id) ON DELETE CASCADE,
                image BLOB, version INTEGER NOT NULL);
        ''')

    def _cult_member_locked(self, chat, actor):
        return self.connection.execute('SELECT * FROM cult_members WHERE chat=? AND actor=?', (chat, actor)).fetchone()

    def _cult_get_locked(self, chat, ident):
        if not isinstance(ident, str) or not re.fullmatch(r'[0-9a-f]{16}', ident):
            raise ValueError('Некорректный номер культа.')
        row = self.connection.execute('''SELECT c.id,chat,name,patron,description,dogmas,side,direction,xp,
            recruiting,CASE WHEN emblem IS NULL THEN 0 ELSE emblem_version END AS emblem_version,
            COALESCE(CASE WHEN w.image IS NOT NULL THEN w.version END,0) AS wallpaper_version,created
            FROM cults c LEFT JOIN cult_wallpapers w ON w.cult=c.id WHERE chat=? AND c.id=?''', (chat, ident)).fetchone()
        if not row:
            raise ValueError('Культ больше не существует.')
        return row

    def _cult_limits_locked(self, chat, actor, now):
        row = self.connection.execute('SELECT * FROM cult_limits WHERE chat=? AND actor=?', (chat, actor)).fetchone()
        week = week_key(now)
        return (week, row['earned'], row['pages']) if row and row['week'] == week else (week, 0, 0)

    def _cult_credit_locked(self, member, base, now, pages=0):
        chat, actor = member['chat'], member['actor']
        week, earned, donated = self._cult_limits_locked(chat, actor, now)
        gain = min(base, WEEK_LIMIT - earned)
        if gain <= 0:
            return 0
        self.connection.execute('''INSERT INTO cult_limits VALUES(?,?,?,?,?) ON CONFLICT(chat,actor) DO UPDATE SET
            week=excluded.week, earned=excluded.earned, pages=excluded.pages''', (chat, actor, week, earned + gain, donated + pages))
        self.connection.execute('UPDATE cults SET xp=MIN(?,xp+?) WHERE id=?', (LEVELS[-1], gain, member['cult']))
        self.connection.execute('UPDATE cult_members SET total=total+?,balance=balance+? WHERE chat=? AND actor=?',
                                (gain, gain, chat, actor))
        return gain

    def _cult_award_locked(self, chat, actor, kind, *, started=None, party=()):
        # Called only from the original reward/craft transaction, after eligibility.
        m = self._cult_member_locked(chat, actor)
        if not m or (started is not None and m['joined'] > started):
            return 0
        c = self._cult_get_locked(chat, m['cult'])
        base = {'raid': 8, 'guild': 7, 'forge': 3}[kind]
        base += 2 * (DIRECTIONS[c['direction']]['favored'] == kind)
        base += 2 * (SIDES[c['side']]['favored'] == kind)
        if any(p != actor and (ally := self._cult_member_locked(chat, p)) and ally['cult'] == m['cult']
               and (started is None or ally['joined'] <= started) for p in party):
            base += 2
        return self._cult_credit_locked(m, base, time.time())

    def _cult_summary_locked(self, row, actor):
        result = dict(row)
        result['level'] = level_for(row['xp'])
        result['next_xp'] = LEVELS[result['level']] if result['level'] < len(LEVELS) else None
        result['member_count'] = self.connection.execute('SELECT COUNT(*) FROM cult_members WHERE cult=?', (row['id'],)).fetchone()[0]
        result['invited'] = bool(self.connection.execute('SELECT 1 FROM cult_invites WHERE cult=? AND target=? AND expires>?',
                                                         (row['id'], actor, time.time())).fetchone())
        return result

    def _cult_view_locked(self, chat, actor, ident=None):
        member = self._cult_member_locked(chat, actor)
        mine = dict(member) if member else None
        picked = ident or (mine['cult'] if mine else None)
        cult = self._cult_get_locked(chat, picked) if picked else None
        week, earned, pages = self._cult_limits_locked(chat, actor, time.time())
        cards = self.connection.execute('''SELECT c.id,c.chat,c.name,c.patron,c.side,c.direction,c.xp,
            CASE WHEN c.emblem IS NULL THEN 0 ELSE c.emblem_version END AS emblem_version,c.recruiting,
            i.target IS NOT NULL AS invited,(SELECT COUNT(*) FROM cult_members m WHERE m.cult=c.id) AS member_count
            FROM cults c LEFT JOIN cult_invites i ON i.cult=c.id AND i.target=? AND i.expires>?
            WHERE c.chat=? AND (c.recruiting=1 OR i.target IS NOT NULL)
            ORDER BY invited DESC,c.xp DESC,c.id LIMIT 50''', (actor, time.time(), chat)).fetchall()
        listing = [dict(r, level=level_for(r['xp']), invited=bool(r['invited'])) for r in cards]
        owner = bool(mine and cult and mine['cult'] == picked)
        items = []
        members = []
        if owner:
            members = [dict(r) for r in self.connection.execute('''SELECT m.actor,m.role,m.total,
                COALESCE(u.display_name,CAST(m.actor AS TEXT)) AS name FROM cult_members m
                LEFT JOIN users u ON u.chat_id=m.chat AND u.user_id=m.actor WHERE m.cult=?
                ORDER BY CASE m.role WHEN 'founder' THEN 0 WHEN 'officer' THEN 1 ELSE 2 END, m.total DESC,m.actor''', (picked,))]
            items = shop(cult['side'], cult['direction'])
            owned = {r[0] for r in self.connection.execute('SELECT relic FROM cult_relics WHERE actor=?', (actor,))}
            for item in items:
                item['owned'] = item['item'] in owned
        francs = self.connection.execute('SELECT balance FROM franc_balances WHERE chat_id=? AND user_id=?', (chat, actor)).fetchone()
        return dict(chat=chat, actor=actor, cult=self._cult_summary_locked(cult, actor) if cult else None, mine=mine,
                    members=members, shop=items, directory=listing,
                    sides=SIDES, directions=DIRECTIONS, found_cost=FOUND_COST, francs=francs[0] if francs else 0,
                    weekly=dict(earned=earned, limit=WEEK_LIMIT, pages=pages, page_limit=PAGE_LIMIT, week=week), max_members=MEMBER_LIMIT)

    async def cult_view(self, chat, actor, ident=None):
        async with self._lock:
            return self._cult_view_locked(chat, actor, ident)

    def _cult_profile_locked(self, chat, body, ident=None):
        name = cult_text(body, 'name', 'Название', 42, required=True)
        patron = cult_text(body, 'patron', 'Покровитель', 48, required=True)
        desc = cult_text(body, 'description', 'Описание покровителя', 350, multiline=True)
        dogmas = cult_text(body, 'dogmas', 'Догматы', 550, multiline=True)
        same = self.connection.execute('SELECT id FROM cults WHERE chat=? AND name_key=?', (chat, name.casefold())).fetchone()
        if same and same['id'] != ident:
            raise ValueError('В этом чате уже есть культ с таким названием.')
        return (name, name.casefold(), patron, desc, dogmas)

    async def cult_action(self, chat, actor, body):
        if not isinstance(body, dict) or not isinstance(op := body.get('op'), str):
            raise ValueError('Некорректный запрос культа.')
        async with self._lock:
            with self.connection:
                now = time.time()
                m = self._cult_member_locked(chat, actor)
                if op == 'create':
                    if m:
                        raise ValueError('Сначала выйди из текущего культа.')
                    side, direction = body.get('side'), body.get('direction')
                    if not isinstance(side, str) or side not in SIDES or not isinstance(direction, str) or direction not in DIRECTIONS:
                        raise ValueError('Выбери сторону и направление культа.')
                    profile = self._cult_profile_locked(chat, body)
                    spent = self.connection.execute('UPDATE franc_balances SET balance=balance-? WHERE chat_id=? AND user_id=? AND balance>=?',
                                                    (FOUND_COST, chat, actor, FOUND_COST))
                    if not spent.rowcount:
                        raise ValueError('Не хватает франков для основания культа.')
                    ident = secrets.token_hex(8)
                    self.connection.execute('''INSERT INTO cults(id,chat,name,name_key,patron,description,dogmas,side,direction,created)
                        VALUES(?,?,?,?,?,?,?,?,?,?)''', (ident, chat, *profile, side, direction, int(now)))
                    self.connection.execute('INSERT INTO cult_members(chat,actor,cult,role,joined) VALUES(?,?,?,?,?)',
                                            (chat, actor, ident, 'founder', now))
                elif op in ('join', 'decline'):
                    c = self._cult_get_locked(chat, body.get('cult'))
                    ident = c['id']
                    if op == 'join':
                        if m:
                            raise ValueError('Можно состоять только в одном культе этого чата.')
                        invited = self.connection.execute('SELECT 1 FROM cult_invites WHERE cult=? AND target=? AND expires>?',
                                                          (ident, actor, now)).fetchone()
                        if not invited and not c['recruiting']:
                            raise ValueError('Набор закрыт. Попроси личное приглашение.')
                        if self.connection.execute('SELECT COUNT(*) FROM cult_members WHERE cult=?', (ident,)).fetchone()[0] >= MEMBER_LIMIT:
                            raise ValueError('Культ уже заполнен.')
                        self.connection.execute('INSERT INTO cult_members(chat,actor,cult,role,joined) VALUES(?,?,?,?,?)',
                                                (chat, actor, ident, 'member', now))
                        self.connection.execute('DELETE FROM cult_invites WHERE target=? AND cult IN (SELECT id FROM cults WHERE chat=?)', (actor, chat))
                    else:
                        self.connection.execute('DELETE FROM cult_invites WHERE cult=? AND target=?', (ident, actor))
                else:
                    if not m or body.get('cult') != m['cult']:
                        raise ValueError('Выбери свой текущий культ.')
                    ident = m['cult']
                    c = self._cult_get_locked(chat, ident)
                    if op in ('buy', 'donate'):
                        self._cult_trade_locked(m, c, body, now)
                    elif op == 'leave':
                        if m['role'] == 'founder':
                            raise ValueError('Сначала передай руководство или распусти пустой культ.')
                        self.connection.execute('DELETE FROM cult_members WHERE chat=? AND actor=?', (chat, actor))
                    elif op == 'recruit':
                        if m['role'] not in ('founder', 'officer') or type(body.get('open')) is not bool:
                            raise ValueError('Управлять набором могут только основатель и служители.')
                        self.connection.execute('UPDATE cults SET recruiting=? WHERE id=?', (body['open'], ident))
                    else:
                        if m['role'] != 'founder':
                            raise ValueError('Это действие доступно только основателю.')
                        if op == 'edit':
                            self.connection.execute('UPDATE cults SET name=?,name_key=?,patron=?,description=?,dogmas=? WHERE id=?',
                                                    (*self._cult_profile_locked(chat, body, ident), ident))
                        elif op == 'disband':
                            if self.connection.execute('SELECT COUNT(*) FROM cult_members WHERE cult=?', (ident,)).fetchone()[0] != 1:
                                raise ValueError('Распустить можно только культ без других участников.')
                            self.connection.execute('DELETE FROM cult_members WHERE cult=?', (ident,))
                            self.connection.execute('DELETE FROM cult_invites WHERE cult=?', (ident,))
                            self.connection.execute('DELETE FROM cult_wallpapers WHERE cult=?', (ident,))
                            self.connection.execute('DELETE FROM cults WHERE id=?', (ident,))
                        elif op in ('appoint', 'revoke', 'transfer', 'kick'):
                            target = body.get('target')
                            peer = self._cult_member_locked(chat, target) if type(target) is int and 0 < target < 2**52 else None
                            if not peer or peer['cult'] != ident or target == actor:
                                raise ValueError('Выбери другого участника своего культа.')
                            if op == 'kick':
                                self.connection.execute('DELETE FROM cult_members WHERE chat=? AND actor=?', (chat, target))
                            else:
                                role = {'appoint': 'officer', 'revoke': 'member', 'transfer': 'founder'}[op]
                                if op == 'transfer':
                                    self.connection.execute("UPDATE cult_members SET role='officer' WHERE chat=? AND actor=?", (chat, actor))
                                self.connection.execute('UPDATE cult_members SET role=? WHERE chat=? AND actor=?', (role, chat, target))
                        else:
                            raise ValueError('Неизвестное действие культа.')
                return self._cult_view_locked(chat, actor, ident if op == 'decline' else None)

    def _cult_trade_locked(self, m, c, body, now):
        chat, actor, op, nonce = m['chat'], m['actor'], body['op'], body.get('nonce')
        if not isinstance(nonce, str) or not re.fullmatch(r'[0-9a-f]{32}', nonce):
            raise ValueError('Обнови страницу и повтори операцию.')
        action = json.dumps([op, c['id'], body.get('item'), body.get('quantity')], sort_keys=True)
        previous = self.connection.execute('SELECT fingerprint FROM cult_requests WHERE chat=? AND actor=? AND nonce=?', (chat, actor, nonce)).fetchone()
        if previous:
            if previous[0] != action:
                raise ValueError('Этот номер операции уже использован.')
            return
        wallet = None
        if op == 'buy':
            item = next((i for i in shop(c['side'], c['direction']) if i['id'] == body.get('item')), None)
            if not item or level_for(c['xp']) < item['level']:
                raise ValueError('Товар ещё не открыт для этого культа.')
            if m['balance'] < item['price']:
                raise ValueError('Не хватает личных знаков вклада.')
            if item['kind'] == 'supply':
                self.connection.execute('INSERT INTO guild_bag VALUES(?,?,1) ON CONFLICT(actor_id,item) DO UPDATE SET quantity=quantity+1', (actor, item['item']))
            elif item['kind'] == 'pages':
                wallet = self._forge_wallet_locked(chat, actor)
                wallet['pages'][item['item']] = wallet['pages'].get(item['item'], 0) + item['quantity']
            else:
                if not self.connection.execute('INSERT OR IGNORE INTO cult_relics VALUES(?,?)', (actor, item['item'])).rowcount:
                    raise ValueError('Такая реликвия уже получена на этом аккаунте.')
                self._gear_grant_locked(actor, item['item'], 'B', 'rare')
            self.connection.execute('UPDATE cult_members SET balance=balance-? WHERE chat=? AND actor=?', (item['price'], chat, actor))
        else:
            quantity = body.get('quantity')
            if type(quantity) is not int or not 1 <= quantity <= PAGE_LIMIT:
                raise ValueError(f'Укажи число обычных страниц от 1 до {PAGE_LIMIT}.')
            _, earned, donated = self._cult_limits_locked(chat, actor, now)
            gain = quantity * (2 if c['direction'] == 'craft' else 1)
            if donated + quantity > PAGE_LIMIT or earned + gain > WEEK_LIMIT:
                raise ValueError('Такой взнос превышает оставшийся недельный лимит.')
            wallet = self._forge_wallet_locked(chat, actor)
            if wallet['pages'].get('common', 0) < quantity:
                raise ValueError('Не хватает обычных страниц в кузнице.')
            wallet['pages']['common'] -= quantity
            self._cult_credit_locked(m, gain, now, pages=quantity)
        if wallet is not None:
            self._forge_save_wallet_locked(chat, actor, wallet)
        self.connection.execute('DELETE FROM cult_requests WHERE chat=? AND actor=? AND created<?', (chat, actor, int(now) - 30 * 86400))
        self.connection.execute('INSERT INTO cult_requests VALUES(?,?,?,?,?)', (chat, actor, nonce, action, int(now)))

    async def cult_invite(self, chat, actor, target):
        async with self._lock:
            with self.connection:
                m = self._cult_member_locked(chat, actor)
                if not m or m['role'] not in ('founder', 'officer'):
                    raise ValueError('Приглашать могут основатель и служители культа.')
                if self._cult_member_locked(chat, target):
                    raise ValueError('Этот игрок уже состоит в культе данного чата.')
                ident = m['cult']
                now = int(time.time())
                self.connection.execute('DELETE FROM cult_invites WHERE cult=? AND expires<=?', (ident, now))
                if self.connection.execute('SELECT 1 FROM cult_invites WHERE cult=? AND target=?', (ident, target)).fetchone():
                    raise ValueError('Приглашение для этого игрока уже действует 24 часа.')
                if self.connection.execute('SELECT COUNT(*) FROM cult_invites WHERE cult=?', (ident,)).fetchone()[0] >= MEMBER_LIMIT:
                    raise ValueError('Слишком много действующих приглашений.')
                self.connection.execute('INSERT INTO cult_invites VALUES(?,?,?)', (ident, target, now + 86400))
                return self._cult_summary_locked(self._cult_get_locked(chat, ident), target)

    async def cult_open_recruitment(self, chat, actor):
        async with self._lock:
            with self.connection:
                m = self._cult_member_locked(chat, actor)
                if not m or m['role'] not in ('founder', 'officer'):
                    raise ValueError('Открывать набор могут основатель и служители.')
                changed = self.connection.execute('UPDATE cults SET recruiting=1 WHERE id=? AND recruiting=0', (m['cult'],)).rowcount
                return m['cult'] if changed else None

    def _cult_art_editor_locked(self, chat, actor, ident):
        m = self._cult_member_locked(chat, actor)
        if not m or m['cult'] != ident or m['role'] != 'founder':
            raise ValueError('Менять герб и обои может только глава культа.')

    async def cult_require_art_editor(self, chat, actor, ident):
        async with self._lock:
            self._cult_art_editor_locked(chat, actor, ident)

    async def cult_emblem(self, chat, actor, ident, image=None):
        async with self._lock:
            with self.connection:
                self._cult_get_locked(chat, ident)
                if image is not None:
                    self._cult_art_editor_locked(chat, actor, ident)
                    self.connection.execute('UPDATE cults SET emblem=?,emblem_version=emblem_version+1 WHERE id=?', (image or None, ident))
                    return self._cult_view_locked(chat, actor)
                return self.connection.execute('SELECT emblem FROM cults WHERE id=?', (ident,)).fetchone()[0]

    async def cult_wallpaper(self, chat, actor, ident, image=None):
        async with self._lock:
            with self.connection:
                self._cult_get_locked(chat, ident)
                if image is not None:
                    self._cult_art_editor_locked(chat, actor, ident)
                    self.connection.execute('''INSERT INTO cult_wallpapers VALUES(?,?,1) ON CONFLICT(cult)
                        DO UPDATE SET image=excluded.image,version=cult_wallpapers.version+1''', (ident, image or None))
                    return self._cult_view_locked(chat, actor)
                row = self.connection.execute('SELECT image FROM cult_wallpapers WHERE cult=?', (ident,)).fetchone()
                return row[0] if row else None
