"""Persistent completion-time scheduling for every live combat adapter.

The clock advances only when all ready humans have committed. QTE is a
server-replayed boundary at completion, never another source of combat time.
Legacy saves without unified_version keep their original engine.
"""
from copy import deepcopy
import random
import secrets

from arena_skill_timing import duration, forecast, schedule, release
from arena_action_queue import COLORS
from arena_cultist import consume_whisper, record_action
import arena_summons as summons

VERSION = 3


def enabled(data):
    return data.get('unified_version') == VERSION


def roster(data):
    if 'sides' in data:
        return {**data['sides'], **summons.troop(data)}
    return {**{k: p['fighter'] for k, p in data['players'].items()},
            **(data.get('enemies') or {'boss': data['boss']}), **summons.troop(data)}


def humans(data):
    if 'sides' in data:
        return [k for k, f in data['sides'].items() if f['controller_id'] > 0 and f['hp'] > 0]
    return [k for k, p in data['players'].items() if not p.get('withdrawn') and p['fighter']['hp'] > 0]


def clock(data):
    return data.setdefault('_unified', dict(time=0., pending=[], group=[], choices={}, actions=0))


def ready(data):
    q = clock(data)
    busy = {e['actor'] for e in q['pending'] + q['group']}
    return [k for k in humans(data) if k not in busy]


def choice(data, key):
    return clock(data)['choices'].setdefault(key, secrets.token_hex(12))


def pair(actor, target):
    from arena_raid_engine import pair_state
    return pair_state(actor, target)


def _enemy_ids(data):
    if 'sides' in data:
        return [k for k, f in data['sides'].items() if f['controller_id'] == 0]
    return list(data.get('enemies') or {'boss': data['boss']})


def cast_team(data):
    owners = {key: owner for key, (owner, _, _) in summons.units(data).items()}
    if 'sides' in data:
        return lambda key: owners.get(key, key)
    enemies = set(_enemy_ids(data))
    return lambda key: 'enemy' if key in enemies else 'party'


def _summon_target(fighters, team, owner, preferred):
    foes = [key for key, fighter in fighters.items() if team(key) != team(owner)
            and fighter['hp'] > 0 and not fighter.get('is_summon')
            and (not fighter.get('nzd_ritual') or fighter.get('nzd_ritual_complete'))]
    return preferred if preferred in foes else next(iter(foes), None)


