"""Lots, francs and timed game effects for the chat pharmacy."""

import json
import math
import re
import secrets
import time


LEGACY_QUALITY = {'rough': 25, 'standard': 60, 'clean': 85}
SALE_TTL = 600
MAX_PRICE = 10_000_000
MAX_WALLET = 2**63 - 1
BREAK_EVEN = .70
# stat, arena label, low/high bonus %, low/high duration in seconds
BOOSTS = {
    'melatrakhin': ('evasion', 'Уклонение', 4, 12, 600, 3_600),
    'necroglycine': ('magic_defense', 'Магическая защита', 6, 20, 1_200, 7_200),
    'depressants': ('physical_defense', 'Физическая защита', 6, 20, 1_200, 7_200),
    'zigacin': ('physical_attack', 'Физическая атака', 4, 14, 480, 2_700),
    'mephedrone': ('speed', 'Скорость', 3, 10, 120, 600),
    'heroin': ('max_hp', 'Максимум HP', 5, 18, 900, 5_400),
    'cocaine': ('magic_attack', 'Магическая атака', 4, 14, 480, 2_700),
}


def _price(row):
    if row['buyback'] >= 0:
        return row['buyback']
    # Old lots have no recorded precision and keep the price they shipped with.
    return max(1, row['unit_cost'] * (10 + row['quality'] // 4) // 100)


def batch_buyback(cost, precision):
    """Quote the entire craft, never one dose. A transfer does not reprice it."""
    precision = min(1, max(0, precision))
    if precision <= BREAK_EVEN:
        amount = cost * (.45 + .55 * precision / BREAK_EVEN)
    else:
        ceiling = min(.35 * cost, 1000 + .20 * max(0, cost - 7500), 4000)
        amount = cost + ceiling * (precision - BREAK_EVEN) / (1 - BREAK_EVEN)
    return math.floor(amount + .5 + 1e-9)


def boost_for(product, quality, now):
    stat, label, low, high, start, end = BOOSTS[product]
    return dict(stat=stat, label=label, percent=low + round((high - low) * quality / 100),
                until=now + start + round((end - start) * quality / 100))


def lot_bonus(product, quality):
    if product in BOOSTS:
        effect = boost_for(product, quality, 0)
        return dict(label=effect['label'], percent=effect['percent'], duration_seconds=effect['until'])
    return None


def apply_pharmacy_stats(stats, boost):
    stat = boost['stat']
    if stat not in stats:
        return stats
    result = dict(stats)
    # Keep the native fractional stat precision; HP itself is integral.
    extra = result[stat] * boost['percent'] / 100
    result[stat] = result[stat] + (round(extra) if stat == 'max_hp' else round(extra, 2))
    return result


def set_pharmacy_boost(fighter, boost, *, restored=False):
    old = fighter.pop('pharmacy_boost', None)
    if old:
        stat = old['stat']
        fighter['stats'][stat] = round(fighter['stats'][stat] - old['delta'], 2)
        if stat == 'max_hp':
            fighter['stats'][stat] = int(fighter['stats'][stat])
    if boost:
        before = fighter['stats']
        stat = boost['stat']
        after = apply_pharmacy_stats(before, boost)
        if stat in after:
            fighter['stats'] = after
            fighter['pharmacy_boost'] = dict(boost, delta=after[stat] - before[stat])
    if restored:
        fighter['hp'] = fighter['stats']['max_hp']
    else:
        fighter['hp'] = min(fighter['hp'], fighter['stats']['max_hp'])


class PharmacyStockMixin:
    def _connect_pharmacy_stock(self):
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS pharmacy_lots (
                id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER NOT NULL, actor INTEGER NOT NULL,
                product TEXT NOT NULL, quality INTEGER NOT NULL, count INTEGER NOT NULL,
                unit_cost INTEGER NOT NULL, buyback INTEGER NOT NULL DEFAULT -1,
                CHECK(count >= 0), CHECK(quality BETWEEN 0 AND 100));
            CREATE INDEX IF NOT EXISTS pharmacy_lots_owner ON pharmacy_lots(chat,actor);
            CREATE INDEX IF NOT EXISTS pharmacy_lots_variant ON pharmacy_lots(chat,actor,product,quality,unit_cost);
            CREATE TABLE IF NOT EXISTS pharmacy_offers (
                id TEXT PRIMARY KEY, chat INTEGER NOT NULL, seller INTEGER NOT NULL, buyer INTEGER NOT NULL,
                lot INTEGER NOT NULL, product TEXT NOT NULL, quality INTEGER NOT NULL,
                price INTEGER NOT NULL, expires REAL NOT NULL, status TEXT NOT NULL, message INTEGER NOT NULL,
                UNIQUE(chat,seller,message));
            CREATE INDEX IF NOT EXISTS pharmacy_offers_reserve ON pharmacy_offers(lot,status,expires);
            CREATE TABLE IF NOT EXISTS pharmacy_boosts (
                actor INTEGER PRIMARY KEY, product TEXT NOT NULL, quality INTEGER NOT NULL,
                started REAL NOT NULL, expires REAL NOT NULL);
        ''')
        if 'buyback' not in {r[1] for r in self.connection.execute('PRAGMA table_info(pharmacy_lots)')}:
            self.connection.execute('ALTER TABLE pharmacy_lots ADD COLUMN buyback INTEGER NOT NULL DEFAULT -1')

    def _pharmacy_boost_locked(self, actor, now=None):
        now = time.time() if now is None else now
        row = self.connection.execute(
            'SELECT * FROM pharmacy_boosts WHERE actor=? AND expires>?', (actor, now)).fetchone()
        if not row:
            return None
        return dict(product=row['product'], quality=row['quality'],
                    **boost_for(row['product'], row['quality'], row['started']))

    def _pharmacy_buff_locked(self, actor, product, quality, now):
        if product in BOOSTS:
            self.connection.execute('''INSERT INTO pharmacy_boosts VALUES(?,?,?,?,?) ON CONFLICT(actor)
                DO UPDATE SET product=excluded.product,quality=excluded.quality,started=excluded.started,expires=excluded.expires''',
                (actor, product, quality, now, boost_for(product, quality, now)['until']))

    def _pharmacy_add_locked(self, chat, actor, product, quality, count, unit_cost, *, buyback=-1):
        old = self.connection.execute('''SELECT id FROM pharmacy_lots
            WHERE chat=? AND actor=? AND product=? AND quality=? AND unit_cost=? AND buyback=? LIMIT 1''',
            (chat, actor, product, quality, unit_cost, buyback)).fetchone()
        if old:
            self.connection.execute('UPDATE pharmacy_lots SET count=count+? WHERE id=?', (count, old['id']))
        else:
            self.connection.execute('INSERT INTO pharmacy_lots(chat,actor,product,quality,count,unit_cost,buyback) VALUES(?,?,?,?,?,?,?)',
                                    (chat, actor, product, quality, count, unit_cost, buyback))

    def _pharmacy_add_batch_locked(self, chat, actor, product, quality, count, cost, total_buyback):
        price, remainder = divmod(total_buyback, count)
        # Separate equal-quality doses by the rounding remainder so every quote
        # remains fixed even if one dose is sold to another player.
        self._pharmacy_add_locked(chat, actor, product, quality, count - remainder, cost // count, buyback=price)
        if remainder:
            self._pharmacy_add_locked(chat, actor, product, quality, remainder, cost // count, buyback=price + 1)

    def _pharmacy_migrate_locked(self, player):
        if player['doses'] == '{}':
            return
        for product, grades in json.loads(player['doses']).items():
            for old, count in grades.items():
                if old in LEGACY_QUALITY and count > 0:
                    self._pharmacy_add_locked(player['chat'], player['actor'], product, LEGACY_QUALITY[old], count, 0)
        self.connection.execute("UPDATE pharmacy_players SET doses='{}' WHERE chat=? AND actor=?", (player['chat'], player['actor']))

    def _pharmacy_lots_locked(self, chat, actor, now):
        return [dict(id=r['id'], product=r['product'], quality=r['quality'], count=r['count'],
                     available=r['count'] - r['reserved'], buyback=_price(r),
                     bonus=lot_bonus(r['product'], r['quality'])) for r in self.connection.execute('''
            SELECT l.*,(SELECT count(*) FROM pharmacy_offers o WHERE o.lot=l.id AND o.status='open' AND o.expires>?) reserved
            FROM pharmacy_lots l WHERE l.chat=? AND l.actor=? ORDER BY l.product,l.quality,l.id''', (now, chat, actor))]

    def _pharmacy_remove_locked(self, lot, quantity=1):
        self.connection.execute('UPDATE pharmacy_lots SET count=count-? WHERE id=?', (quantity, lot))
        self.connection.execute('DELETE FROM pharmacy_lots WHERE id=? AND count=0', (lot,))

    def _pharmacy_credit_locked(self, chat, actor, amount):
        wallet = self.connection.execute('SELECT balance FROM franc_balances WHERE chat_id=? AND user_id=?',
                                         (chat, actor)).fetchone()
        if (wallet['balance'] if wallet else 0) > MAX_WALLET - amount:
            raise ValueError('Кошелёк продавца переполнен.')
        self._add_francs_locked(chat, actor, amount)

    def _pharmacy_sell_npc_locked(self, chat, actor, body, now):
        ident, nonce = body.get('id'), body.get('nonce')
        quantity = body.get('quantity', 1)
        if type(ident) is not int or not 0 < ident < 2**52 or not isinstance(nonce, str) or not re.fullmatch('[0-9a-f]{32}', nonce):
            raise ValueError('Выбери партию на складе.')
        if type(quantity) is not int or not 0 < quantity < 2**52:
            raise ValueError('Укажи количество доз для продажи.')
        item = f'sell:{ident}'
        old = self.connection.execute('SELECT item,quantity,cost FROM pharmacy_purchases WHERE chat=? AND actor=? AND nonce=?',
                                      (chat, actor, nonce)).fetchone()
        if old:
            if (old['item'], old['quantity']) != (item, quantity):
                raise ValueError('Этот номер операции уже использован.')
            return dict(sold=ident, quantity=quantity, cost=old['cost'])
        lot = next((r for r in self._pharmacy_lots_locked(chat, actor, now) if r['id'] == ident and r['available'] > 0), None)
        if lot is None:
            raise ValueError('Нет свободной дозы в этой партии.')
        if quantity > lot['available']:
            raise ValueError('Число свободных доз изменилось. Обнови запасы и попробуй снова.')
        amount = lot['buyback'] * quantity
        self._pharmacy_remove_locked(ident, quantity)
        self._pharmacy_credit_locked(chat, actor, amount)
        self.connection.execute('DELETE FROM pharmacy_purchases WHERE chat=? AND actor=? AND bought<?', (chat, actor, int(now)-7*86400))
        self.connection.execute('INSERT INTO pharmacy_purchases VALUES(?,?,?,?,?,?,?)',
                                (chat, actor, nonce, item, quantity, amount, int(now)))
        return dict(sold=ident, quantity=quantity, cost=amount)

    async def pharmacy_offer(self, chat, seller, buyer, product, lot_id, price, message):
        if buyer == seller or type(price) is not int or not 1 <= price <= MAX_PRICE:
            raise ValueError('Нужен другой покупатель и цена от 1 до 10 000 000 ₣.')
        async with self._lock:
            with self.connection:
                now = time.time()
                old = self.connection.execute('SELECT * FROM pharmacy_offers WHERE chat=? AND seller=? AND message=?',
                                              (chat, seller, message)).fetchone()
                if old:
                    return None
                self._pharmacy_migrate_locked(self._pharmacy_player_locked(chat, seller))
                self.connection.execute('DELETE FROM pharmacy_offers WHERE chat=? AND seller=? AND expires<?',
                                        (chat, seller, now-7*86400))
                if self.connection.execute("""SELECT 1 FROM pharmacy_offers
                    WHERE chat=? AND seller=? AND status='open' AND expires>?""", (chat, seller, now)).fetchone():
                    raise ValueError('У тебя уже есть открытое предложение. Заверши его или отмени.')
                lots = [r for r in self._pharmacy_lots_locked(chat, seller, now)
                        if r['available'] > 0 and (r['id'] == lot_id if lot_id is not None else r['product'] == product)]
                if not lots:
                    raise ValueError('На складе нет свободных доз этого препарата.')
                if len(lots) > 1:
                    return dict(choices=lots[:8])
                lot = lots[0]
                offer_id = secrets.token_hex(10)
                self.connection.execute("INSERT INTO pharmacy_offers VALUES(?,?,?,?,?,?,?,?,?,'open',?)",
                    (offer_id, chat, seller, buyer, lot['id'], lot['product'], lot['quality'], price, now+SALE_TTL, message))
                return dict(id=offer_id, product=lot['product'], quality=lot['quality'], price=price, seller=seller, buyer=buyer)

    async def pharmacy_resolve_offer(self, chat, actor, offer_id, accept):
        async with self._lock:
            with self.connection:
                now = time.time()
                row = self.connection.execute('SELECT * FROM pharmacy_offers WHERE chat=? AND id=?', (chat, offer_id)).fetchone()
                if not row or actor not in {row['seller'], row['buyer']} or accept and actor != row['buyer']:
                    raise ValueError('Это предложение не для тебя.')
                if row['status'] != 'open':
                    return dict(row)
                if row['expires'] <= now:
                    status = 'expired'
                elif not accept:
                    status = 'cancelled'
                else:
                    lot = self.connection.execute('SELECT * FROM pharmacy_lots WHERE id=? AND chat=? AND actor=?',
                                                  (row['lot'], chat, row['seller'])).fetchone()
                    if not lot or lot['count'] < 1:
                        status = 'cancelled'
                    else:
                        paid = self.connection.execute("""UPDATE franc_balances SET balance=balance-?,updated_at=?
                            WHERE chat_id=? AND user_id=? AND balance>=?""",
                            (row['price'], int(now), chat, actor, row['price']))
                        if not paid.rowcount:
                            raise ValueError('В кошельке этого чата не хватает франков.')
                        self._pharmacy_credit_locked(chat, row['seller'], row['price'])
                        self._pharmacy_remove_locked(row['lot'])
                        self._pharmacy_add_locked(chat, actor, row['product'], row['quality'], 1, lot['unit_cost'], buyback=lot['buyback'])
                        status = 'sold'
                self.connection.execute('UPDATE pharmacy_offers SET status=? WHERE id=?', (status, offer_id))
                return dict(row) | {'status': status}
