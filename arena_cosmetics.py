"""Account cosmetics and per-character, per-sprite fitting."""
import re

from arena_mirror_dungeon import MIRROR_TITLE


COSMETICS = {
    'winter_cleaned': ('title', 'Почистил ублюдка', 'Победить босса Мандаринового нашествия.', ''),
    'winter_frost': ('frame', 'Иней на рамке', 'Купить рамку в праздничной лавке.', '/static/assets/winter-v2/frost.webp'),
    'winter_cap': ('hat', 'Новогодняя шапка', 'Купить в праздничной лавке. Посадку можно подогнать под свой спрайт.', '/static/assets/winter-v2/hat-fit-v2.webp'),
    'winter_crown': ('hat', 'Корона из второй шапки', 'Обменять королевскую косточку усиленного босса в праздничной лавке.', '/static/assets/winter-v2/crown.webp'),
    'winter_crate': ('prop', 'Ящик с табличкой «Руки прочь»', 'Трофей за косточку обычного Мандарина. Появляется рядом с персонажем в бою.', '/static/assets/winter-v2/shop-crate.webp'),
    'mirror_clear': ('title', MIRROR_TITLE, 'Завершить полную Зеркальную Пустошь.', ''),
}
FIT_SPRITE = re.compile(r'/(?:sprites/[0-9a-f]{64}\.png|static/assets/(?:[a-z0-9_-]+/){0,3}[a-z0-9_-]+\.(?:png|webp|svg))')
FIT_LIMITS = {'x': (0,100), 'y': (0,100), 'size': (8,75), 'angle': (-60,60)}


def public_hat_art(side):
    """Allow only fits that could be used by this combat portrait."""
    art = {side.get('class_avatar_url')}
    fallback = side.get('sprite','ragamuffin')
    art.add('/static/assets/'+fallback+'.png')
    if fallback in ('warrior','mage','priest','hunter'):
        art.add('/static/assets/rpg/'+fallback+'.png')
    elif fallback=='gambler':
        art.add('/static/assets/casino/gambler.png')
    form = ((side.get('archclass') or {}).get('form') or {}).get('id','')
    if re.fullmatch(r'cultist_(cthulhu|yog|shub|hastur)_final',form):
        art.add('/static/assets/archclasses/'+form+'.png')
    return art