def _plan(data, skills):
    from arena_engine import effective_skill
    if data.get('nazarick_run_id'):
        from arena_nazarick_guardians import prepare
        prepare(data)
    q, fighters = clock(data), roster(data)
    if data.get('nazarick_run_id') and data.get('kind')=='encounter':
        stale={e['actor'] for e in q['pending'] if fighters.get(e['actor'],{}).get('nzd_guardian') and e.get('intent',{}).get('phase')!=fighters[e['actor']].get('nzd_phase')}
        if stale:
            q['pending']=[e for e in q['pending'] if e['actor'] not in stale]
            from arena_encounters import set_intents
            set_intents(data,skills)
    brood = summons.units(data)
    q['pending'] = [e for e in q['pending'] if not summons.is_key(e['actor']) or
                    e['actor'] in brood and summons.action_skill(brood[e['actor']][2])]
    busy = {e['actor'] for e in q['pending'] + q['group']}
    enemies = _enemy_ids(data)
    claimed = {e['intent'].get('original_target', e['target']) for e in q['pending'] + q['group']
               if e['actor'] in enemies and 'intent' in e}
    for key in enemies:
        if key in busy or fighters[key]['hp'] <= 0 or not humans(data):
            continue
        if 'sides' in data:
            from arena_npc_ai import choose_skill
            target = 'a' if key == 'b' else 'b'
            if fighters[key].get('aventurine'):
                from arena_aventurine import choose
                sid = choose(fighters[key])
            else:
                sid = choose_skill(dict(pair(fighters[key], fighters[target]), active_side='a'), 'a', skills)
            if sid in skills and skills[sid].hostile:
                target = summons.choose_target(brood, target, fighters[key].get('own_turns', 0), claimed)
            intent = dict(kind='attack', skill=sid, targets=[target])
        else:
            intent = deepcopy((data.get('enemy_intents') or {'boss': data['intent']}).get(key, {}))
            sid = intent.get('skill')
            target = next((k for k in intent.get('targets', []) if k in humans(data)), humans(data)[0])
            if (data.get('kind') == 'encounter' and not fighters[key].get('nzd_guardian')
                    and not intent.get('area') and not intent.get('interceptor')
                    and len(intent.get('targets', [])) == 1 and sid in skills and skills[sid].hostile):
                target = summons.choose_target(brood, target, fighters[key].get('own_turns', 0), claimed)
                intent['targets'] = [target]
                data['enemy_intents'][key] = intent
        skill = effective_skill(pair(fighters[key], fighters[target]), 'a', sid, skills) if sid in skills else None
        from arena_engine import Skill
        utility = Skill('queue_utility', 'Подготовка', 'universal', 1, None, 0, 100, 0, 0)
        event = schedule(q, key, sid, target, duration(fighters[key], skill or utility))
        consume_whisper(fighters[key])
        event['intent'] = intent
        if summons.is_key(target):
            claimed.add(target)
    team = cast_team(data)
    for key, (owner, _, unit) in brood.items():
        if key in busy or not (attack := summons.action_skill(unit)):
            continue
        # Follow the owner's most recent hostile target if it is still alive.
        if target := _summon_target(fighters, team, owner, unit.get('prey')):
            schedule(q, key, attack.skill_id, target, duration(unit, attack))
            consume_whisper(unit)


def initialize(data, skills):
    clock(data)
    # An issued defense proof must still describe the battle it was issued for.
    if not data.get('_queue_wait'):
        summons.enable(data)
    _plan(data, skills)
    for key in ready(data):
        choice(data, key)
    if 'sides' in data and ready(data):
        data['active_side'] = ready(data)[0]


def submit(data, key, sid, target, skills, *, ident=None, timeout=False):
    from arena_engine import validate_skill, Skill
    from arena_pets import pet_cost
    from arena_mirror_effects import gift_cost
    if not isinstance(sid, str):raise ValueError('Некорректный навык.')
    initialize(data, skills)
    if data.get('_queue_wait') or data.get('finished') or key not in ready(data):
        raise ValueError('У бойца уже готовится действие или идёт мини-игра.')
    if not timeout and ident != choice(data, key):
        raise ValueError('Выбор уже изменился. Обнови бой.')
    fighters = roster(data)
    if target not in fighters or fighters[target]['hp'] <= 0 or target == key:
        raise ValueError('Выбери живого противника.')
    team = cast_team(data)
    if team(target) == team(key):
        raise ValueError('Выбери живого противника.')
    actor = fighters[key]
    if sid in ('defend','potion','guard_contract') or sid.startswith('chaplain_anchor:'):
        if sid=='guard_contract' and (not data.get('guard_recruit') or key!='a' or target!='b' or data.get('guard_contract_result')):
            raise ValueError('Контракт недоступен.')
        if sid.startswith('chaplain_anchor:'):
            from arena_chaplain import validate_anchor
            validate_anchor(data, sid)
        skill = Skill(sid, 'Защита' if sid == 'defend' else 'Поддержка', 'universal', 1, None, 0, 100, 0, 0)
        cost = 0
    else:
        skill = validate_skill(pair(actor, fighters[target]), 'a', sid, skills)
        cost = pet_cost(actor, skill, gift_cost(actor, skill))
    direct = 'sides' in data
    reservations = clock(data).get('intercepts', {}) if direct else data['players'][key]
    ticket = key if direct else 'intercept_source'
    if reservations.get(ticket):
        if actor['resource'] < cost + 8:
            raise ValueError('Не хватает энергии с учётом перехвата.')
        actor['resource'] -= 8
        reservations.pop(ticket, None)
    actor['resource'] -= cost
    event = schedule(clock(data), key, sid, target, duration(actor, skill))
    consume_whisper(actor)
    event.update(reserved=cost, timeout=timeout)
    if data.get('winter') and not timeout:
        from arena_winter_combat import after_submit
        after_submit(data,key,actor,skill,event)
    if skill.hostile:
        for owner, _, unit in summons.units(data).values():
            if owner == key:unit['prey'] = target
    clock(data)['choices'].pop(key, None)
    if 'sides' not in data:
        data['players'][key].update(selected=sid, selected_target=target)
    return event


