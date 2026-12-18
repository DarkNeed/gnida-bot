"""Local Aventurine sparring. Uses real combat and an isolated in-memory save."""
import argparse
import hashlib
import hmac
import json
import secrets
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

from aiohttp import web

import arena_aventurine as aven
import arena_slave_guards as guards
from arena_assets import render_arena_index
from arena_engine import fighter_xp_limit
from arena_unified_queue import initialize
from arena_unified_store import catalog
from arena_web import ROOT, create_arena_app
from database import Database


TOKEN = 'local-aventurine-review-not-a-real-bot-token'
CHAT, ACTOR = -81930001, 10
LOADOUT = ('armor_split', 'steel_charge', 'counter_lunge', 'warrior_execute', 'arch_warrior_knight')
REVIEW = '''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Авантюрин · тест боя</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#0e1420;color:#dddfe3;font:14px system-ui;display:flex;flex-direction:column;height:100dvh}
header{background:#181f2c;padding:12px 16px;border-bottom:1px solid #6f6846}h1{font-size:18px;margin:0 0 8px;color:#edce90}
form{display:flex;gap:6px;align-items:center;flex-wrap:wrap}button{background:#2b3848;color:inherit;border:1px solid #5b6270;border-radius:6px;padding:8px;cursor:pointer}
button:focus-visible{outline:2px solid #edce90}button[aria-pressed=true]{border-color:#edce90;color:#ffdc91}label{padding:0 4px;white-space:nowrap}iframe{display:block;width:100%;border:0;flex:1;background:#0e1420}
</style></head><body><header><h1>Авантюрин · страж 23 уровня</h1>
<form action="/aventurine-start" target="combat" method="get">
<button name="scene" value="fresh" aria-pressed="true">Начать заново</button>
<button name="scene" value="threshold" aria-pressed="false">Перед сменой фазы</button>
<button name="scene" value="second" aria-pressed="false">Фаза II</button>
<button name="scene" value="dice" aria-pressed="false">Всё или ничего</button>
<label><input type="checkbox" name="qte" value="1" checked> Мини-игры</label>
</form></header><iframe name="combat" title="Бой с Авантюрином" src="/aventurine-start?qte=1"></iframe>
<script>document.querySelector('form').addEventListener('submit',e=>{
for(const b of e.currentTarget.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b===e.submitter));});</script></body></html>'''