class ArenaCosmeticsMixin:
    def _connect_arena_cosmetics(self):
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS arena_cosmetic_unlocks (
                actor_id INTEGER NOT NULL,
                cosmetic_id TEXT NOT NULL,
                PRIMARY KEY (actor_id, cosmetic_id)
            );
            CREATE TABLE IF NOT EXISTS arena_cosmetic_equipped (
                actor_id INTEGER NOT NULL,
                slot TEXT NOT NULL CHECK(slot IN ('title', 'frame')),
                cosmetic_id TEXT NOT NULL,
                PRIMARY KEY (actor_id, slot)
            );
            CREATE TABLE IF NOT EXISTS arena_hat_equipped (
                actor_id INTEGER PRIMARY KEY,
                cosmetic_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS arena_prop_equipped (
                actor_id INTEGER PRIMARY KEY,
                cosmetic_id TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS arena_hat_fits (
                actor_id INTEGER NOT NULL,
                slot INTEGER NOT NULL,
                sprite TEXT NOT NULL,
                x INTEGER NOT NULL,
                y INTEGER NOT NULL,
                size INTEGER NOT NULL,
                angle INTEGER NOT NULL,
                PRIMARY KEY (actor_id, slot, sprite)
            );
        """)

    def _grant_arena_cosmetic_locked(self, actor, cosmetic_id):
        if cosmetic_id not in COSMETICS:
            raise ValueError('Неизвестная награда облика.')
        self.connection.execute(
            'INSERT OR IGNORE INTO arena_cosmetic_unlocks VALUES (?,?)', (actor, cosmetic_id))

    def _arena_cosmetics_locked(self, actor):
        owned = {r['cosmetic_id'] for r in self.connection.execute(
            'SELECT cosmetic_id FROM arena_cosmetic_unlocks WHERE actor_id=?', (actor,))}
        if self.connection.execute(
                'SELECT 1 FROM arena_mirror_reward_weeks WHERE actor_id=? LIMIT 1', (actor,)).fetchone():
            owned.add('mirror_clear')
        selected = {r['slot']: r['cosmetic_id'] for r in self.connection.execute(
            'SELECT slot,cosmetic_id FROM arena_cosmetic_equipped WHERE actor_id=?', (actor,))}
        hat = self._arena_hat_locked(actor)
        if hat:
            selected['hat']=hat
        prop=self.connection.execute('SELECT cosmetic_id FROM arena_prop_equipped WHERE actor_id=?', (actor,)).fetchone()
        if prop:
            selected['prop']=prop['cosmetic_id']
        return [
            dict(id=key, slot=slot, name=name, description=desc, art=art,
                 owned=key in owned, equipped=key in owned and selected.get(slot)==key)
            for key,(slot,name,desc,art) in COSMETICS.items()
        ]

    async def arena_cosmetics(self, actor):
        async with self._lock:
            return self._arena_cosmetics_locked(actor)

    async def arena_cosmetic_equip(self, actor, slot, cosmetic_id):
        async with self._lock:
            with self.connection:
                return self._arena_cosmetic_equip_locked(actor,slot,cosmetic_id)

    def _arena_cosmetic_equip_locked(self, actor, slot, cosmetic_id):
        if slot not in ('title','frame','hat','prop') or not isinstance(cosmetic_id,str):
            raise ValueError('Неизвестный слот облика.')
        table = {'hat':'arena_hat_equipped','prop':'arena_prop_equipped'}.get(slot)
        if not cosmetic_id:
            if table:
                self.connection.execute(f'DELETE FROM {table} WHERE actor_id=?', (actor,))
            else:
                self.connection.execute(
                    'DELETE FROM arena_cosmetic_equipped WHERE actor_id=? AND slot=?', (actor,slot))
            return 'Снято.'
        item=next((x for x in self._arena_cosmetics_locked(actor) if x['id']==cosmetic_id),None)
        if not item or item['slot']!=slot or not item['owned']:
            raise ValueError('Этот предмет облика недоступен.')
        if table:
            self.connection.execute(f'INSERT INTO {table} VALUES (?,?) ON CONFLICT(actor_id) DO UPDATE SET cosmetic_id=excluded.cosmetic_id', (actor,cosmetic_id))
            return 'Облик обновлён.'
        self.connection.execute(
            '''INSERT INTO arena_cosmetic_equipped VALUES (?,?,?)
               ON CONFLICT(actor_id,slot) DO UPDATE SET cosmetic_id=excluded.cosmetic_id''',
            (actor,slot,cosmetic_id))
        return 'Облик обновлён.'

    async def arena_combat_cosmetics(self, actors):
        """Frame and ground accessory for real fighters, in a single batched read."""
        actors=tuple(sorted({actor for actor in actors if type(actor) is int and actor>0}))
        if not actors:
            return {}
        marks=','.join('?' for _ in actors)
        async with self._lock:
            rows=self.connection.execute(f"""
                SELECT actor_id,slot,cosmetic_id FROM arena_cosmetic_equipped
                    WHERE slot='frame' AND actor_id IN ({marks})
                UNION ALL
                SELECT actor_id,'prop',cosmetic_id FROM arena_prop_equipped
                    WHERE actor_id IN ({marks})
            """,actors+actors).fetchall()
        result={}
        for r in rows:
            item=COSMETICS.get(r['cosmetic_id'])
            if item and item[0]==r['slot']:
                result.setdefault(r['actor_id'],{})[r['slot']]=dict(id=r['cosmetic_id'],art=item[3])
        return result

    def _arena_hat_locked(self, actor):
        row = self.connection.execute('SELECT cosmetic_id FROM arena_hat_equipped WHERE actor_id=?', (actor,)).fetchone()
        return row['cosmetic_id'] if row and row['cosmetic_id'] in COSMETICS and COSMETICS[row['cosmetic_id']][0]=='hat' else None

    def _arena_hat_view_locked(self, actor, slot, sprites=None):
        hat = self._arena_hat_locked(actor)
        if not hat:
            return None
        fits = {r['sprite']: {name:r[name] for name in FIT_LIMITS} for r in self.connection.execute(
            'SELECT sprite,x,y,size,angle FROM arena_hat_fits WHERE actor_id=? AND slot=?', (actor,slot))
            if sprites is None or r['sprite'] in sprites}
        return dict(id=hat, art=COSMETICS[hat][3], fits=fits)

    async def arena_hat_view(self, actor, slot=None):
        if not actor:
            return None
        async with self._lock:
            return self._arena_hat_view_locked(actor,self._character_active_locked(actor) if slot is None else slot)

    async def arena_hat_fit(self, actor, expected_slot, sprite, fit):
        if not isinstance(sprite,str) or len(sprite)>160 or not FIT_SPRITE.fullmatch(sprite):
            raise ValueError('Неизвестный спрайт для примерки.')
        if fit is not None and (
            not isinstance(fit,dict) or set(fit)!=set(FIT_LIMITS)
            or any(type(fit[name]) is not int or not lo<=fit[name]<=hi for name,(lo,hi) in FIT_LIMITS.items())
        ):
            raise ValueError('Некорректная посадка шапки.')
        async with self._lock:
            with self.connection:
                slot=self._character_require_locked(actor,expected_slot)
                if not self._arena_hat_locked(actor):
                    raise ValueError('Для примерки сначала надень шапку в «Облике».')
                ids=(actor,slot,sprite)
                self.connection.execute('DELETE FROM arena_hat_fits WHERE actor_id=? AND slot=? AND sprite=?',ids)
                if fit is not None:
                    self.connection.execute('INSERT INTO arena_hat_fits VALUES (?,?,?,?,?,?,?)', ids+tuple(fit[key] for key in FIT_LIMITS))
                    self.connection.execute(
                        'DELETE FROM arena_hat_fits WHERE actor_id=? AND slot=? AND rowid NOT IN (SELECT rowid FROM arena_hat_fits WHERE actor_id=? AND slot=? ORDER BY rowid DESC LIMIT 16)',
                        (actor,slot,actor,slot))
        return 'Посадка сохранена.' if fit is not None else 'Автоподгонка восстановлена.'