def _log(data, key, target, text, **event):
    if 'sides' in data:
        from arena_engine import battle_status_snapshot
        side = key if key in data['sides'] else key.split(':')[1]
        seq = max(data.get('event_seq', 0), data['log'][-1].get('seq', 0) if data['log'] else 0) + 1
        data['event_seq'] = seq
        data['log'].append(dict(seq=seq, side=side, source=key, target=target, text=text,
            status_after=battle_status_snapshot(data), summons_after=deepcopy(summons.public(data)), **event))
    else:
        from arena_raid_engine import log_event
        log_event(data, key, target, text, **event)
        data['log'][-1]['cast_at'] = clock(data)['time']


def _finish(data):
    if 'sides' in data:
        alive = [k for k, f in data['sides'].items() if f['hp'] > 0]
        if len(alive) < 2:
            data.update(finished=True, winner=alive[0] if alive else None)
        if clock(data)['actions'] >= 200 and not data['finished']:
            data.update(finished=True, winner=None, finish_reason='turn_limit')
    else:
        from arena_raid_engine import finish_if_needed
        finish_if_needed(data)
    if data.get('finished'):
        clock(data)['pending'] = []
    return data.get('finished', False)


def _begin(data, key):
    from arena_engine import restore_turn_resource
    from arena_plague import begin_turn
    if summons.is_key(key) or key not in roster(data):return
    fighter = roster(data)[key]
    if fighter['hp'] <= 0:
        return
    for unit_key, (owner, _, unit) in summons.units(data).items():
        if owner == key and (damage := summons.tick_protector(fighter, unit)) > 0:
            _log(data, unit_key, unit_key, f'Периодический урон: −{damage} HP.', damage=damage, actor_name=unit['name'])
    # Raid NPC handlers already apply their own start-of-action plague tick.
    # Direct opponents use the same begin boundary as the player's fighter.
    poison = begin_turn(fighter) if 'sides' in data or key in humans(data) else 0
    gain = restore_turn_resource(fighter)
    if data.get('winter'):
        from arena_winter_combat import begin
        begin(data,key,fighter)
    if poison or gain:
        _log(data, key, key, ('Чума: −'+str(poison)+' HP. ' if poison else '') + ('Энергия: +'+str(gain)+'.' if gain else ''),
             **(dict(action_kind='resource_regen', resource_regen={key: gain}) if gain and not poison else {}))
    choice(data, key)


