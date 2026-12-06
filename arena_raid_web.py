"""Public raid snapshots; actions remain private until the round is resolved."""

from dataclasses import asdict
import json
import time

from arena_engine import effective_stat, effective_skill, skill_restriction
from arena_evolution import evolution_info
from arena_rpg_descriptions import skill_description as rpg_skill_description
from arena_archclasses import archclass_view, class_title
from arena_progression import choice_avatar
from arena_mastery import view as mastery_view
from arena_raid_engine import BOSSES, BOSS_SKILLS, pair_state, raid_boss_sprite
from arena_mirror_effects import gift_cost
from arena_pets import pet_cost
from arena_encounters import MOBS
from arena_casino import public_state as casino_public_state
from arena_action_queue import cast_time
from arena_identity import arena_identity
from arena_cosmetics import public_hat_art
from arena_winter_store import RAID_ID as WINTER_RAID_ID


async def raid_view(db, row, actor):
    classes, skills = await db.get_fighter_catalog()
    if row.get('boss_id') == 'encounter':
        from arena_rp import rp_skills
        skills = rp_skills(skills)
    data = json.loads(row["data_json"]) if row["data_json"] else None
    config = json.loads(row['encounter_json']) if row.get('encounter_json') else None
    seasonal = config.get('winter') if config and row.get('boss_id')==WINTER_RAID_ID else None
    boss_info = BOSSES.get(row.get("boss_id", "iron"), BOSSES["iron"])
    nazarick = bool(data and row.get('boss_id') == 'nazarick')
    users = {}

    async def chat_user(user):
        if user not in users:
            users[user] = await db.get_user(row['chat_id'], user)
        return users[user]

    async def decorate(side, fighter, boss=False, character_slot=1, mob=False):
        mob_info = MOBS.get(side.get('mob_id')) if mob else None
        cls = classes.get(side["class_id"], classes["ragamuffin"])
        user = await chat_user(fighter) if fighter else None
        side.update(
            name=(
                side['name'] if mob or side.get('rp_sandbox') else boss_info["name"]
                if boss
                else user["display_name"] if user else str(fighter)
            ),
            class_name=mob_info['role'] if mob_info else class_title(side, cls.name) if side.get('rp_sandbox') else 'Рейдовый босс' if boss else class_title(side, cls.name),
            class_avatar_url=choice_avatar(
                side["class_id"], side.get("archclass_id", ""), 20 if side.get('level', 0) >= 20 and side.get('archclass_stage', 20) >= 20 else 10
            ),
            sprite=side["class_id"],
            resource_name=cls.resource_name,
            class_rarity=cls.rarity,
            archclass=archclass_view(side),
            mastery=mastery_view(side),
            effective_stats={k: effective_stat(side, k) for k in side["stats"]},
        )
        side["accuracy_bonus"] = sum(
            e.get("value", 0) for e in side["effects"] if e["kind"] == "accuracy_flat"
        )
        boosts = [
            e.get("value", 0) for e in side["effects"] if e["kind"] == "damage_pct"
        ]
        side["damage_bonus"] = (
            max(0.1, 1 + sum(v for v in boosts if v >= 0))
            * max(0.1, 1 + sum(v for v in boosts if v < 0))
            * side.get("raid_damage_multiplier", 1)
            - 1
        )
        if not boss and not side.get('rp_sandbox'):
            side.update(await db.arena_character_sprite_info(fighter,character_slot,hat_art=public_hat_art(side)))
        elif boss_info.get("sprite"):
            side["class_avatar_url"] = raid_boss_sprite(row.get('boss_id', 'iron'), data.get('phase', 1))
        if nazarick and boss:
            from arena_nazarick import sprite, identity
            who, phase = identity(data)
            side['name'] = side.get('name') if mob else data['boss']['name']
            side['class_avatar_url'] = sprite(who, phase) if not side.get('nz_sprite') else sprite(side['nz_sprite'])
            from arena_ainz_phases import enabled as six_ainz,presentation as ainz_view
            if not side.get('nz_sprite') and six_ainz(data):
                view=ainz_view(data)
                side.update(class_avatar_url=view['sprite'],class_name=view['phase_name'],class_rarity='legendary')
            side['sprite_flip'] = False
        if mob_info:
            side['class_avatar_url'] = mob_info['sprite']
        if data.get('kingdom_id') and side.get('kingdom_npc'):
            side.update(class_avatar_url=choice_avatar('ragamuffin'),class_name=side['kingdom_npc'])
        if boss and boss_info.get("ally_sprite"):
            side["resource_name"] = "Заряд инатора"
        if boss and row.get('boss_id')=='mimic':
            side.update(sprite_url=raid_boss_sprite('mimic',data.get('phase',1)),sprite_flip=False,
                pixel_art=False,class_rarity='legendary',class_name='Голодное отражение',resource_name='Энергия отражения')
        side["skill_details"] = []
        target = (
            data["boss"]
            if not boss
            else next(iter(data["players"].values()))["fighter"]
        )
        catalog = skills if side.get('rp_sandbox') else BOSS_SKILLS if boss else skills
        if side.get('rp_sandbox'):
            from arena_rp import appearance
            side.update(appearance(side))
        if seasonal and side.get('winter_unit'):
            unit=side['winter_unit']
            variant=unit if unit!='boss' or side['winter_phase']==1 else 'boss-'+str(side['winter_phase'])
            art='/static/assets/winter-v2/'+variant+'.webp'
            side.update(class_avatar_url=art,sprite_url=art,sprite_flip=False,rp_flip=False,
                        class_name=side['winter_role'],class_rarity='legendary' if unit=='boss' else 'uncommon')
        if side.get('guild_sprite'):
            from arena_guild_rules import MONSTERS
            side.update(class_avatar_url=side['guild_sprite'],sprite_url=side['guild_sprite'],pixel_art=False,
                class_name='Хищник сокровищницы' if side['guild_monster']=='chest_mimic' else MONSTERS[side['guild_monster']]['role'])
        if side.get('nzd_guardian'):
            from arena_nazarick_dungeon_rules import GUARDIANS,sprite
            who=side['nzd_guardian']
            side.update(class_avatar_url=sprite(who,side.get('nzd_phase',1)),sprite_url=sprite(who,side.get('nzd_phase',1)),
                sprite_flip=False,rp_flip=False,pixel_art=False,class_name=GUARDIANS[who][1])
        if data.get('nazarick_run_id') and boss:
            side['class_rarity']='epic' if side.get('nzd_guardian') in ('yuri','narberal','lupusregina','solution','entoma','cz') else 'legendary'
        if data.get('nazarick_run_id') and boss:
            from arena_rp import rp_skills
            catalog=rp_skills(skills)
        pair = pair_state(side, target)
        from arena_rpg import prayer_actions
        ids = list(dict.fromkeys(list(side["loadout"]) + prayer_actions(side)))
        if (
            not boss
            and "bum_punch" not in ids
            and not any(
                pet_cost(side, effective_skill(pair, "a", sid, catalog), gift_cost(side, effective_skill(pair, "a", sid, catalog)))
                <= side["resource"]
                and not side["cooldowns"].get(sid, 0)
                and not skill_restriction(side, catalog[sid])
                for sid in ids
                if sid in catalog
            )
        ):
            ids.append("bum_punch")
        for sid in ids:
            if sid not in catalog:
                continue
            variant = effective_skill(pair, "a", sid, catalog)
            from arena_casino_chance import roulette_reason
            roulette_block=roulette_reason(db,'raid',row['token'],side.get('controller_id')) if sid=='casino_all_in' and not side.get('rp_sandbox') else ''
            info = evolution_info(
                catalog[sid], side["class_id"], side, target, side.get("own_turns", 0)
            )
            if info:
                info["active"] = info.get('final_ready',variant is not catalog[sid])
                if info["active"]:
                    info.update(
                        name=variant.name, cost=variant.cost, power=variant.power
                    )
            side["skill_details"].append(
                dict(
                    asdict(variant),
                    description=rpg_skill_description(variant,side),
                    cost=pet_cost(side, variant, gift_cost(side, variant)),
                    cast_time=cast_time(side, variant, legacy=data.get('unified_version') != 3),
                    **({'queue_forecast': __import__('arena_unified_queue').forecast_skill(data,
                       next((k for k,p in data['players'].items() if p['fighter'] is side), ''), variant)}
                       if data.get('unified_version') == 3 and not boss else {}),
                    evolution=info,
                    unavailable_reason=('Посмертную печать нельзя атаковать — переживи испытание.' if not boss and variant.hostile and target.get('nzd_ritual') and not target.get('nzd_ritual_complete') else roulette_block or skill_restriction(side, variant)),
                )
            )

    participants = []
    for p in row["participants"]:
        user = await db.get_user(row["chat_id"], p["actor_id"])
        fighter = await db.get_user(row["chat_id"], p["fighter_id"])
        rp_template = None
        if row.get('boss_id') == 'encounter' and not json.loads(row.get('encounter_json') or '{}').get('protection'):
            async with db._lock:
                selected = db.connection.execute('SELECT template_id FROM arena_rp_selections WHERE token=? AND actor_id=?', (row['token'], p['actor_id'])).fetchone()
                if selected:
                    try:
                        rp_template = db._rp_template_locked(p['actor_id'], selected['template_id'])
                    except ValueError:
                        rp_template = dict(id=selected['template_id'], definition=dict(name='Удалённый RP-шаблон'))
        participants.append(
            dict(
                actor_id=p["actor_id"],
                fighter_id=p["fighter_id"],
                personal=bool(p["personal"]),
                rp_template=rp_template['id'] if rp_template else None,
                name=user["display_name"] if user else str(p["actor_id"]),
                fighter_name=(
                    rp_template['definition']['name'] if rp_template else fighter["display_name"] if fighter else str(p["fighter_id"])
                ),
            )
        )
    if data:
        if data.get('unified_version') == 3:
            from arena_summons import public as summons_view
            data['summons'] = summons_view(data)
        if data.get('action_queue_version'):
            from arena_action_queue import public_queue
            data['action_queue'] = public_queue(data, {**BOSS_SKILLS, **skills}, actor)
        # Never expose released attacker snapshots, input proofs or private plans.
        data.pop('_queue_wait', None)
        data.pop('_cast_queue', None)
        data.pop('_queue_stunned', None)
        data.pop('_pending_boss_stun', None)
        data.pop('_last_cast_timeline', None)
        # Authoritative full combat checkpoints are private and can be large.
        data.pop('_chaplain_snapshot', None)
        data.pop('_chaplain_results', None)
        data.pop('_chaplain_previous', None)
        if data.get('kind') == 'encounter':
            for enemy in data['enemies'].values():
                await decorate(enemy, 0, True, mob=True)
            data['boss'] = next(iter(data['enemies'].values()))
            if data.get('nazarick_run_id'):
                from arena_nazarick_dungeon_rules import view
                data['nazarick_view']=view(data)
        elif nazarick:
            from arena_nazarick import presentation
            for enemy in data['enemies'].values():
                await decorate(enemy, 0, True, mob=enemy.get('nz_sprite') is not None)
            data['boss'] = data['enemies']['boss']
            data['nazarick_view'] = presentation(data)
            data['nazarick'].pop('initial_players', None)
        else:
            await decorate(data['boss'], 0, True)
        if row.get('boss_id')=='mimic':
            from arena_mimic import presentation
            data['mimic_view']=presentation(data)
            # Public UI gets named memory slots, not the reusable server payload.
            data.pop('mimic',None)
            data['boss'].pop('_mimic_skills',None)
            data.get('intent',{}).pop('copies',None)
        if data.get('nazarick_run_id') and data.get('nazarick_view'):
            from arena_nazarick_dungeon_rules import ROOMS
            data['nazarick_view'].update(stage=ROOMS[data['nazarick_room']]['floor'],stage_count=10)
        team=len(data['players'])>1
        looks=await db.arena_combat_cosmetics({actor_id for p in data['players'].values()
            for actor_id in (p['fighter_id'],p['actor_id'] if team else None) if not p['fighter'].get('rp_sandbox')})
        for key, player in data["players"].items():
            player.pop('qte_result',None)
            await decorate(player["fighter"], player["fighter_id"],character_slot=player.get('character_slot',1))
            if not player['fighter'].get('rp_sandbox') and (prop := looks.get(player['fighter_id'],{}).get('prop')):
                player['fighter']['scene_prop']=prop
            if team:
                controller = player['actor_id']
                identity = arena_identity(controller, await chat_user(controller), 'raid', row['token'])
                if identity:
                    if str(actor) not in data['players']:
                        identity.pop('photo')
                    elif frame := looks.get(controller,{}).get('frame'):
                        identity['frame'] = frame
                    player['fighter']['identity'] = identity
            if data.get('unified_version') == 3:
                player['fighter']['show_brood_unit'] = True
            player['fighter'].pop('plagiarism_memory',None)
            player["ready"] = player["selected"] is not None
            if data.get('unified_version') == 3:
                from arena_unified_queue import ready, choice
                player['ready'] = key not in ready(data)
                if player['actor_id'] == actor and not player['ready']:
                    player['choice_id'] = choice(data, key)
            # Other players see only readiness, not the selected ability.
            if player["actor_id"] != actor:
                player["selected"] = None
                player.pop('selected_target', None)
        data.pop('_unified', None)
    choices = []
    if row["status"] == "lobby":
        choices.append(
            dict(fighter_id=actor, personal=True, name="Мой личный персонаж")
        )
        if row.get('boss_id') == 'encounter' and not json.loads(row.get('encounter_json') or '{}').get('protection'):
            for template in await db.arena_rp_templates(actor):
                if template['kind'] == 'character':
                    choices.append(dict(fighter_id=actor, personal=True, rp_template=template['id'],
                                        name='🎭 ' + template['definition']['name'] + ' · Lv.' + str(template['definition']['level'])))
    master = await db.get_user(row['chat_id'], row['creator_id']) if config else None
    guild_biome=''
    guild_boss_encounter=False
    from arena_guild_scenery import background_view
    guild_scenery=background_view(data.get('guild_scenery')) if data and data.get('guild_run_id') else None
    if data and data.get('guild_run_id'):
        async with db._lock:
            guild_data=db._guild_row_locked(data['guild_run_id'])['data']
            guild_biome=guild_data['contract']['biome']
            node=next((n for n in guild_data['nodes'] if n['id']==data.get('guild_node')),None)
            # Legacy encounter enemies use is_boss for combat rules, not visual
            # identity. Distinguish a final boss room from an ordinary hunt.
            guild_boss_encounter=bool(data.get('guild_boss_room',node and node['kind']=='boss' and guild_data['contract']['kind']!='hunt'))
    from arena_winter_combat import BOSS as WINTER_BOSS
    return dict(
        token=row["token"],
        chat_id=row["chat_id"],
        creator_id=row["creator_id"],
        kind='encounter' if config else 'raid',
        rp_menu=bool(config and config.get('rp')),
        master_name=master['display_name'] if master else str(row['creator_id']),
        is_master=bool(config and not seasonal and not config.get('guild') and not config.get('kingdom') and not config.get('protection') and not config.get('nazarick_dungeon') and actor == row['creator_id']),
        winter_event=bool(seasonal),
        winter_hard=bool(seasonal and seasonal['kind']=='hard_boss'),
        nazarick_run_id=data.get('nazarick_run_id') if data else None,
        enterprise_defense=bool(config and config.get('protection')),
        kingdom_id=data.get('kingdom_id') if data else None,
        guild_run_id=data.get('guild_run_id') if data else None,
        guild_biome=guild_biome,
        guild_scenery=guild_scenery,
        guild_boss_encounter=guild_boss_encounter or bool(seasonal and seasonal['kind'] in ('boss','hard_boss')),
        encounter_roster=([dict(id=mob, name=MOBS[mob]['name']) if isinstance(mob, str) else dict(id=mob['id'], name=mob['name']) for mob in config.get('roster',())] if config else []),
        rewards_enabled=bool(seasonal) or not bool(config),
        actor_id=actor,
        qte=await db.arena_qte_view('raid',row['token'],actor),
        qte_watch=await db.arena_qte_watchables('raid',row['token'],actor),
        status=row["status"],
        revision=row["revision"],
        deadline=row["deadline"],
        server_time=int(time.time()),
        boss_name=(WINTER_BOSS if seasonal['kind'] in ('boss','hard_boss') else 'Охота на мандарины') if seasonal else data['nazarick_view']['title'] if data and data.get('nazarick_run_id') else data['boss']['name'] if nazarick else boss_info["name"],
        boss_id=row.get("boss_id", "iron"),
        silent=bool(row.get("silent", False)),
        recommended_level=boss_info.get("recommended_level", 1),
        fixed_level=boss_info.get('fixed_level'),
        min_level=boss_info.get('min_level', 1),
        encounter_rules=('С 20 уровня. 600/900/1200 HP на 1/2/3 бойцов, обе защиты 0, уклонение 5%. '
                         'Кара — по восстановившему больше всех, один раз за раунд; пассивные 8% не учитываются. '
                         'На последней четверти HP: восстановите 30 энергии на живого участника за раунд, добейте босса или защищайтесь от Гнили.'
                         if row.get('boss_id')=='whaler' else
                         'Без ограничения по уровню; рекомендуется 20+. Обычный откат — отдельное объявленное действие раз в 5–7 раундов. '
                         'Закрепление тратит действие, действует три раунда и сохраняет выбранный результат. '
                         'Восстановление на 30% HP возвращает только здоровье босса, не состояние игроков. '
                         'Помеченный навык отнимает ещё 10% максимального HP, но не убивает. Предел — 100 реальных раундов.'
                         if row.get('boss_id')=='chaplain' else
                         'Три слота памяти, 2/3/4 украденные пассивки на три действия. Повтор приёма усиливает его копию. '
                         'На 70% HP появляются сшитые атаки, на 35% закрепляется самый опасный текущий отпечаток. '
                         'Копии оплачивают энергию и перезарядки; подготовленная ульта имеет одну активацию.'
                         if row.get('boss_id')=='mimic' else ''),
        difficulty=boss_info.get('difficulty', ''),
        phase_count=data.get('phase_count',2) if nazarick and data else boss_info.get('phase_count', 2),
        boss_sprites=dict(boss_info.get('phase_sprites', {})),
        ally_sprite=boss_info.get("ally_sprite", ""),
        loot_name=(
            skills[boss_info["loot_skill"]].name if boss_info.get("loot_skill") else ""
        ),
        participants=participants,
        choices=choices,
        reward_status=dict(disabled=True) if config else (await db.arena_raid_reward_status(actor))[row.get('boss_id', 'iron')],
        data=casino_public_state(data),
    )
