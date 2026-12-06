"""Player-level identity for the arena, distinct from a character's appearance."""
import re


def arena_identity(user_id, user, scope, context):
    if not user_id or user_id < 0 or (
        user is not None and 'is_bot' in user.keys() and user['is_bot']
    ):
        return None
    name = str(user['display_name'] or '').strip() if user else ''
    username = str(user['username'] or '').strip().lstrip('@') if user else ''
    if not re.fullmatch(r'[a-zA-Z0-9_]{1,32}', username) or username.isdigit():
        username = ''
    return dict(name=name or username or 'Игрок', username=username,
                photo=f'/api/arena/avatar/{scope}/{context}/{user_id}')


async def avatar_chat(db, scope, context, actor, target):
    """Only fetch profile photos for the viewer or a participant of the same battle."""
    if scope == 'menu':
        if actor == target:
            return int(context)
    elif scope in {'battle', 'raid'}:
        async with db._lock:
            if scope == 'battle':
                row = db.connection.execute(
                    "SELECT chat_id,mode,a_owner,b_owner FROM arena_battles WHERE token=?", (context,)
                ).fetchone()
                if row and row['mode'] in {'personal', 'slaves'}:
                    owners = {row['a_owner'], row['b_owner']}
                    if len(owners) == 2 and None not in owners and actor in owners and target in owners:
                        return row['chat_id']
            else:
                row = db.connection.execute(
                    'SELECT chat_id FROM arena_raids WHERE token=?', (context,)
                ).fetchone()
                if row:
                    players = {p['actor_id'] for p in db.connection.execute(
                        'SELECT actor_id FROM arena_raid_players WHERE token=?', (context,)
                    )}
                    if len(players) > 1 and actor in players and target in players:
                        return row['chat_id']
    return None