def _release_group(data, skills, rng):
    from arena_engine import effective_skill
    q, fighters = clock(data), roster(data)
    q['previous_time'] = q['time']
    q['group'] = release(q, team=cast_team(data))
    data['_cast_queue'] = dict(time=q['time'], round=data.get('round'), entries=[],
        signature=[data.get('nazarick', {}).get('stage'), data.get('nazarick', {}).get('phase')])
    data['_cast_queue']['guardian_phases']={key:f.get('nzd_phase') for key,f in fighters.items() if f.get('nzd_guardian')}
    if 'sides' not in data:
        from arena_raid_engine import raid_snapshot
        data['round_before'] = raid_snapshot(data)
    # Preserve the declared intent of this exact cast, not a later AI readback.
    for event in q['group']:
        if 'intent' in event and 'sides' not in data:
            if data.get('enemies'):
                data.setdefault('enemy_intents', {})[event['actor']] = event['intent']
            if event['actor'] == 'boss':
                data['intent'] = event['intent']
    released = []
    enemy_keys = [e['actor'] for e in q['group'] if e['actor'] in _enemy_ids(data)]
    if 'sides' not in data:
        if data.get('kind') == 'encounter':
            from arena_action_queue import _release
            released = [r for key in enemy_keys if (r := _release(data, key, skills))]
        else:
            from arena_boss_queue import _prepare
            released = _prepare(data, enemy_keys, skills, rng)
    else:
        for event in q['group']:
            if event['actor'] in enemy_keys:
                if any(e['kind'] == 'stun' for e in fighters[event['actor']]['effects']):continue
                released.append(dict(source=event['actor'], fighter=deepcopy(fighters[event['actor']]),
                                     intent=deepcopy(event['intent'])))
    for cast in released:
        intent = cast['intent']
        if intent.get('area'):
            cast['summon_targets'] = {k: owner for k, (owner, _, _) in summons.units(data).items()
                                      if owner in intent.get('targets', [])}
    attacks = {}
    for event in q['group']:
        key, sid = event['actor'], event['skill']
        if key not in humans(data) or sid not in skills:
            continue
        f, target = fighters[key], fighters.get(event['target'])
        if not target or target.get('is_summon'):
            continue
        if not effective_skill(pair(f,target),'a',sid,skills).hostile:continue
        if f['hp'] > 0 and target['hp'] > 0 and not any(e['kind'] == 'stun' for e in f['effects']):
            attacks[key] = event
    targets = {k for r in released if r['intent'].get('targets') and r['intent']['targets'][0] in fighters and r['intent'].get('skill') in skills and
               effective_skill(pair(r['fighter'],fighters[r['intent']['targets'][0]]),'a',r['intent']['skill'],skills).hostile
               for k in r['intent']['targets'] if k in humans(data)}
    # In PvP both human casts may land at the same timestamp.
    if 'sides' in data:
        for key, event in attacks.items():
            target = event['target']
            if target in humans(data):
                released.append(dict(source=key, fighter=deepcopy(fighters[key]), intent=dict(skill=event['skill'], targets=[target])))
                targets.add(target)
    eligible = sorted(k for k in set(attacks) | targets if data.get('qte_modes', {}).get(str(fighters[k]['controller_id'])))
    data['_queue_wait'] = dict(id=secrets.token_hex(16), unified=True, released=released,
        attacks=attacks, eligible=eligible, results={}, guards={}, attack_results={})
    return bool(eligible)


def stages(data, key, skills):
    """Build native challenges at cast completion; no client-reported damage."""
    from arena_engine import effective_skill
    from arena_qte_live import challenge
    from arena_qte_combined import combine
    pending, fighters = data['_queue_wait'], roster(data)
    actor = fighters[key]['controller_id']
    out = []
    event = pending['attacks'].get(key)
    if event:
        target = fighters[event['target']]
        variant = effective_skill(pair(fighters[key], target), 'a', event['skill'], skills)
        stage = challenge('attack', _forecast_caster(fighters[key], event), target, variant, actor, skills=skills)
        from arena_combined_damage import target_counts, damage_factor
        factor = damage_factor(target_counts(_damage_group(data), skills).get(event['target'], 0))
        stage['damage_base'] = int(stage['damage_base'] * factor + .5)
        stage['incoming_factor'] = factor
        stage['unified_source'] = key
        out.append(stage)
    members = []
    for released in pending['released']:
        if key not in released['intent']['targets']:
            continue
        source, sid = released['fighter'], released['intent'].get('skill')
        if sid not in skills:
            continue
        skill = effective_skill(pair(source, fighters[key]), 'a', sid, skills)
        if not skill.hostile:continue
        exposed = (key in released.get('summon_targets', {}).values()
                   or summons.intercepted_own_brood(released['intent'], key))
        with summons.expose(fighters[key], exposed):
            stage = challenge('defense', _forecast_caster(source, pending['attacks'].get(released['source'])),
                              fighters[key], skill, actor, skills=skills)
        stage.update(encounter_enemy=released['source'], name=source.get('name', '')+' · '+skill.name)
        if source.get('guild_monster') in ('dragon','ancient') and skill.skill_id.startswith('guild_'):
            # These fixed monster moves use the reference shown when the cast
            # opens, not a fresh damage/critical roll after defense is played.
            stage['fixed_contact_reference'] = True
        members.append(stage)
    if members:
        incoming = combine(members, actor, fighters[key]['hp'])
        incoming['unified_target'] = key
        out.append(incoming)
    return out