async def application():
    db = Database(':memory:')
    await db.connect()
    await db.upsert_chat(CHAT, 'Авантюрин · локальное демо')
    await db.upsert_user(CHAT, ACTOR, 'tester', 'Испытатель')
    await db.upsert_user(CHAT, aven.OWNER_ID, None, 'Хозяин стража')
    with db.connection:
        db._arena_profile_locked(CHAT, ACTOR, True)
        db._grant_profile_xp_locked('personal_profiles', CHAT, ACTOR, fighter_xp_limit())
        db.connection.execute('''UPDATE personal_profiles SET class_id='warrior',archclass_id='warrior_knight',
            archclass_stage=20,progression_level=20,progression_pending_level=0,loadout=? WHERE chat_id=0 AND user_id=?''',
                              (json.dumps(LOADOUT), ACTOR))
        db.connection.executemany('INSERT OR IGNORE INTO arena_learned VALUES(0,?,1,\'skill\',?)',
                                  [(ACTOR, sid) for sid in LOADOUT])
        db.connection.execute('INSERT INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(?,?,?,1)',
                              (CHAT, ACTOR, aven.OWNER_ID))
    personal = guards.personal_guard(CHAT, aven.OWNER_ID)
    await guards.action(db, CHAT, aven.OWNER_ID, dict(action='guard_assign', nonce=secrets.token_hex(16),
                                                       guard=personal['id'], worker=ACTOR))
    member = SimpleNamespace(status='member', user=SimpleNamespace(is_bot=False))
    app = create_arena_app(db, SimpleNamespace(get_chat_member=AsyncMock(return_value=member)), TOKEN)

    async def start(request):
        scene = request.query.get('scene', 'fresh')
        if scene not in ('fresh', 'threshold', 'second', 'dice'):
            raise web.HTTPBadRequest(text='Неизвестный сценарий.')
        await db.arena_combat_settings(ACTOR, enabled=request.query.get('qte') == '1', defense_mode='dodge')
        async with db._lock:
            with db.connection:
                # This database is private to the loopback preview process.
                db.connection.execute('DELETE FROM arena_qte_flows')
                db.connection.execute("UPDATE arena_battles SET status='finished' WHERE status='active'")
                db.connection.execute('DELETE FROM slave_guard_attempts WHERE chat=? AND worker=?', (CHAT, ACTOR))
                db.connection.execute('INSERT OR IGNORE INTO ownership(chat_id,slave_id,owner_id,acquired_at) VALUES(?,?,?,1)',
                                      (CHAT, ACTOR, aven.OWNER_ID))
                db.connection.execute('UPDATE slave_guards SET worker=?,acquired=1 WHERE id=?', (ACTOR, personal['id']))
                token = guards._escape(db, CHAT, ACTOR)['battle']
                data = json.loads(db._arena_row_locked(token)['state_json'])
                player, boss = data['sides']['a'], data['sides']['b']
                # Replace the already scaled real snapshot with a geared demo
                # profile, then apply the same penalty once to that profile.
                player['stats'] = dict(max_hp=380, physical_attack=94, magic_attack=34, physical_defense=58,
                                       magic_defense=54, speed=36, evasion=16, resource_max=100, resource_regen=16)
                player['hp'],player['resource'] = player['stats']['max_hp'],player['stats']['resource_max']
                guards.scale_escape_fighter(player)
                if scene == 'threshold':
                    boss['hp'] = round(boss['stats']['max_hp']*.47)
                    aven.put(boss,'aven_ward')
                    boss['aventurine']['ward_lock'] = 2
                if scene in ('second','dice'):
                    boss['hp'] = round(boss['stats']['max_hp']*.42)
                    boss['own_turns'] = 2
                    aven.enter_second_phase(boss)
                    boss['aventurine'].update(blind=7 if scene == 'second' else 2,
                                             wager=8 if scene == 'dice' else None)
                data.pop('_unified', None)
                initialize(data,catalog(db,data))
                db.connection.execute('UPDATE arena_battles SET state_json=? WHERE token=?', (json.dumps(data),token))
        raise web.HTTPFound('/aventurine-play?tgWebAppStartParam=b_'+token)

    async def preview(_request):
        pairs = dict(auth_date=str(int(time.time())), user=json.dumps(dict(id=ACTOR)))
        secret = hmac.new(b'WebAppData', TOKEN.encode(), hashlib.sha256).digest()
        pairs['hash'] = hmac.new(secret, '\n'.join(k+'='+v for k,v in sorted(pairs.items())).encode(), hashlib.sha256).hexdigest()
        html = render_arena_index(ROOT).replace('<script src="https://telegram.org/js/telegram-web-app.js"></script>',
            '<script>window.Telegram={WebApp:{initData:'+json.dumps(urlencode(pairs))+
            ',initDataUnsafe:{},ready(){},expand(){},setHeaderColor(){},setBackgroundColor(){}}};</script>')
        return web.Response(text=html,content_type='text/html',headers={'Cache-Control':'no-store'})

    async def review(_request):
        return web.Response(text=REVIEW,content_type='text/html',headers={'Cache-Control':'no-store'})

    async def cleanup(_app):
        await db.close()

    app.router.add_get('/aventurine-review',review)
    app.router.add_get('/aventurine-start',start)
    app.router.add_get('/aventurine-play',preview)
    app.on_cleanup.append(cleanup)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8193)
    web.run_app(application(), host='127.0.0.1', port=parser.parse_args().port)
