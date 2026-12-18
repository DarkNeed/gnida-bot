"""Private guard boss. None of these skills belong to a learnable class."""
from functools import lru_cache

OWNER_ID = 7739179390
NAME = 'Авантюрин'
CLASS = 'aventurine_guard'
TITLE = 'Авантюрин хитростей'
PHASE_SPRITES = ('/static/assets/guards/aventurine-phase-1.webp', '/static/assets/guards/aventurine-phase-2.webp')
LEVEL = 23
FORTIFY, FOUNTAIN, STAKES = 'aven_fortify', 'aven_fountain', 'aven_stakes'
INVEST, ROULETTE = 'aven_invest', 'aven_roulette'
WAGER, LOADED, COLLECT = 'aven_wager', 'aven_loaded', 'aven_collect'
WARD_HP, STARTING_WARD_HP, BLIND_MAX = 112, 88, 7


def sprite(phase):
    return PHASE_SPRITES[phase == 2]


@lru_cache(maxsize=1)
def abilities():
    from arena_engine import Skill

    def move(sid, name, power, cost, cooldown, cast, description, effects=(), tags=(), pierce=None):
        return Skill(sid, name, CLASS, LEVEL, 'magic' if power else None, power, 96, cost, cooldown,
                     effects, 'epic', description, pierce, tags + ('guard_exclusive',), cast)

    def enemy(kind, value, turns=1):
        return dict(kind=kind, id='aven_'+kind, target='enemy', value=value, turns=turns)

    return {skill.skill_id: skill for skill in (
        move(FOUNTAIN, 'Фонтан очков', 25, 0, 0, 3.2, 'Мнимый урон и потеря 10 энергии.', (enemy('resource', -10),)),
        move(STAKES, 'Высокие ставки', 43, 13, 2, 4.1, 'Тяжёлый мнимый удар. Игнорирует часть магической защиты.', pierce=.20),
        move(INVEST, 'Распределённые инвестиции', 45, 14, 2, 4.25, 'Три последовательных мнимых попадания.', tags=('three_strike',)),
        move(FORTIFY, 'Гарантированная ставка', 0, 15, 3, 3.1, 'Ставит щит, который поглощает прямой урон, пока не исчерпается.'),
        move(ROULETTE, 'Акула рулетки', 46, 18, 3, 4.35, 'Мнимая атака и от двух до четырёх Слепых ставок. Попадание повышает получаемый целью урон.',
             (dict(enemy('damage_taken_pct', .18, 2), name='Дрожь от ставки'),)),
        move(WAGER, 'Всё или ничего', 0, 0, 3, 3.8, 'Объявляет число. Удары или действие «Бросить кубики» разыгрывают ставку.'),
        move(LOADED, 'Заряженный выстрел', 72, 0, 1, 4.6, 'Тратит 7 Слепых ставок на семь мнимых ударов от своей магической защиты и восстанавливает часть щита.', tags=('seven_strike','aven_defense_scaling')),
        move(COLLECT, 'Время проигравших вышло', 58, 0, 0, 4.6, 'Наказание за проигранную ставку. При попадании замедляет цель.',
             (dict(enemy('speed_pct', -.30, 2), name='Заключение'),), pierce=.16),
    )}


def battle_catalog(skills, battle):
    return {**skills, **abilities()} if battle and battle.get('sides', {}).get('b', {}).get('aventurine') else skills


def prepare(boss):
    boss.update(class_id=CLASS, level=LEVEL, name=NAME, loadout=list(abilities()),
                stats=dict(max_hp=448, magic_attack=49, physical_attack=30, physical_defense=37, magic_defense=40,
                           speed=25, evasion=6, resource_max=100, resource_regen=10), hp=448, resource=100,
                passive_details=[dict(skill_id='aven_blind_bet',name='Слепые ставки',rarity='epic',effects=[],
                    description='Когда щит поглощает прямой урон, Авантюрин получает ставку. При семи ставках он готовит Заряженный выстрел.')],
                aventurine=dict(phase=1, blind=2, wager=None, collect=False, ward_lock=0))
    ward(boss, STARTING_WARD_HP)


def enter_second_phase(boss):
    if boss['aventurine']['phase'] == 2:
        return
    boss['aventurine']['phase'] = 2
    boss['stats']['speed'] += 3
    boss['stats']['magic_attack'] += 4
    charge(boss, 3)


def effect(side, ident):
    return next((e for e in side['effects'] if e.get('id') == ident), None)


def put(side, ident, **payload):
    side['effects'] = [e for e in side['effects'] if e.get('id') != ident]
    if payload:
        side['effects'].append(dict(id=ident, **payload))