def _forecast_caster(fighter, event):
    if not event or not event.get('reserved'):
        return fighter
    # The engine refunds the reservation just before resolving, then pays the
    # current skill cost once. Read-only projections need the same balance.
    resource = min(fighter['stats']['resource_max'], fighter['resource'] + event['reserved'])
    return dict(fighter, resource=resource)


def record_result(data, stage, result):
    pending = data['_queue_wait']
    if stage['kind'] == 'attack':
        pending['attack_results'][stage['unified_source']] = dict(attack=result['mask'], pattern_attack=result)
    else:
        guards = result['sources']
        for member in stage.get('members', []):
            guard=guards.get(member['encounter_enemy'])
            if guard is not None and member.get('fixed_contact_reference'):
                guard['contact_reference'] = (member['damage_base'], member.get('critical_base', False))
        pending['guards'][stage['unified_target']] = guards


def _settle(data, skills, rng):
    from arena_combined_damage import incoming_group
    with incoming_group(data, _damage_group(data), skills):
        return _settle_group(data, skills, rng)


def _damage_group(data):
    pending = data['_queue_wait']
    casts = list(pending['released'])
    sources = {cast['source'] for cast in casts}
    for key, event in pending['attacks'].items():
        if key not in sources:
            casts.append(dict(source=key, intent=dict(skill=event['skill'], targets=[event['target']])))
    return casts


