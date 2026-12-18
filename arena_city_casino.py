"""Chat-wide exhibition matches and city casino tables; all balances are virtual."""
import asyncio
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
import json
import random
import re
import secrets
import time

import arena_kingdom_finance as finance
from arena_guild_rules import LEVELS, MONSTERS, RANKS, SKILLS, art

ROUND_SECONDS = 7200
MAX_WAGER = 1000
COMMISSION = 5
RED = frozenset((1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36))
RNG = secrets.SystemRandom()


def connect(db):
    db.connection.executescript('''
        CREATE TABLE IF NOT EXISTS casino_rounds (
            chat INTEGER, round INTEGER, closes INTEGER, fighters TEXT, seed TEXT, result TEXT,
            PRIMARY KEY(chat,round));
        CREATE INDEX IF NOT EXISTS casino_round_due ON casino_rounds(closes) WHERE result IS NULL;
        CREATE TABLE IF NOT EXISTS casino_bets (
            chat INTEGER, round INTEGER, actor INTEGER, town TEXT, side INTEGER, stake INTEGER,
            PRIMARY KEY(chat,round,actor));
        CREATE TABLE IF NOT EXISTS casino_requests (
            chat INTEGER,actor INTEGER,nonce TEXT,created INTEGER,result TEXT,PRIMARY KEY(chat,actor,nonce));
        CREATE INDEX IF NOT EXISTS casino_requests_created ON casino_requests(created);
        CREATE TABLE IF NOT EXISTS casino_hands (
            chat INTEGER,actor INTEGER,expires INTEGER,hand TEXT,PRIMARY KEY(chat,actor));
        CREATE INDEX IF NOT EXISTS casino_hands_expires ON casino_hands(expires);
    ''')


def fighter(key):
    m = MONSTERS[key]
    return dict(id=key, name=m['name'], rank=m['rank'], level=LEVELS[RANKS.index(m['rank'])],
                art=art(key), hp=m['hp'], attack=m['attack'], armor=m['armor'], evasion=m['evasion'],
                moves=[dict(name=SKILLS[s].name, power=SKILLS[s].power, accuracy=SKILLS[s].accuracy,
                            kind=SKILLS[s].damage_type) for s in m['skills']])


def simulate(fighters, seed, *, replay=False):
    rng = random.Random(seed)
    hp = [p['hp'] for p in fighters]
    events = []
    for _ in range(60):
        first = int(rng.random() + (fighters[1]['evasion'] - fighters[0]['evasion']) / 150 >= .5)
        for side in (first, 1-first):
            p, target = fighters[side], fighters[1-side]
            move = rng.choice(p['moves'])
            hit = rng.randrange(100) < max(60, move['accuracy'] - target['evasion'])
            critical = hit and rng.random() < .20
            damage = min(hp[1-side], max(1, round((p['attack'] + move['power']*.65 - target['armor']*.4)
                                                  * rng.uniform(.72, 1.28) * (1.65 if critical else 1)))) if hit else 0
            hp[1-side] -= damage
            if replay:
                events.append(dict(side=side, move=move['name'], kind=move.get('kind'), damage=damage,
                                   critical=critical, hp=hp.copy()))
            if not hp[1-side]:
                return side, events
    return None, events


@lru_cache(maxsize=1)
def match_pool():
    def score(pair, count, label):
        return [simulate(pair, f'{label}:{trial}')[0] for trial in range(count)].count(0) / count

    pool = []
    for left, right in combinations(map(fighter, MONSTERS), 2):
        if abs(RANKS.index(left['rank']) - RANKS.index(right['rank'])) > 1:
            continue
        for strong, weak in ((0,1),(1,0)):
            pair = [left.copy(),right.copy()]
            if (score(pair, 96, 'calibration-v1') >= .5) != (strong==0):
                continue
            original = pair[weak]['hp']
            lo,hi = original,round(original*2.2)
            while lo < hi:
                middle = (lo+hi)//2
                pair[weak]['hp'] = middle
                if (score(pair,96,'calibration-v1') < .5) == (weak==0):
                    lo = middle+1
                else:
                    hi = middle
            pair[weak]['hp'] = lo
            # Validate both orientations: positions are randomized per round.
            if all(.45 <= score(p,768,'validation-v1') <= .55 for p in (pair,pair[::-1])):
                pool.append(pair)
            break
    if not pool:
        raise RuntimeError('Casino exhibition has no qualified matches')
    return pool


