"""Saved raid lobbies, exclusive fighter reservations and atomic round rewards."""

import json
import random
import secrets
import time
from datetime import datetime, timedelta, timezone

from arena_engine import BUILTIN_PASSIVES, BUILTIN_SKILLS, validate_skill
from arena_raid_engine import (
    RAID_SIZE,
    RAID_ROUND_SECONDS,
    BOSSES,
    AVAILABLE_BOSSES,
    create_raid_state,
    alive_players,
    pair_state,
    resolve_round,
    finish_if_needed,
)
from arena_archprogress import skill_branch
from arena_relics import RELIC_IDS,DUNGEON_RELIC_IDS,TICKET_ID,TICKET_NAME
import arena_winter_store as winter_store

RAID_LOBBY_SECONDS = 600
RAID_REWARD_COOLDOWN = 3600
RAID_TRACTATE_DROP_CHANCE = 0.70
MSK = timezone(timedelta(hours=3))


def raid_day(timestamp=None):
    return datetime.fromtimestamp(time.time() if timestamp is None else timestamp, MSK).date().isoformat()


def raid_reward_now():
    return int(time.time())


class RaidMixin:
    def _connect_raids(self):
        winter_store.connect(self)
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS arena_raids (
                token TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, creator_id INTEGER NOT NULL,
                message_id INTEGER, status TEXT NOT NULL DEFAULT 'lobby',
                revision INTEGER NOT NULL DEFAULT 0, round INTEGER NOT NULL DEFAULT 0,
                data_json TEXT, created_at INTEGER NOT NULL, deadline INTEGER NOT NULL,
                finished_at INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_raids_deadline ON arena_raids(status,deadline);
            CREATE TABLE IF NOT EXISTS arena_raid_players (
                token TEXT NOT NULL REFERENCES arena_raids(token), actor_id INTEGER NOT NULL,
                fighter_id INTEGER NOT NULL, personal INTEGER NOT NULL,
                slave_owner INTEGER NOT NULL,
                PRIMARY KEY(token,actor_id), UNIQUE(token,fighter_id)
            );
            CREATE INDEX IF NOT EXISTS idx_raid_players_user ON arena_raid_players(actor_id,fighter_id);
            CREATE TABLE IF NOT EXISTS arena_raid_loot_pity (
                chat_id INTEGER NOT NULL, actor_id INTEGER NOT NULL, boss_id TEXT NOT NULL,
                misses INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(chat_id,actor_id,boss_id)
            );
            CREATE TABLE IF NOT EXISTS arena_raid_daily_claims (
                actor_id INTEGER NOT NULL, boss_id TEXT NOT NULL, day TEXT NOT NULL,
                raid_token TEXT NOT NULL,
                PRIMARY KEY(actor_id,boss_id,day)
            );
            CREATE TABLE IF NOT EXISTS arena_raid_global_pity (
                actor_id INTEGER NOT NULL, boss_id TEXT NOT NULL, misses INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(actor_id,boss_id)
            );
            CREATE TABLE IF NOT EXISTS arena_raid_migrations(name TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS arena_raid_reward_cooldowns (
                actor_id INTEGER NOT NULL, boss_id TEXT NOT NULL,
                claimed_at INTEGER NOT NULL, raid_token TEXT NOT NULL,
                PRIMARY KEY(actor_id,boss_id)
            );
        """)
        columns = {
            r["name"] for r in self.connection.execute("PRAGMA table_info(arena_raids)")
        }
        if "boss_id" not in columns:
            self.connection.execute(
                "ALTER TABLE arena_raids ADD COLUMN boss_id TEXT NOT NULL DEFAULT 'iron'"
            )
        if "silent" not in columns:
            self.connection.execute(
                "ALTER TABLE arena_raids ADD COLUMN silent INTEGER NOT NULL DEFAULT 0"
            )
        if 'encounter_json' not in columns:
            self.connection.execute('ALTER TABLE arena_raids ADD COLUMN encounter_json TEXT')
        if not self.connection.execute(
            "SELECT 1 FROM arena_raid_migrations WHERE name='daily_rewards_v1'"
        ).fetchone():
            # Preserve existing guarantees without summing unrelated chat counters.
            self.connection.execute("""INSERT OR IGNORE INTO arena_raid_global_pity
                SELECT actor_id,boss_id,MIN(4,MAX(misses)) FROM arena_raid_loot_pity
                GROUP BY actor_id,boss_id""")
            # Old victories already paid full rewards. Updating/restarting must
            # not give the same account another full reward on that day.
            today = datetime.fromtimestamp(time.time(), MSK).date()
            starts = int(datetime.combine(today, datetime.min.time(), tzinfo=MSK).timestamp())
            for row in self.connection.execute(
                """SELECT token,boss_id,finished_at,data_json FROM arena_raids
                WHERE status='finished' AND finished_at>=? AND finished_at<? AND data_json IS NOT NULL""",
                (starts, starts + 86400),
            ):
                saved = json.loads(row["data_json"])
                if not saved.get("won"):
                    continue
                players = saved.get("players", {})
                for key in saved.get("rewards", {}):
                    actor = int(players.get(key, {}).get("actor_id", key))
                    self.connection.execute(
                        "INSERT OR IGNORE INTO arena_raid_daily_claims VALUES(?,?,?,?)",
                        (actor, row["boss_id"], raid_day(row["finished_at"]), row["token"]),
                    )
            self.connection.execute("INSERT INTO arena_raid_migrations VALUES('daily_rewards_v1')")
        self.connection.commit()
        if not self.connection.execute("SELECT 1 FROM arena_raid_migrations WHERE name='hourly_rewards_v1'").fetchone():
            # Only paid full rewards start the new cooldown. Recent repeat wins
            # must not prolong it; preserve the old claims as historical data.
            with self.connection:
                for row in self.connection.execute('''SELECT token,boss_id,finished_at,data_json FROM arena_raids
                    WHERE status='finished' AND finished_at>? AND data_json IS NOT NULL ORDER BY finished_at''',
                    (raid_reward_now() - RAID_REWARD_COOLDOWN,)).fetchall():
                    saved = json.loads(row['data_json'])
                    if not saved.get('won'):
                        continue
                    for key, reward in saved.get('rewards', {}).items():
                        if reward.get('full_reward') is False:
                            continue
                        actor = int(saved.get('players', {}).get(key, {}).get('actor_id', key))
                        self.connection.execute('''INSERT INTO arena_raid_reward_cooldowns VALUES(?,?,?,?)
                            ON CONFLICT(actor_id,boss_id) DO UPDATE SET claimed_at=excluded.claimed_at,raid_token=excluded.raid_token
                            WHERE excluded.claimed_at>arena_raid_reward_cooldowns.claimed_at''',
                            (actor, row['boss_id'], row['finished_at'], row['token']))
                self.connection.execute("INSERT INTO arena_raid_migrations VALUES('hourly_rewards_v1')")
        if not self.connection.execute("SELECT 1 FROM arena_raid_migrations WHERE name='loot_reward_cooldowns_v1'").fetchone():
            # A previous full payout without a tractate must not block the new
            # policy. Remove only claims whose saved result explicitly has no
            # loot; unknown/missing historical results are left untouched.
            with self.connection:
                claims=self.connection.execute('''SELECT c.actor_id,c.boss_id,c.raid_token,r.data_json
                    FROM arena_raid_reward_cooldowns c JOIN arena_raids r ON r.token=c.raid_token''').fetchall()
                for claim in claims:
                    try:
                        saved=json.loads(claim['data_json'])
                        reward=saved.get('rewards',{}).get(str(claim['actor_id']),{})
                    except (TypeError,ValueError,AttributeError):
                        continue
                    if isinstance(reward,dict) and 'loot' in reward and not reward['loot']:
                        self.connection.execute('''DELETE FROM arena_raid_reward_cooldowns
                            WHERE actor_id=? AND boss_id=? AND raid_token=?''',
                            (claim['actor_id'],claim['boss_id'],claim['raid_token']))
                self.connection.execute("INSERT INTO arena_raid_migrations VALUES('loot_reward_cooldowns_v1')")

    async def arena_raid_reward_status(self, actor):
        async with self._lock:
            now = raid_reward_now()
            result = {}
            for boss in BOSSES:
                row = self.connection.execute('SELECT claimed_at FROM arena_raid_reward_cooldowns WHERE actor_id=? AND boss_id=?',
                                              (actor, boss)).fetchone()
                available_at = row['claimed_at'] + RAID_REWARD_COOLDOWN if row else 0
                remaining = max(0, available_at - now)
                result[boss] = dict(full_reward=remaining == 0, resets_at=available_at,
                                    cooldown_remaining=remaining, cooldown_seconds=RAID_REWARD_COOLDOWN)
            return result

    def _raid_row_locked(self, token, *, participants=True):
        raw = self.connection.execute(
            "SELECT * FROM arena_raids WHERE token=?", (token,)
        ).fetchone()
        if not raw:
            raise ValueError("Рейд не найден.")
        row = dict(raw)
        if participants:
            row["participants"] = [
                dict(p)
                for p in self.connection.execute(
                    "SELECT * FROM arena_raid_players WHERE token=? ORDER BY actor_id",
                    (token,),
                ).fetchall()
            ]
        return row

    def _raid_busy_locked(self, chat, user, exclude="", active_only=False):
        rows=self.connection.execute(
                """SELECT r.status,r.data_json,p.actor_id FROM arena_raids r JOIN arena_raid_players p ON p.token=r.token
               WHERE r.token<>? AND r.status IN ('lobby','active')
               AND (?=0 OR r.status='active') AND (p.actor_id=? OR p.fighter_id=?)""",
                (exclude, int(active_only), user, user),
            ).fetchall()
        for row in rows:
            if row['status']=='lobby':return True
            player=json.loads(row['data_json'])['players'].get(str(row['actor_id']))
            if player and not player.get('withdrawn'):return True
        return False

    def _raid_validate_fighter_locked(self, chat, actor, fighter, personal, token):
        if not personal or fighter != actor:
            raise ValueError('Рейды доступны только личным персонажам.')
        if personal and fighter != actor:
            raise ValueError("Личный персонаж может быть только своим.")
        owner = actor
        if not personal:
            if actor == fighter:
                raw = self.connection.execute(
                    "SELECT owner_id FROM ownership WHERE chat_id=? AND slave_id=?",
                    (chat, actor),
                ).fetchone()
                if not raw:
                    raise ValueError("Вы не состоите в рабстве.")
                owner = int(raw["owner_id"])
            self._arena_require_combat_locked(chat, owner, fighter)
        for user in {actor, fighter}:
            if self._arena_busy_locked(chat, user, raid_exclude=token):
                raise ValueError(
                    "Этот участник или боец уже занят боем, рейдом или забегом."
                )
        return owner

    def _raid_save_locked(self, row, data, status=None):
        if data.get('unified_version') == 3 and not data.get('finished'):
            from arena_unified_queue import initialize
            from arena_unified_store import catalog
            initialize(data, catalog(self))
        status = status or row["status"]
        self.connection.execute(
            """UPDATE arena_raids SET data_json=?,status=?,round=?,deadline=?,
               revision=revision+1,finished_at=? WHERE token=?""",
            (
                json.dumps(data, ensure_ascii=False),
                status,
                data.get("round", row["round"]),
                (
                    int(time.time()) + RAID_ROUND_SECONDS
                    if status == "active"
                    else row["deadline"]
                ),
                int(time.time()) if status in {"finished", "cancelled"} else None,
                row["token"],
            ),
        )

    def _raid_finish_locked(self, row, data):
        # The raid and all grants are saved in the caller's transaction. Replays
        # cannot reach this method once status is finished.
        if (
            row["status"] != "active"
            or self._raid_row_locked(row["token"])["status"] != "active"
        ):
            raise ValueError("Рейд уже закрыт.")
        if row.get('boss_id') == winter_store.RAID_ID:
            winter_store.finish(self,row,data)
            self._raid_save_locked(row,data,'finished')
            return
        if data.get('guild_run_id'):
            self._guild_battle_finished_locked(row,data)
        if data.get('kingdom_id'):
            self._kingdom_battle_finished_locked(row,data)
        if data.get('city_invasion'):
            from arena_city_invasions import finish
            finish(self,row,data)
        if data.get('protection_event'):
            self._protection_battle_finished_locked(row,data)
        if data.get('nazarick_run_id'):
            self._nazarick_dungeon_battle_finished_locked(row,data)
        if data["won"] and not data.get('nazarick_run_id') and row.get('boss_id') != 'encounter' and data.get('kind') != 'encounter':
            rng = random.SystemRandom()
            now = raid_reward_now()
            day = raid_day(now)
            eligible = [(key, p) for key, p in data['players'].items()
                        if not p['withdrawn'] and not p['reward_blocked'] and p['manual_turns'] >= 2
                        and self._raid_player_valid_locked(row, p)]
            cult_party = tuple(p['actor_id'] for _, p in eligible)
            pool = [
                ("skill", s.skill_id, s.rarity, s.name)
                for s in BUILTIN_SKILLS.values()
                if s.class_id != "ragamuffin"
                and not skill_branch(s)
                and "raid_loot" not in s.tags
            ]
            pool += [
                ("passive", p.skill_id, p.rarity, p.name)
                for p in BUILTIN_PASSIVES.values()
                if p.skill_id not in DUNGEON_RELIC_IDS
            ]
            for key, player in eligible:
                table = "personal_profiles" if player["personal"] else "slave_profiles"
                chat, fighter = row["chat_id"], player["fighter_id"]
                boss_id = row.get("boss_id", "iron")
                # Reserve eligibility and settle everything atomically. A failed
                # loot roll releases this claim before the transaction commits.
                full_reward = bool(self.connection.execute(
                    '''INSERT INTO arena_raid_reward_cooldowns VALUES(?,?,?,?)
                    ON CONFLICT(actor_id,boss_id) DO UPDATE SET claimed_at=excluded.claimed_at,raid_token=excluded.raid_token
                    WHERE arena_raid_reward_cooldowns.claimed_at<=?''',
                    (player["actor_id"], boss_id, now, row["token"], now - RAID_REWARD_COOLDOWN),
                ).rowcount)
                claimed_at = self.connection.execute('SELECT claimed_at FROM arena_raid_reward_cooldowns WHERE actor_id=? AND boss_id=?',
                    (player['actor_id'], boss_id)).fetchone()['claimed_at']
                level = int(data["boss"]["level"])
                base_xp, francs = 10 + 4 * level, 40 + 3 * level
                if not full_reward:
                    base_xp, francs = base_xp // 5, francs // 5
                before = self._arena_profile_locked(chat, fighter, player["personal"])[
                    "xp"
                ]
                self._grant_profile_xp_locked(
                    table, chat, fighter, base_xp, battle=True
                )
                xp = (
                    self._arena_profile_locked(chat, fighter, player["personal"])["xp"]
                    - before
                )
                self._add_francs_locked(chat, player["actor_id"], francs)
                loot = ""
                class_ticket=False
                loot_skill = BOSSES.get(boss_id, {}).get("loot_skill")
                if full_reward and boss_id=='nazarick':
                    relic=BUILTIN_PASSIVES[rng.choice(RELIC_IDS)]
                    loot=relic.name
                    self._arena_add_item_locked(chat,player['actor_id'],'passive',relic.skill_id,relic.rarity)
                    class_ticket=not data.get('nazarick',{}).get('ticket_forfeited',False) and rng.random()<.70
                    if class_ticket:self._arena_add_item_locked(chat,player['actor_id'],'class_ticket',TICKET_ID,'legendary')
                elif full_reward and loot_skill:
                    pity = self.connection.execute(
                        "SELECT misses FROM arena_raid_global_pity WHERE actor_id=? AND boss_id=?",
                        (player["actor_id"], boss_id),
                    ).fetchone()
                    misses = pity["misses"] if pity else 0
                    dropped = misses >= 4 or rng.random() < RAID_TRACTATE_DROP_CHANCE
                    self.connection.execute(
                        """INSERT INTO arena_raid_global_pity VALUES(?,?,?)
                        ON CONFLICT(actor_id,boss_id) DO UPDATE SET misses=excluded.misses""",
                        (
                            player["actor_id"],
                            boss_id,
                            0 if dropped else misses + 1,
                        ),
                    )
                    if dropped:
                        tractate = BUILTIN_SKILLS[loot_skill]
                        loot = tractate.name
                        self._arena_add_item_locked(
                            chat,
                            player["actor_id"],
                            "skill",
                            tractate.skill_id,
                            tractate.rarity,
                        )
                elif full_reward and pool and rng.random() < RAID_TRACTATE_DROP_CHANCE:
                    kind, content, rarity, loot = rng.choice(pool)
                    self._arena_add_item_locked(
                        chat, player["actor_id"], kind, content, rarity
                    )
                pet_rewards = self._pet_reward_locked(
                    player["actor_id"], "raid", "raid:" + row["token"]) if full_reward else {}
                available_at=claimed_at + RAID_REWARD_COOLDOWN
                if full_reward and not loot:
                    self.connection.execute('''DELETE FROM arena_raid_reward_cooldowns
                        WHERE actor_id=? AND boss_id=? AND raid_token=?''',
                        (player['actor_id'],boss_id,row['token']))
                    available_at=0
                data["rewards"][key] = dict(xp=xp, francs=francs, loot=loot, pet_rewards=pet_rewards,
                    full_reward=full_reward, reward_day=day, reward_available_at=available_at,
                    class_ticket=class_ticket,class_ticket_name=TICKET_NAME if class_ticket else '')
                if full_reward:
                    data['rewards'][key]['cult_contribution'] = self._cult_award_locked(chat, player['actor_id'], 'raid',
                        started=data.get('cult_activity_started', row['created_at']), party=cult_party)
        self._raid_save_locked(row, data, "finished")

    def _raid_player_valid_locked(self, row, player):
        if player["personal"]:
            return True
        try:
            self._arena_require_combat_locked(
                row["chat_id"], player["slave_owner"], player["fighter_id"]
            )
        except ValueError:
            return False
        return True

    def _raid_cleanup_locked(self, row):
        if row["status"] != "active":
            return row
        data = json.loads(row["data_json"])
        changed = False
        for key, player in data["players"].items():
            if not player["withdrawn"] and not self._raid_player_valid_locked(
                row, player
            ):
                player.update(withdrawn=True, selected=None, reward_blocked=True)
                data["log"].append(
                    dict(
                        round=data["round"],
                        actor=key,
                        target=key,
                        text="Боец выбыл: владелец или боевой слот изменился.",
                    )
                )
                changed = True
        if changed:
            if finish_if_needed(data):
                self._raid_finish_locked(row, data)
            elif all(p["selected"] is not None for p in alive_players(data).values()):
                self._raid_resolve_locked(row, data)
            else:
                # Cleanup must not renew the remaining players' round timer.
                deadline = row["deadline"]
                self._raid_save_locked(row, data)
                self.connection.execute(
                    "UPDATE arena_raids SET deadline=? WHERE token=?",
                    (deadline, row["token"]),
                )
            return self._raid_row_locked(row["token"])
        return row

    def _raid_resolve_locked(self, row, data):
        offer=data.get('nazarick',{}).get('blessing_offer')
        if offer:
            from arena_nazarick import decline_blessing
            if row['deadline']<=int(time.time()) or any(data['players'][k].get('withdrawn') for k in offer['eligible']):
                decline_blessing(data,'Благословение не было принято всеми участниками вовремя.')
                self._raid_finish_locked(row,data)
            else:
                self._raid_save_locked(row,data)
                self.connection.execute('UPDATE arena_raids SET deadline=? WHERE token=?',(row['deadline'],row['token']))
            return
        if data.get('unified_version') == 3:
            from arena_unified_store import drive
            drive(self, 'raid', row, data)
            return
        pending = data.get('whaler_reaction')
        if (pending and not pending.get('result') and pending['target'] in alive_players(data)
                and self._qte_load_locked('raid', row['token'], int(pending['target']))):
            # A different participant leaving cannot force the marked player's
            # still-open defense to fail, nor replay already paid actions.
            self._raid_save_locked(row, data)
            return
        _, skills = self._fighter_catalog_locked()
        if data.get('kind') == 'encounter':
            from arena_rp import rp_skills
            skills = rp_skills(skills)
        resolve_round(data, skills)
        if data.get('nazarick',{}).get('blessing_offer'):
            self.connection.execute("DELETE FROM arena_qte_flows WHERE scope='raid' AND token=?",(row['token'],))
        if data["finished"]:
            self._raid_finish_locked(row, data)
        else:
            self._raid_save_locked(row, data)
            if data.get('_queue_wait'):
                from arena_qte_live import challenge
                from arena_qte_combined import combine
                pending = data['_queue_wait']
                for key in pending['eligible']:
                    actor = int(key)
                    if key in pending['results'] or key not in alive_players(data) or self._qte_load_locked('raid', row['token'], actor):
                        continue
                    fighter = data['players'][key]['fighter']
                    members = []
                    for released in pending['released']:
                        intent = released['intent']
                        if key not in intent['targets']:
                            continue
                        source = released['fighter']
                        from arena_raid_engine import pair_state
                        from arena_engine import effective_skill
                        from arena_raid_engine import BOSS_SKILLS
                        variant = effective_skill(pair_state(source, fighter), 'a', intent['skill'], {**BOSS_SKILLS, **skills})
                        member = challenge('defense', source, fighter, variant, actor)
                        member.update(encounter_enemy=released['source'], name=source['name'] + ' · ' + variant.name)
                        members.append(member)
                    incoming = combine(members, actor, fighter['hp'])
                    self._qte_save_locked(dict(scope='raid', token=row['token'], owner=actor, actor=actor,
                        turn=data['round'], skill='', stages=[incoming], result={}, queue_group=pending['id']), True)
            if data.get('whaler_reaction'):
                from arena_qte_live import challenge
                from arena_whaler import WHALER_SKILLS
                pending = data['whaler_reaction']
                actor = int(pending['target'])
                if not self._qte_load_locked('raid', row['token'], actor):
                    incoming = challenge('defense', data['boss'], data['players'][str(actor)]['fighter'],
                                         WHALER_SKILLS['whaler_punishment'], actor)
                    self._qte_save_locked(dict(scope='raid', token=row['token'], owner=actor, actor=actor,
                                               turn=data['round'], skill='', stages=[incoming], result={},
                                               reaction=True, guard_skill='whaler_punishment'), True)

    def _raid_expire_locked(self, *, compact=True):
        self._qte_expire_locked('raid')
        changed = []
        now = int(time.time())
        rows = self.connection.execute(
            """SELECT token FROM arena_raids WHERE status='active' OR
               (status='lobby' AND (deadline<=? OR (NOT silent AND message_id IS NULL AND created_at<=?)))""",
            (now, now - 60),
        ).fetchall()
        for raw in rows:
            # No participant list is needed to check timers/ownership. Hydrate
            # that list only for changes returned to the publisher.
            original = self._raid_row_locked(raw["token"], participants=False)
            row = self._raid_cleanup_locked(original)
            if row["status"] == "lobby" and (
                row["deadline"] <= now
                or not row["silent"] and row["message_id"] is None
                and row["created_at"] + 60 <= now
            ):
                self.connection.execute(
                    "UPDATE arena_raids SET status='cancelled',revision=revision+1,finished_at=? WHERE token=?",
                    (now, row["token"]),
                )
                row = self._raid_row_locked(row["token"], participants=not compact)
            elif row["status"] == "active" and row["deadline"] <= now:
                data = json.loads(row['data_json'])
                if data.get('unified_version') == 3 and not data.get('_queue_wait'):
                    from arena_unified_store import expire
                    expire(self, 'raid', row, data)
                else:self._raid_resolve_locked(row, data)
                row = self._raid_row_locked(row["token"], participants=not compact)
            if row["revision"] != original["revision"]:
                changed.append(dict(token=row["token"]) if compact else row)
        return changed

    async def arena_raid_expire(self, *, compact=False):
        async with self._lock:
            try:
                changed = self._raid_expire_locked(compact=compact)
                self.connection.commit()
                return changed
            except Exception:
                self.connection.rollback()
                raise

    async def arena_raid_get(self, token):
        async with self._lock:
            return self._raid_row_locked(token)

    async def arena_raid_list(self, chat, actor):
        async with self._lock:
            return [
                dict(r)
                for r in self.connection.execute(
                    """SELECT DISTINCT r.token,r.status,r.round,r.boss_id,r.creator_id,
                   json_extract(r.encounter_json,'$.protection') AS protection_event FROM arena_raids r
                   LEFT JOIN arena_raid_players p ON p.token=r.token WHERE (p.actor_id=?
                   OR (r.boss_id='encounter' AND r.creator_id=?))
                   AND NOT EXISTS(SELECT 1 FROM arena_rp_requests rp WHERE rp.token=r.token)
                   ORDER BY r.created_at DESC LIMIT 5""",
                    (actor, actor),
                ).fetchall()
            ]

    async def arena_raid_set_message(self, token, message):
        async with self._lock:
            self.connection.execute(
                "UPDATE arena_raids SET message_id=? WHERE token=?", (message, token)
            )
            self.connection.commit()

    async def arena_encounter_create(self, chat, actor, roster):
        from arena_encounters import validate_roster
        roster = validate_roster(roster)
        async with self._lock:
            try:
                self._require_feature_locked(chat, 'arena')
                self._raid_expire_locked()
                if self.connection.execute("""SELECT 1 FROM arena_raids WHERE chat_id=? AND creator_id=?
                    AND boss_id='encounter' AND status IN ('lobby','active')""", (chat, actor)).fetchone():
                    raise ValueError('Сначала завершите или отмените свою текущую встречу в этом чате.')
                now, token = int(time.time()), secrets.token_urlsafe(12)
                self.connection.execute('''INSERT INTO arena_raids
                    (token,chat_id,creator_id,created_at,deadline,boss_id,encounter_json)
                    VALUES(?,?,?,?,?,'encounter',?)''',
                    (token, chat, actor, now, now + RAID_LOBBY_SECONDS,
                     json.dumps(dict(roster=roster), ensure_ascii=False)))
                # Master is not a fighter; do not reserve or even initialize a character.
                self.connection.commit()
                return self._raid_row_locked(token)
            except Exception:
                self.connection.rollback()
                raise

    async def arena_raid_create(self, chat, actor, boss_id="lei_heng", *, silent=False, expected_slot=None):
        if boss_id not in AVAILABLE_BOSSES:
            raise ValueError("Этот босс недоступен для новых рейдов.")
        async with self._lock:
            try:
                self._require_feature_locked(chat, 'arena')
                self._character_require_locked(actor,expected_slot)
                self._raid_expire_locked()
                self._arena_expire_locked()
                self._raid_validate_fighter_locked(chat, actor, actor, True, "")
                profile = self._arena_profile_locked(chat, actor, True)
                if profile['level'] < BOSSES[boss_id].get('min_level', 1):
                    raise ValueError(f"{BOSSES[boss_id]['name']}: нужен {BOSSES[boss_id]['min_level']} уровень.")
                now, token = int(time.time()), secrets.token_urlsafe(12)
                self.connection.execute(
                    "INSERT INTO arena_raids(token,chat_id,creator_id,created_at,deadline,boss_id,silent) VALUES(?,?,?,?,?,?,?)",
                    (token, chat, actor, now, now + RAID_LOBBY_SECONDS, boss_id, int(silent)),
                )
                self.connection.execute(
                    "INSERT INTO arena_raid_players VALUES(?,?,?,?,?)",
                    (token, actor, actor, 1, actor),
                )
                self.connection.commit()
                return self._raid_row_locked(token)
            except Exception:
                self.connection.rollback()
                raise

    async def arena_raid_setup(
        self, token, actor, action, fighter=0, personal=True, expected_revision=None, *, rp_template=None, blessing_id=None
    ):
        async with self._lock:
            try:
                row = self._raid_row_locked(token)
                winter_info=(json.loads(row['encounter_json'])['winter']
                             if row.get('boss_id')==winter_store.RAID_ID else None)
                if winter_info and action=='join':
                    winter_store.validate_entry(self,actor,winter_info)
                if row.get('encounter_json') and json.loads(row['encounter_json']).get('nazarick_dungeon'):
                    raise ValueError('Отрядом и контрольными точками управляют через меню подземелья Назарика.')
                protection=bool(row.get('encounter_json') and json.loads(row['encounter_json']).get('protection'))
                if protection and (rp_template is not None or action=='finish'):
                    raise ValueError('Это защита предприятий, не RP-встреча. RP-сборки и досрочное завершение мастером недоступны.')
                if row.get('encounter_json') and json.loads(row['encounter_json']).get('guild'):
                    raise ValueError('Составом и завершением этого похода управляют через гильдию.')
                if row.get('encounter_json') and json.loads(row['encounter_json']).get('kingdom'):
                    raise ValueError('Вылазкой управляют через карту поселений. Для выхода из боя используй сдачу.')
                if rp_template is not None and row.get('boss_id') != 'encounter':
                    raise ValueError('RP-сборки доступны только во встречах без наград.')
                self._require_feature_locked(row['chat_id'], 'arena')
                if action in ('blessing_accept','blessing_decline'):
                    if row.get('boss_id')!='nazarick' or row['status']!='active':raise ValueError('Благословение недоступно.')
                    from arena_nazarick import vote_blessing,decline_blessing
                    data=json.loads(row['data_json']);offer=data['nazarick'].get('blessing_offer')
                    p=data['players'].get(str(actor))
                    if not offer or not p or p.get('withdrawn') or str(actor) not in offer['eligible']:
                        raise ValueError('Ты не участник голосования этого отряда.')
                    self._character_require_locked(actor,p.get('character_slot',1))
                    if row['deadline']<=int(time.time()):
                        decline_blessing(data,'Время голосования истекло.')
                        self._raid_finish_locked(row,data)
                    else:
                        result=vote_blessing(data,actor,action=='blessing_accept',blessing_id)
                        if result in ('restarted','declined'):
                            self.connection.execute("DELETE FROM arena_qte_flows WHERE scope='raid' AND token=?",(token,))
                        if data['finished']:self._raid_finish_locked(row,data)
                        elif result!='unchanged':
                            self._raid_save_locked(row,data)
                            if result=='waiting':self.connection.execute('UPDATE arena_raids SET deadline=? WHERE token=?',(row['deadline'],token))
                    self.connection.commit()
                    return self._raid_row_locked(token)
                if action == 'finish' and row.get('boss_id') == 'encounter':
                    if actor != row['creator_id']:
                        raise ValueError('Завершить встречу может только мастер.')
                    if row['status'] != 'active':
                        raise ValueError('Встреча уже закрыта или ещё не началась.')
                    data = json.loads(row['data_json'])
                    data.update(finished=True, won=False, rewards={}, result='Мастер завершил РП-встречу. Без наград.')
                    self.connection.execute("DELETE FROM arena_qte_flows WHERE scope='raid' AND token=?", (token,))
                    self._raid_finish_locked(row, data)
                    self.connection.commit()
                    return self._raid_row_locked(token)
                if row["status"] != "lobby":
                    raise ValueError("Состав рейда уже закрыт.")
                if row["deadline"] <= int(time.time()):
                    raise ValueError("Время сбора рейда истекло.")
                if (
                    expected_revision is not None
                    and row["revision"] != expected_revision
                ):
                    raise ValueError(
                        "Состав рейда изменился. Обновите его перед стартом."
                    )
                members = row["participants"]
                current = next((p for p in members if p["actor_id"] == actor), None)
                if action == "join":
                    if type(personal) is not bool or type(fighter) is not int:
                        raise ValueError("Некорректный выбор бойца.")
                    fighter = fighter or actor
                    if not current and len(members) >= RAID_SIZE:
                        raise ValueError("Все три места уже заняты.")
                    if any(
                        p["fighter_id"] == fighter and p["actor_id"] != actor
                        for p in members
                    ):
                        raise ValueError("Этот боец уже занимает место в рейде.")
                    owner = self._raid_validate_fighter_locked(
                        row["chat_id"], actor, fighter, personal, token
                    )
                    if rp_template is not None:
                        profile = self._rp_template_locked(actor, rp_template, 'character')['definition']
                        self.connection.execute('INSERT INTO arena_rp_selections VALUES(?,?,?) ON CONFLICT(token,actor_id) DO UPDATE SET template_id=excluded.template_id',
                                                (token, actor, rp_template))
                    else:
                        profile = self._arena_profile_locked(row["chat_id"], fighter, personal)
                        self.connection.execute('DELETE FROM arena_rp_selections WHERE token=? AND actor_id=?', (token, actor))
                    if profile['level'] < BOSSES.get(row['boss_id'], {}).get('min_level', 1):
                        raise ValueError(f"Каждому участнику нужен {BOSSES[row['boss_id']]['min_level']} уровень.")
                    self.connection.execute(
                        """INSERT INTO arena_raid_players VALUES(?,?,?,?,?) ON CONFLICT(token,actor_id)
                           DO UPDATE SET fighter_id=excluded.fighter_id,personal=excluded.personal,slave_owner=excluded.slave_owner""",
                        (token, actor, fighter, int(personal), owner),
                    )
                elif action == "leave":
                    if not current:
                        raise ValueError("Вы не участвуете в рейде.")
                    if actor == row["creator_id"] and row.get('boss_id') != 'encounter':
                        raise ValueError("Создатель может отменить сбор рейда.")
                    self.connection.execute(
                        "DELETE FROM arena_raid_players WHERE token=? AND actor_id=?",
                        (token, actor),
                    )
                    self.connection.execute('DELETE FROM arena_rp_selections WHERE token=? AND actor_id=?', (token, actor))
                elif action in {"start", "cancel"}:
                    if actor != row["creator_id"]:
                        raise ValueError("Это доступно только создателю рейда.")
                    if action == "cancel":
                        self.connection.execute(
                            "UPDATE arena_raids SET status='cancelled',finished_at=? WHERE token=?",
                            (int(time.time()), token),
                        )
                    else:
                        if not 1 <= len(members) <= RAID_SIZE:
                            raise ValueError(
                                "Для старта нужны от одного до трёх участников."
                            )
                        sources = []
                        for p in members:
                            self._raid_validate_fighter_locked(
                                row["chat_id"],
                                p["actor_id"],
                                p["fighter_id"],
                                bool(p["personal"]),
                                token,
                            )
                            rp_selected = self.connection.execute('SELECT template_id FROM arena_rp_selections WHERE token=? AND actor_id=?',
                                                                  (token, p['actor_id'])).fetchone()
                            if rp_selected:
                                if row.get('boss_id') != 'encounter':
                                    raise ValueError('RP-сборки запрещены в обычных рейдах.')
                                sources.append(self._rp_source_locked(p['actor_id'], rp_selected['template_id']))
                                continue
                            self._arena_require_choice_locked(
                                row["chat_id"], p["fighter_id"], bool(p["personal"])
                            )
                            sources.append(
                                self._arena_source_locked(
                                    row["chat_id"],
                                    p["fighter_id"],
                                    p["actor_id"],
                                    not p["personal"]
                                    and p["fighter_id"] != p["actor_id"],
                                    bool(p["personal"]),
                                )
                            )
                        classes, skills = self._fighter_catalog_locked()
                        if winter_info:
                            winter_store.start_combat(self,row,members,sources,classes,skills,winter_info)
                            self.connection.commit()
                            return self._raid_row_locked(token)
                        if row.get('boss_id') == 'encounter':
                            from arena_encounters import create_encounter
                            if protection:
                                data=self._protection_combat_locked(row,members,sources,classes,skills)
                            else:
                                data = create_encounter(members, sources, classes, skills,
                                    self._rp_roster_locked(row), row['creator_id'])
                        else:
                            data = create_raid_state(members, sources, classes, skills, row['boss_id'])
                        data['unified_version'] = 3
                        data['cult_activity_started'] = time.time()
                        for player in data['players'].values():
                            player['character_slot']=1 if player['fighter'].get('rp_sandbox') else self._character_active_locked(player['actor_id'])
                        data['qte_modes']={str(p['actor_id']):self._qte_enabled_locked(p['actor_id']) for p in data['players'].values()}
                        self._raid_save_locked(row, data, "active")
                else:
                    raise ValueError("Действие недоступно.")
                if action != "start":
                    self.connection.execute(
                        "UPDATE arena_raids SET revision=revision+1 WHERE token=?",
                        (token,),
                    )
                self.connection.commit()
                return self._raid_row_locked(token)
            except Exception:
                self.connection.rollback()
                raise

    async def arena_raid_action(self, token, actor, round_number, skill, *, target=None):
        async with self._lock:
            return self._arena_raid_action_locked(token,actor,round_number,skill,target=target)

    async def arena_raid_intercept(self, token, actor, round_number, source):
        async with self._lock:
            with self.connection:
                row = self._raid_cleanup_locked(self._raid_row_locked(token))
                data = json.loads(row['data_json'])
                if row['status'] != 'active' or row['deadline'] <= time.time() or type(round_number) is not int or round_number != data['round']:
                    raise ValueError('Раунд уже изменился.')
                if not isinstance(source, str) or self._qte_load_locked('raid', token, actor):
                    raise ValueError('Сначала заверши текущее действие.')
                _, skills = self._fighter_catalog_locked()
                from arena_rp import rp_skills
                from arena_action_queue import intercept
                from arena_raid_engine import BOSS_SKILLS
                skills = {**BOSS_SKILLS, **skills}
                intercept(data, actor, source, rp_skills(skills))
                self._raid_save_locked(row, data)
                self.connection.execute('UPDATE arena_raids SET deadline=? WHERE token=?', (row['deadline'], token))
                return self._raid_row_locked(token)

    def _arena_raid_action_locked(self,token,actor,round_number,skill,*,_qte=None,target=None):
        with self.connection:
            try:
                row = self._raid_cleanup_locked(self._raid_row_locked(token))
                # Commit external ownership cleanup even if the queued click is stale.
                self.connection.commit()
                if row["status"] != "active":
                    raise ValueError("Рейд завершён.")
                if row["deadline"] <= int(time.time()):
                    self._raid_resolve_locked(row, json.loads(row["data_json"]))
                    self.connection.commit()
                    raise ValueError("Время выбора истекло. Обновите рейд.")
                data = json.loads(row["data_json"])
                if data.get('unified_version') == 3:
                    from arena_unified_store import raid
                    from arena_unified_queue import choice
                    raid(self, row, actor, round_number, skill, target, choice(data, str(actor)))
                    self.connection.commit()
                    return self._raid_row_locked(token)
                if data.get('nazarick',{}).get('blessing_offer'):
                    raise ValueError('Бой приостановлен: отряд голосует за благословение.')
                if type(round_number) is not int or round_number != data["round"]:
                    raise ValueError("Раунд уже изменился. Обновите рейд.")
                player = alive_players(data).get(str(actor))
                if not player:
                    raise ValueError("Вы не управляете живым бойцом этого рейда.")
                if player["selected"] is not None and skill != "surrender":
                    raise ValueError("Действие на этот раунд уже выбрано.")
                if skill == "surrender":
                    player.update(withdrawn=True, reward_blocked=True, selected=None)
                    data["log"].append(
                        dict(
                            round=data["round"],
                            actor=str(actor),
                            target=str(actor),
                            text="Участник покинул бой. Без награды.",
                        )
                    )
                else:
                    if not isinstance(skill, str):
                        raise ValueError("Некорректный навык.")
                    opponent = data['boss']
                    if data.get('kind') == 'encounter' or data.get('boss_id') == 'nazarick':
                        from arena_encounters import target_enemy
                        target, opponent = target_enemy(data, target)
                    if skill.startswith('chaplain_anchor:'):
                        from arena_chaplain import validate_anchor
                        validate_anchor(data, skill)
                    elif skill != "defend":
                        _, skills = self._fighter_catalog_locked()
                        if data.get('kind') == 'encounter':
                            from arena_rp import rp_skills
                            skills = rp_skills(skills)
                        validate_skill(
                            pair_state(player["fighter"], opponent),
                            "a",
                            skill,
                            skills,
                        )
                    if player.get('intercept_source') and skill != 'defend':
                        from copy import deepcopy
                        reserved = deepcopy(player['fighter'])
                        reserved['resource'] -= 8
                        validate_skill(pair_state(reserved, opponent), 'a', skill, skills)
                    if skill=='casino_all_in' and not player['fighter'].get('rp_sandbox'):
                        from arena_casino_chance import native_roulette
                        native_roulette(self,'raid',token,actor,_qte)
                    player["selected"] = skill
                    if data.get('kind') == 'encounter' or data.get('boss_id') == 'nazarick':
                        player['selected_target'] = target
                    if _qte:
                        player['qte_result'] = _qte
                if finish_if_needed(data):
                    self._raid_finish_locked(row, data)
                elif all(
                    p["selected"] is not None for p in alive_players(data).values()
                ):
                    self._raid_resolve_locked(row, data)
                else:
                    # Readiness changes a revision, NOT the round or its deadline.
                    self._raid_save_locked(row, data)
                    self.connection.execute(
                        "UPDATE arena_raids SET deadline=? WHERE token=?",
                        (row["deadline"], token),
                    )
                self.connection.commit()
                return self._raid_row_locked(token)
            except Exception:
                self.connection.rollback()
                raise