def _settle_group(data, skills, rng):
    from arena_engine import resolve_skill, _tick, use_healing_potion
    q, fighters, pending = clock(data), roster(data), data['_queue_wait']
    brood = summons.units(data)
    completed = list(q['group'])
    nazarick_before = tuple(data.get('_cast_queue', {}).get('signature', [None, None]))
    for event in completed:
        key = event['actor']
        if summons.is_key(key):
            entry = summons.units(data).get(key)
            if entry and (attack := summons.action_skill(entry[2])) and (
                    target := _summon_target(fighters, cast_team(data), entry[0], event['target'])):
                ev = summons.strike(entry[2], fighters[target], rng)
                summons.credit_soul(entry[1], entry[2], ev)
                _log(data, key, target, ev['text'], skill=attack.skill_id, skill_name=attack.name,
                     damage=ev['damage'], damage_type=attack.damage_type, hit=ev['hit'], actor_name=entry[2]['name'])
            continue
        if key in _enemy_ids(data) and 'sides' not in data:
            continue
        f, target = fighters[key], fighters.get(event['target'])
        simultaneous_ko = ('sides' in data and f['hp'] <= 0 and
                           any(r['source'] == key and r['fighter']['hp'] > 0 for r in pending['released']))
        if f['hp'] > 0 or simultaneous_ko:
            f['resource'] = min(f['stats']['resource_max'], f['resource'] + event.get('reserved', 0))
        if (f['hp'] <= 0 and not simultaneous_ko) or not target or target['hp'] <= 0:
            _log(data, key, key, 'Подготовленное действие отменено: боец или цель повержены.')
            if key in data.get('players', {}):
                data['players'][key].update(selected=None, selected_target=None)
            continue
        if simultaneous_ko:f['hp'] = 1
        result = pending['attack_results'].get(key, {})
        if 'sides' in data:
            result = dict(result, **pending['guards'].get(event['target'], {}).get(key, {}))
            result['luck_evasion'] = not data.get('qte_modes', {}).get(str(target['controller_id']), False)
            result['luck_accuracy'] = not data.get('qte_modes', {}).get(str(f['controller_id']), False)
            if any(e['kind'] == 'stun' for e in f['effects']):
                _tick(f)
                _log(data, key, key, 'Ошеломление: каст сорван.', damage=0, hit=False)
            elif event['skill']=='guard_contract':
                from arena_slave_guards import resolve
                record_action(f,None)
                _tick(f)
                if f['hp']>0:
                    _log(data,key,event['target'],resolve(data,target,rng),skill='guard_contract',damage=0)
                    if data.get('finished'):break
            elif event['skill'] in ('defend', 'potion'):
                record_action(f, None)
                if event['skill'] == 'potion':
                    use_healing_potion(pair(f, target), 'a')
                _tick(f)
                dice=''
                if key=='a' and event['skill']=='defend' and not event.get('timeout') and target.get('aventurine'):
                    from arena_aventurine import settle_wager
                    dice=settle_wager(f,target,2,rng)
                _log(data, key, event['target'] if dice else key, dice or ('Пропуск хода.' if event.get('timeout') else 'Поддержка применена.'), damage=0, hit=False)
            else:
                state = pair(f, target)
                try:
                    with summons.expose(target, summons.intercepted_own_brood(event.get('intent', {}), event['target'])):
                        ev = resolve_skill(state, 'a', event['skill'], skills, rng, advance_turn=False, qte=result)
                except ValueError:
                    _tick(f)
                    ev = dict(text='Условия навыка изменились: каст сорван.', damage=0, hit=False)
                seq = max(data.get('event_seq', 0), data['log'][-1].get('seq', 0) if data['log'] else 0) + 1
                data['event_seq'] = seq
                ev.update(side=key, seq=seq, source=key, target=event['target'])
                ev['after'] = {k: dict(hp=v['hp'], resource=v['resource']) for k, v in fighters.items()}
                from arena_engine import battle_status_snapshot
                ev['status_after'] = battle_status_snapshot(data)
                ev['summons_after'] = deepcopy(summons.public(data))
                data['log'].append(ev)
                if not event.get('timeout'):data['had_player_action'] = True
            if simultaneous_ko:f['hp'] = 0
        else:
            p = data['players'][key]
            manual_before, misses_before = p['manual_turns'], p['missed']
            p['qte_result'] = result
            if data.get('kind') == 'encounter':
                from arena_action_queue import _player
                _player(data, key, skills, rng)
            else:
                from arena_boss_queue import _players
                restored_before = data.get('whaler_restored', {}).get(key, 0)
                _players(data, [key], skills, rng)
                if data.get('boss_id') == 'whaler':
                    data.setdefault('whaler_restored', {})[key] = restored_before + data.get('whaler_restored', {}).get(key, 0)
            p.update(selected=None, selected_target=None)
            p.pop('qte_result', None)
            if event.get('timeout'):
                p.update(manual_turns=manual_before, missed=misses_before)
        q['actions'] += 1
        if 'sides' in data:data['turn'] += 1
    if 'sides' not in data:
        if data.get('boss_id') == 'nazarick':
            from arena_nazarick import progress
            if progress(data):
                pending['released'] = []
        if data.get('kind') == 'encounter':
            from arena_action_queue import _land
        else:
            from arena_boss_queue import _land
        brood.update(summons.units(data))
        _land(data, pending['released'], pending['guards'], skills, rng)
    for owner, refund in summons.cleanup(data, brood):
        _log(data, owner, owner, f'Последняя служба: +{refund} энергии.')
    q['group'] = []
    data.pop('_queue_wait', None)
    living = roster(data)
    q['pending'] = [e for e in q['pending'] if living.get(e['actor'], {}).get('hp', 0) > 0]
    if _finish(data):
        return
    if data.get('nazarick_run_id') and data.get('kind')=='encounter':
        before=data.get('_cast_queue',{}).get('guardian_phases',{})
        changed={key for key,phase in before.items() if roster(data).get(key,{}).get('nzd_phase')!=phase}
        if changed:
            q['pending']=[e for e in q['pending'] if e['actor'] not in changed]
            from arena_encounters import set_intents
            set_intents(data,skills)
    for event in completed:
        _begin(data, event['actor'])
    if 'sides' not in data:
        reactive = None
        if data.get('boss_id') == 'whaler' and q.get('whaler_reaction_round') != data['round']:
            from arena_whaler import prepare_reaction
            if prepare_reaction(data, rng, data.get('_queue_stunned', False)):
                reactive = data.pop('whaler_reaction')
                q['whaler_reaction_round'] = data['round']
        # Boss-native rounds count boss actions, not quick player decisions.
        enemy_done = [e for e in completed if e['actor'] in _enemy_ids(data)]
        if enemy_done and (data.get('kind') == 'encounter' or any(e['actor'] == 'boss' for e in enemy_done)):
            data.pop('_queue_stunned', None)
            q['boss_actions'] = q.get('boss_actions', 0) + 1
            data['round'] += 1
            data['control_lock'] = max(0, data.get('control_lock', 0) - 1)
            if data.get('kind') == 'encounter':
                from arena_encounters import set_intents
                old = deepcopy(data['enemy_intents'])
                set_intents(data, skills)
                busy = {e['actor'] for e in q['pending']}
                for key in busy:
                    if key in old:data['enemy_intents'][key] = old[key]
            elif data.get('boss_id') == 'nazarick':
                from arena_nazarick import set_intent
                set_intent(data)
            else:
                from arena_raid_engine import set_intent
                set_intent(data)
        if data.get('_chaplain_rewound') or data.get('_chaplain_transitioned'):
            # A script may restore fighters, but never restore clock/tickets or
            # let a committed input be replayed into another action.
            data.pop('_chaplain_rewound', None)
            data.pop('_chaplain_transitioned', None)
            q['pending'] = [e for e in q['pending'] if e['actor'] in humans(data)]
        if data.get('boss_id') == 'nazarick' and nazarick_before != (data['nazarick']['stage'], data['nazarick']['phase']):
            stage_changed = nazarick_before[0] != data['nazarick']['stage']
            if stage_changed:q['boss_actions'] = 0
            retained = []
            for event in q['pending']:
                if event['actor'] in humans(data):
                    if not stage_changed:
                        retained.append(event)
                    else:
                        f = roster(data)[event['actor']]
                        f['resource'] = min(f['stats']['resource_max'], f['resource'] + event.get('reserved', 0))
                        data['players'][event['actor']].update(selected=None, selected_target=None)
            q['pending'] = retained
            from arena_nazarick import set_intent
            set_intent(data)
        if reactive and not data.get('finished'):
            target = reactive['target']
            r = dict(source='boss', fighter=deepcopy(data['boss']), reaction=True,
                     intent=dict(kind='reaction',skill='whaler_punishment',targets=[target]))
            data['_queue_wait'] = dict(id=secrets.token_hex(16),unified=True,released=[r],attacks={},
                eligible=[target] if data.get('qte_modes',{}).get(target) else [],results={},guards={},attack_results={})
        if data.get('nazarick', {}).get('blessing_offer'):
            q['pending'] = []
            return
        if q.get('boss_actions', 0) >= 100:
            data.update(finished=True, won=False, result='Предел 100 действий противника.')
    data['log'] = data['log'][-80:]
    data.pop('round_before', None)