def _round(db, chat, now, period):
    bucket = now//period
    conn = db.connection
    row = conn.execute('SELECT * FROM casino_rounds WHERE chat=? AND round=?', (chat,bucket)).fetchone()
    if row is None:
        pair = RNG.choice(match_pool()).copy()
        RNG.shuffle(pair)
        conn.execute('INSERT INTO casino_rounds VALUES(?,?,?,?,?,NULL)',
                     (chat,bucket,(bucket+1)*period,json.dumps(pair,ensure_ascii=False),secrets.token_hex(32)))
        row = conn.execute('SELECT * FROM casino_rounds WHERE chat=? AND round=?', (chat,bucket)).fetchone()
    return row


def payout(bets, winner):
    """Return deterministic integer payouts and city shares, with no rounding loss."""
    winners = [b for b in bets if b['side'] == winner]
    losers = [b for b in bets if b['side'] != winner]
    if winner is None or not winners or not losers:
        return {b['actor']: b['stake'] for b in bets}, {}, True
    city_lost = defaultdict(int)
    for b in losers:
        city_lost[b['town']] += b['stake']
    fees = {town: n*COMMISSION//100 for town,n in city_lost.items()}
    profit = sum(city_lost.values()) - sum(fees.values())
    base = sum(b['stake'] for b in winners)
    shares = {b['actor']: divmod(profit*b['stake'], base) for b in winners}
    paid = {b['actor']: b['stake']+shares[b['actor']][0] for b in winners}
    dust = profit - sum(whole for whole,_ in shares.values())
    for actor in sorted(shares, key=lambda a: (-shares[a][1], a))[:dust]:
        paid[actor] += 1
    return paid, fees, False


def _settle(db, row):
    conn = db.connection
    chat, bucket = row['chat'], row['round']
    fighters = json.loads(row['fighters'])
    winner, events = simulate(fighters,row['seed'],replay=True)
    bets = conn.execute('SELECT * FROM casino_bets WHERE chat=? AND round=?', (chat,bucket)).fetchall()
    paid, fees, refunded = payout(bets,winner)
    for actor, amount in paid.items():
        db._add_francs_locked(chat, actor, amount)
    for town, fee in fees.items():
        if fee and conn.execute('SELECT 1 FROM kingdom_towns WHERE id=? AND chat=?',(town,chat)).fetchone():
            city = db._kingdom_row_locked(town)
            finance.credit(db, city, fee)
            db._kingdom_save_locked(city)
    conn.execute('UPDATE casino_rounds SET result=? WHERE chat=? AND round=?',
                 (json.dumps(dict(winner=winner,events=events,refunded=refunded,paid=paid),ensure_ascii=False),chat,bucket))


def _total(cards):
    points = sum(min(10, c//4+1) for c in cards)
    return points + (10 if points<=11 and any(c<4 for c in cards) else 0)


def _balance(db, chat, actor):
    row = db.connection.execute('SELECT balance FROM franc_balances WHERE chat_id=? AND user_id=?',(chat,actor)).fetchone()
    return row['balance'] if row else 0


def _public_hand(hand):
    cards = [hand['dealer'][0], None] if hand['playing'] else hand['dealer']
    return dict(id=hand['id'], player=hand['player'], dealer=cards, total=_total(hand['player']),
                playing=hand['playing'], stake=hand['stake'], paid=hand.get('paid'),
                dealer_total=None if hand['playing'] else _total(cards))


def _finish_hand(db, chat, actor, hand):
    player = _total(hand['player'])
    dealer_natural = len(hand['dealer']) == 2 and _total(hand['dealer']) == 21
    if player < 21 or len(hand['player']) > 2:
        while player <= 21 and _total(hand['dealer']) < 17:
            hand['dealer'].append(hand['deck'].pop())
    dealer = _total(hand['dealer'])
    natural = player == 21 and len(hand['player']) == 2
    multiplier = (0 if player > 21 else (1 if dealer_natural else 2) if natural else
                  0 if dealer_natural else 2 if dealer > 21 or player > dealer else 1 if player == dealer else 0)
    hand.update(playing=False, paid=hand['stake']*multiplier)
    if hand['paid']:
        db._add_francs_locked(chat,actor,hand['paid'])
    db.connection.execute('DELETE FROM casino_hands WHERE chat=? AND actor=?',(chat,actor))


def sweep(db, now, chat=None):
    where, params = ('', (now,)) if chat is None else (' AND chat=?', (now,chat))
    for row in db.connection.execute('SELECT * FROM casino_rounds WHERE result IS NULL AND closes<=?'+where+' LIMIT 30',params).fetchall():
        _settle(db,row)
    for row in db.connection.execute('SELECT * FROM casino_hands WHERE expires<=?'+where+' LIMIT 30',params).fetchall():
        _finish_hand(db,row['chat'],row['actor'],json.loads(row['hand']))
    if chat is None:
        db.connection.execute('DELETE FROM casino_requests WHERE created<?',(now-2*86400,))
        db.connection.execute('DELETE FROM casino_bets WHERE EXISTS(SELECT 1 FROM casino_rounds r WHERE r.chat=casino_bets.chat AND r.round=casino_bets.round AND r.closes<? AND r.result IS NOT NULL)',(now-7*86400,))
        db.connection.execute('DELETE FROM casino_rounds WHERE closes<? AND result IS NOT NULL',(now-7*86400,))


def _public_round(db, row, actor):
    fighters = json.loads(row['fighters'])
    params = (row['chat'],row['round'])
    totals = [0,0]
    for r in db.connection.execute('SELECT side,SUM(stake) AS total FROM casino_bets WHERE chat=? AND round=? GROUP BY side',params):
        totals[r['side']] = r['total']
    bets = db.connection.execute('''SELECT b.actor,b.side,b.stake,COALESCE(u.display_name,'Игрок') AS name
        FROM casino_bets b LEFT JOIN users u ON u.chat_id=b.chat AND u.user_id=b.actor
        WHERE b.chat=? AND b.round=? ORDER BY b.stake DESC,b.actor LIMIT 100''',params).fetchall()
    mine = db.connection.execute('SELECT side,stake FROM casino_bets WHERE chat=? AND round=? AND actor=?',(*params,actor)).fetchone()
    result = json.loads(row['result']) if row['result'] else None
    if result is not None:
        result['payout'] = result.pop('paid').get(str(actor),0)
    return dict(id=row['round'], closes=row['closes'], fighters=fighters, totals=totals,
                bets=[dict(name=b['name'],side=b['side'],stake=b['stake']) for b in bets],
                mine=dict(mine) if mine else None,result=result)


def _perform(db, chat, actor, town, body, now, period):
    conn = db.connection
    game = body.get('game')
    if game == 'bet':
        row = _round(db,chat,now,period)
        side = body.get('side')
        if type(side) is not int or side not in (0,1) or body.get('round') != row['round']:
            raise ValueError('Приём ставок на этот бой уже закрыт. Обнови афишу.')
        if conn.execute('SELECT 1 FROM casino_bets WHERE chat=? AND round=? AND actor=?',(chat,row['round'],actor)).fetchone():
            raise ValueError('На этот бой уже есть твоя ставка.')
    hand_row = conn.execute('SELECT hand FROM casino_hands WHERE chat=? AND actor=?',(chat,actor)).fetchone()
    hand = json.loads(hand_row['hand']) if hand_row else None
    if game in ('hit','stand'):
        if not hand or body.get('hand') != hand['id']:
            raise ValueError('Эта раздача уже завершилась.')
        if game == 'hit':
            hand['player'].append(hand['deck'].pop())
        if game == 'stand' or _total(hand['player']) >= 21:
            _finish_hand(db,chat,actor,hand)
        else:
            conn.execute('UPDATE casino_hands SET hand=? WHERE chat=? AND actor=?',(json.dumps(hand),chat,actor))
        return dict(game='blackjack',hand=_public_hand(hand))
    if game not in ('bet','roulette','dice','blackjack'):
        raise ValueError('Неизвестная игра.')
    stake = body.get('stake')
    if type(stake) is not int or not 10<=stake<=MAX_WAGER:
        raise ValueError(f'Ставка от 10 до {MAX_WAGER} ₣.')
    if game == 'blackjack' and hand:
        raise ValueError('Сначала доиграй текущую раздачу.')
    if game == 'roulette' and body.get('color') not in ('red','black'):
        raise ValueError('Выбери красное или чёрное.')
    db._forge_spend_francs_locked(chat,actor,stake)
    if game == 'bet':
        conn.execute('INSERT INTO casino_bets VALUES(?,?,?,?,?,?)',(chat,row['round'],actor,town,side,stake))
        return dict(game=game)
    if game == 'blackjack':
        deck = list(range(52))
        RNG.shuffle(deck)
        hand = dict(id=secrets.token_hex(8),deck=deck,player=[deck.pop(),deck.pop()],dealer=[deck.pop(),deck.pop()],playing=True,stake=stake)
        if _total(hand['player']) == 21 or _total(hand['dealer']) == 21:
            _finish_hand(db,chat,actor,hand)
        else:
            conn.execute('INSERT INTO casino_hands VALUES(?,?,?,?)',(chat,actor,now+300,json.dumps(hand)))
        return dict(game=game,hand=_public_hand(hand))
    if game == 'roulette':
        pocket = RNG.randrange(37)
        color = 'green' if not pocket else 'red' if pocket in RED else 'black'
        paid = 2*stake if color == body['color'] else 0
        result = dict(game=game,pocket=pocket,color=color,paid=paid)
    else:
        player, dealer = [[RNG.randint(1,6) for _ in range(2)] for _ in range(2)]
        paid = stake+stake*95//100 if sum(player)>sum(dealer) else stake if sum(player)==sum(dealer) else 0
        result = dict(game=game,player=player,dealer=dealer,paid=paid)
    if paid:
        db._add_francs_locked(chat,actor,paid)
    return {**result,'stake':stake}


async def access(db, chat, actor, town, body=None, *, clock=time.time, period=ROUND_SECONDS):
    if not match_pool.cache_info().currsize:
        await asyncio.to_thread(match_pool)
    async with db._lock:
        conn = db.connection
        now = int(clock())
        if not isinstance(town,str) or not conn.execute('''SELECT 1 FROM city_public_buildings b JOIN kingdom_towns t ON t.id=b.town
             WHERE t.chat=? AND b.town=? AND b.kind='casino' ''',(chat,town)).fetchone():
            raise ValueError('В этом поселении нет игорного дома.')
        with conn:
            sweep(db,now,chat)
        game_result = None
        with conn:
            row = _round(db,chat,now,period)
            if body is not None:
                nonce = body.get('nonce')
                if not isinstance(nonce,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{12,64}',nonce):
                    raise ValueError('Некорректный номер запроса.')
                known = conn.execute('SELECT result FROM casino_requests WHERE chat=? AND actor=? AND nonce=?',(chat,actor,nonce)).fetchone()
                if known:
                    game_result = json.loads(known['result'])
                else:
                    game_result = _perform(db,chat,actor,town,body,now,period)
                    conn.execute('INSERT INTO casino_requests VALUES(?,?,?,?,?)',(chat,actor,nonce,now,json.dumps(game_result)))
            hand = conn.execute('SELECT hand FROM casino_hands WHERE chat=? AND actor=?',(chat,actor)).fetchone()
            latest = conn.execute('SELECT * FROM casino_rounds WHERE chat=? AND round<? AND result IS NOT NULL ORDER BY round DESC LIMIT 1',(chat,row['round'])).fetchone()
            return dict(now=now,balance=_balance(db,chat,actor), limit=MAX_WAGER, commission=COMMISSION,
                        round=_public_round(db,row,actor), latest=_public_round(db,latest,actor) if latest else None,
                        hand=_public_hand(json.loads(hand['hand'])) if hand else None,game_result=game_result)