def ward(boss, amount):
    active = effect(boss, 'aven_ward')
    hp = min(WARD_HP, amount + (active['value'] if active else 0))
    put(boss, 'aven_ward', kind='aven_ward', name='Гарантированная ставка', value=hp, duration=3,
        description='Поглощает прямой урон, пока не исчерпается. Попадания по щиту дают Слепые ставки.')
    return hp


def charge(boss, amount):
    m = boss['aventurine']
    m['blind'] = min(BLIND_MAX, m['blind'] + amount)


def absorb(boss, damage):
    active = effect(boss, 'aven_ward')
    if not active or damage <= 0:
        return damage, 0
    held = min(damage, active['value'])
    active['value'] -= held
    if active['value'] == 0:
        put(boss, 'aven_ward')
    charge(boss, 1)
    return damage-held, held


def resist(boss, incoming):
    if incoming.get('kind') != 'stun' or not effect(boss, 'aven_ward'):
        return False
    m, turn = boss['aventurine'], boss['own_turns']
    if m.get('resist_at', -2) > turn-2:
        return False
    m['resist_at'] = turn
    return True


def choose(boss):
    m = boss['aventurine']
    can = lambda sid: not boss['cooldowns'].get(sid) and boss['resource'] >= abilities()[sid].cost
    if m['collect']:
        return COLLECT
    if m['blind'] >= BLIND_MAX and can(LOADED):
        return LOADED
    if m['wager'] is None and boss['own_turns'] > 0 and can(WAGER):
        return WAGER
    if (boss['own_turns'] >= m['ward_lock'] and not effect(boss, 'aven_ward') and can(FORTIFY)):
        return FORTIFY
    last = (boss.get('npc_skill_history') or [''])[-1]
    order = (ROULETTE, INVEST, STAKES, FOUNTAIN) if m['phase'] == 2 else (STAKES, INVEST, FOUNTAIN)
    return next((sid for sid in order if sid != last and can(sid)), FOUNTAIN)


def settle_wager(player, boss, dice, rng):
    m = boss.get('aventurine')
    if not m or m['wager'] is None or min(player['hp'], boss['hp']) <= 0:
        return ''
    score = m['wager']
    sides = [rng.randint(1, 6) for _ in range(dice)]
    total = sum(sides)
    won = total > score
    m.update(wager=None, result=dict(dice=sides, total=total, opponent=score, won=won), collect=not won)
    prefix = f"Всё или ничего: {' + '.join(map(str, sides))} = {total} против {score}. "
    if won:
        resource = min(20, player['stats']['resource_max']-player['resource'])
        player['resource'] += resource
        put(boss, 'aven_ward')
        m['ward_lock'] = boss['own_turns']+2
        put(player, 'aven_lucky', kind='damage_pct', value=.35, duration=2, name='Фортуна на твоей стороне')
        return prefix+f'Выигрыш: щит снят, урон +35%, ресурс +{resource}.'
    put(player, 'aven_unlucky', kind='damage_taken_pct', value=.18, duration=2, name='Неудачная ставка')
    return prefix+'Проигрыш: Авантюрин готовит расплату.'


def after_action(actor, target, skill, hit, parts, rng):
    notes = []
    if (m := actor.get('aventurine')) and actor['hp'] > 0:
        sid = skill.skill_id
        if sid == FORTIFY:
            notes.append(f'Щит: {ward(actor, 90)} HP')
        elif sid == ROULETTE:
            charge(actor, rng.randint(2, 4))
            notes.append(f'Слепые ставки {m["blind"]}/{BLIND_MAX}')
        elif sid == LOADED:
            m['blind'] = max(0, m['blind']-BLIND_MAX)
            if actor['own_turns'] >= m['ward_lock']:
                notes.append(f'Щит: {ward(actor, 43)} HP')
        elif sid == WAGER and target['hp'] > 0:
            m['wager'] = rng.randint(4, 6) if m['phase'] == 1 else rng.randint(7, 9)
            m['result'] = None
            notes.append(f'На столе {m["wager"]}. Ставка открыта')
        elif sid == COLLECT:
            m['collect'] = False
    if (m := target.get('aventurine')) and target['hp'] > 0:
        if skill.hostile and actor.get('controller_id', 0) > 0:
            strikes = sum(p['hit'] for p in parts) if parts is not None else int(hit)
            if text := settle_wager(actor, target, min(4, 1+strikes), rng):
                notes.append(text)
        if m['phase'] == 1 and target['hp']*100 <= target['stats']['max_hp']*45:
            enter_second_phase(target)
            notes.append('Вторая фаза: ставки повышены')
    return notes