def advance(data, skills, rng=None):
    rng = rng or random.SystemRandom()
    initialize(data, skills)
    for _ in range(256):
        if _finish(data) or data.get('nazarick', {}).get('blessing_offer'):
            return data
        pending = data.get('_queue_wait')
        if pending:
            if any(key not in pending['results'] for key in pending['eligible'] if key in humans(data)):
                return data
            _settle(data, skills, rng)
            if data.get('finished'):return data
            initialize(data, skills)
            if data.get('_queue_wait'):continue
        if ready(data):
            if 'sides' in data:data['active_side'] = ready(data)[0]
            return data
        if not clock(data)['pending']:
            return data
        if not _release_group(data, skills, rng):
            continue
        return data
    raise ValueError('Слишком много событий очереди без выбора игрока.')


def public(data, viewer):
    q, fighters = clock(data), roster(data)
    human_keys, enemy_keys = set(humans(data)), set(_enemy_ids(data))
    brood_owners = {k: owner for k, (owner, _, _) in summons.units(data).items()}
    entries = [dict(actor=e['actor'], at=round(e['end']-q['time'], 3),
                    started=round(e['start']-q['time'], 3), duration=e['duration'], resolving=resolving,
                    team='players' if brood_owners.get(e['actor'], e['actor']) in human_keys else 'enemies',
                    skill=e['skill'] if e['actor'] in enemy_keys or summons.is_key(e['actor']) or
                        fighters[e['actor']]['controller_id'] == viewer else None,
                    targets=e.get('intent', {}).get('targets', [e['target']]),
                    **{k: e['intent'][k] for k in ('interceptor', 'original_target') if k in e.get('intent', {})})
               for resolving, group in ((False, q['pending']), (True, q['group'])) for e in group if e['actor'] in fighters]
    return dict(version=3, colors={key: COLORS[i % len(COLORS)] for i, key in enumerate(fighters)}, entries=entries,
                time=0, absolute_time=q['time'], animate_from=min(0, q.get('previous_time', q['time'])-q['time']),
                horizon=max([5, *(e['at'] for e in entries)]),
                phase='defense' if data.get('_queue_wait') else 'choose', round=data.get('round', data.get('turn', 1)))


