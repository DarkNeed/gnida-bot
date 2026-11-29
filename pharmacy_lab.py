"""Fixed-step game rules for fictional workshop props. No real process parameters."""

import random


STEP_MS = 50
PREP_TICKS = 20
DIFFICULTY_START_COST = 2500
DIFFICULTY_FULL_COST = 15000


def challenge_for(machine, parts, *, material_cost=0):
    # Material order changes the result and tuning, not just the ingredient bill.
    offset = sum((i + 1) * sum(part.encode('ascii')) for i, part in enumerate(parts)) % 17
    rng = random.SystemRandom()
    difficulty = min(1, max(0, (material_cost - DIFFICULTY_START_COST) /
                               (DIFFICULTY_FULL_COST - DIFFICULTY_START_COST)))
    extra = dict(material_cost=material_cost, difficulty=round(difficulty, 4))
    if machine == 'heat':
        drift = 28 + round(14 * difficulty)
        centers = [485 + offset * 4 + rng.randint(-drift, drift) for _ in range(5)]
        return dict(mode=machine, v=2, tick_ms=STEP_MS, prep=PREP_TICKS, limit=400, centers=centers,
                    width=68 - round(22 * difficulty), goal=140 + round(18 * difficulty),
                    push=17 + offset % 4, drop=14 + (offset % 3), surge=offset % 4 + round(2 * difficulty), **extra)
    push = 27 + offset % 6 + round(2 * difficulty)
    # Every target center must be exactly reachable by a perfect release.
    centers = []
    value = speed = 0
    while value < 805:
        speed = min(push, speed + 6)
        value += speed
        if 420 <= value <= 805:
            centers.append(value)
    return dict(mode=machine, v=2, tick_ms=STEP_MS, prep=PREP_TICKS, limit=251, cycle=77,
                centers=[rng.choice(centers) for _ in range(3)], width=64 - round(22 * difficulty), push=push, **extra)


def initial(challenge):
    return dict(value=390 if challenge['mode'] == 'heat' else 0, speed=0, cycle=-1, progress=0, misses=0,
                warning=0, closed=False, pressed=False, hit=False, done=False, low=0, high=0, tick=0, strokes=[])


def _heat_step(c, s, tick, held):
    pos = tick - c['prep']
    i = min(pos // 80, len(c['centers']) - 2)
    fraction = min(80, pos - i * 80)
    middle = (c['centers'][i] * (80 - fraction) + c['centers'][i+1] * fraction) // 80
    s['low'], s['high'] = middle - c['width'], middle + c['width']
    s['speed'] = min(c['push'], s['speed'] + 4) if held else max(-c['drop'], s['speed'] - 4)
    surge = c['surge'] if (pos // 12) % 2 else -c['surge']
    s['value'] = min(1000, max(0, s['value'] + s['speed'] + surge))
    if s['low'] <= s['value'] <= s['high']:
        s['progress'] += 1
    if s['value'] > s['high'] + 82:
        s['warning'] += 1
        if s['warning'] > 7:
            s['misses'] += 1
    else:
        s['warning'] = 0
    if s['progress'] >= c['goal']:
        s['done'] = True


def _press_close(s, hit):
    s['closed'] = True
    s['hit'] = hit
    s['strokes'].append(hit)
    if hit:
        s['progress'] += 1
    else:
        s['misses'] += 1


def _press_step(c, s, tick, held):
    cycle = (tick - c['prep']) // c['cycle']
    if cycle >= 3:
        if not s['closed']:
            _press_close(s, False)
        s['done'] = True
        return
    if cycle != s['cycle']:
        if s['cycle'] >= 0 and not s['closed']:
            _press_close(s, False)
        s.update(cycle=cycle, value=0, speed=0, closed=False, pressed=False, hit=False)
    center = c['centers'][cycle]
    s['low'], s['high'] = center - c['width'], center + c['width']
    if not s['closed']:
        if held:
            s['pressed'] = True
            s['speed'] = min(c['push'], s['speed'] + 6)
            s['value'] = min(1000, s['value'] + s['speed'])
            if s['value'] > s['high']:
                _press_close(s, False)
        elif s['pressed']:
            _press_close(s, s['low'] <= s['value'] <= s['high'])
    if cycle == 2 and s['closed']:
        s['done'] = True


def step(c, s, held):
    if s['done']:
        return
    s['tick'] += 1
    tick = s['tick']
    if tick >= c['prep']:
        if c['mode'] == 'heat':
            _heat_step(c, s, tick, held)
        else:
            _press_step(c, s, tick, held)
    if tick >= c['limit']:
        s['done'] = True


def verdict(c, proof, elapsed_ms, *, precision=False):
    if not isinstance(proof, dict) or type(count := proof.get('ticks')) is not int or not c['prep'] <= count <= c['limit']:
        raise ValueError('Некорректное время работы машинки.')
    if count * c['tick_ms'] > elapsed_ms + 250:
        raise ValueError('Машинка ещё не могла закончить.')
    events = proof.get('input')
    if not isinstance(events, list) or len(events) > c['limit']:
        raise ValueError('Некорректная запись управления.')
    changes, previous, state = {}, c['prep'] - 1, False
    for entry in events:
        if (not isinstance(entry, list) or len(entry) != 2 or type(entry[0]) is not int or type(entry[1]) is not bool
                or not previous < entry[0] <= count or entry[1] == state):
            raise ValueError('Некорректная запись удержаний.')
        previous, state = entry
        changes[previous] = state
    result = initial(c)
    held = False
    samples = heat_score = 0
    releases = []
    for tick in range(1, count + 1):
        held = changes.get(tick, held)
        strokes_before = len(result['strokes'])
        step(c, result, held)
        if precision and c['mode'] == 'heat' and tick >= c['prep'] + 10:
            samples += 1
            middle = (result['low'] + result['high']) // 2
            error = abs(result['value'] - middle)
            heat_score += max(0, 1 - (error / (2 * c['width'])) ** 2)
        elif precision and c['mode'] == 'press' and len(result['strokes']) > strokes_before and result['strokes'][-1]:
            middle = (result['low'] + result['high']) // 2
            releases.append(1 - (abs(result['value'] - middle) / c['width']) ** 2)
    if not result['done'] or result['tick'] != count:
        raise ValueError('Машинка ещё не закончила цикл.')
    power = result['progress']
    if precision:
        if c['mode'] == 'heat':
            score = heat_score / max(samples, 1) * min(1, power / c['goal'])
        else:
            score = sum(releases) / 3
        return score
    if c['mode'] == 'heat':
        grade = 'clean' if power >= c['goal'] and result['misses'] <= 8 else 'standard' if power * 2 >= c['goal'] and result['misses'] <= 38 else 'rough'
    else:
        grade = 'clean' if power == 3 else 'standard' if power == 2 else 'rough'
    return grade