def forecast_skill(data, key, skill):
    team = cast_team(data)
    ends = [e['end'] for e in clock(data)['pending'] if key in e.get('intent', {}).get('targets', [e['target']])
            and team(e['actor']) != team(key)]
    return forecast(clock(data)['time'], duration(roster(data)[key], skill), min(ends) if ends else None, window=0)


def intercept(data, actor, source, skills):
    direct = 'sides' in data
    key = next((k for k in humans(data) if data['sides'][k]['controller_id'] == actor), None) if direct else str(actor)
    event = next((e for e in clock(data)['pending'] if e['actor'] == source), None)
    intent = (event or {}).get('intent', {})
    skill = skills.get(intent.get('skill'))
    if (key not in ready(data) or data.get('_queue_wait') or data.get('finished') or
        not event or source not in _enemy_ids(data) or not skill or not skill.hostile or
        intent.get('area') or len(intent.get('targets', [])) != 1):
        raise ValueError('Можно перехватить только незавершённую одиночную атаку до выбора своего навыка.')
    reservations = clock(data).setdefault('intercepts', {}) if direct else data['players'][key]
    ticket = key if direct else 'intercept_source'
    if intent.get('interceptor') == key:
        intent['targets'] = [intent.pop('original_target')]
        intent.pop('interceptor')
        reservations.pop(ticket, None)
    else:
        original = intent['targets'][0]
        brood = summons.units(data).get(original)
        friendly_brood = brood is not None and cast_team(data)(brood[0]) == cast_team(data)(key)
        if (original == key or not (friendly_brood or not direct and original in ready(data))
                or reservations.get(ticket) or intent.get('interceptor')):
            raise ValueError('Можно прикрыть живого отпрыска или союзника, который ещё не выбрал действие.')
        fighter = data['sides'][key] if direct else data['players'][key]['fighter']
        if fighter['resource'] < 8:raise ValueError('Нужно 8 энергии.')
        intent.update(original_target=original, interceptor=key, targets=[key])
        reservations[ticket] = source
    event['target'] = intent['targets'][0]
    if not direct:
        public_intent = (data.get('enemy_intents') or {'boss': data['intent']})[source]
        visible = deepcopy(intent)
        for flag in ('interceptor', 'original_target'):
            public_intent.pop(flag, None)
        public_intent.update(visible)
