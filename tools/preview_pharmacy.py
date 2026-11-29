"""Loopback-only pharmacy preview with real inventory routes and a local chat simulator."""

import argparse
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlencode

from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arena_web import ROOT, create_arena_app
from database import Database
from handlers.pharmacy import scene_message
from pharmacy import MATERIALS, PRODUCTS


CHAT = -100
ACTOR = 10


async def application():
    folder = tempfile.TemporaryDirectory(prefix='gnida-pharmacy-review-')
    db = Database(Path(folder.name) / 'pharmacy.sqlite3')
    await db.connect()
    await db.upsert_chat(CHAT, 'Демо · аптека')
    await db.upsert_user(CHAT, ACTOR, None, 'Испытатель')
    await db.pharmacy_view(CHAT, ACTOR)
    with db.connection:
        db._add_francs_locked(CHAT, ACTOR, 120_000)
        db.connection.execute('UPDATE pharmacy_players SET materials=?,doses=? WHERE chat=? AND actor=?',
                              (json.dumps(dict.fromkeys(MATERIALS, 4)),
                               json.dumps({k: {'standard': 2, 'clean': 1} for k in PRODUCTS}), CHAT, ACTOR))
    token = secrets.token_urlsafe(32)

    async def member(chat, actor):
        return SimpleNamespace(status='member' if (chat, actor) == (CHAT, ACTOR) else 'left', user=SimpleNamespace(is_bot=False))

    app = create_arena_app(db, SimpleNamespace(get_chat_member=member), token)

    async def preview(_request):
        pairs = dict(auth_date=str(int(time.time())), user=json.dumps(dict(id=ACTOR)))
        secret = hmac.digest(b'WebAppData', token.encode(), 'sha256')
        pairs['hash'] = hmac.new(secret, '\n'.join(k+'='+v for k, v in sorted(pairs.items())).encode(), hashlib.sha256).hexdigest()
        source = (ROOT / 'pharmacy.html').read_text(encoding='utf-8').replace(
            '<script src="https://telegram.org/js/telegram-web-app.js"></script>',
            '<script>window.Telegram={WebApp:{initData:' + json.dumps(urlencode(pairs)) + ',ready(){},expand(){}}};</script>')
        return web.Response(text=source, content_type='text/html', headers={'Cache-Control': 'no-store'})

    async def take(request):
        body = await request.json()
        name = body.get('name') if isinstance(body, dict) else None
        if not isinstance(name, str) or len(name) > 72:
            return web.json_response({'error': 'Укажи название.'}, status=400)
        result = await db.pharmacy_take(CHAT, ACTOR, name)
        if result is None:
            return web.json_response({'error': 'Слишком рано. На человека действует пауза в 18 секунд.'}, status=429)
        return web.json_response({'html': scene_message(result), 'spent': 'story' in result})

    async def review(_request):
        return web.Response(content_type='text/html', text='''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Аптека «Без алиби» · демо</title>
<style>html{color-scheme:dark}*{box-sizing:border-box}body{height:100dvh;margin:0;background:#10191b;color:#f4f2e8;font:15px system-ui;display:flex;flex-direction:column}header{padding:10px 13px;border-bottom:1px solid #43534d}header small{color:#b7c6bb;display:block;margin-top:5px}.layout{display:grid;flex:1;min-height:0;grid-template-columns:minmax(0,2fr) minmax(295px,1fr)}iframe{display:block;border:0;width:100%;height:100%;background:#0d1518}.chat{border-left:1px solid #43534d;padding:12px;overflow:auto}form{display:grid;gap:6px}button,select{font:inherit;border:1px solid #587369;border-radius:7px;padding:7px;background:#213832;color:#edfaf1}.bubble{margin:10px 0;border-radius:10px;background:#223433;padding:10px;white-space:pre-line}.bubble i{color:#c9d1c5}.hint{font-size:.8rem;color:#bec9be;margin-bottom:10px}@media(max-width:680px){.layout{display:flex;flex-direction:column;overflow:auto}iframe{min-height:590px}.chat{overflow:visible;border:0;border-top:1px solid #43534d}}</style></head>
<body><header><b>АПТЕКА «БЕЗ АЛИБИ» · ДЕМО</b><small>Купи машинку в магазине и загрузи 2–3 компонента в её приёмник на столе. Франки, сырьё и чат тестовые.</small></header><div class="layout"><iframe src="/pharmacy-preview?entry=pharm_-100" title="Запасы, стол и магазин"></iframe><section class="chat"><b>Имитация чата</b><p class="hint">Запасы здесь и в мини‑аппе общие. Качество можно указать в конце команды.</p><form><label for="dose">Препарат</label><select id="dose"><option>Мелатрахин</option><option>Совестин</option><option>Некроглицин</option><option>Отпускол</option><option>Отсрочин</option></select><label for="grade">Качество</label><select id="grade"><option value="">Автоматически</option><option value="чистый">Чистая партия</option><option value="обычный">Обычная партия</option><option value="кривой">Кривая партия</option></select><button>/принять</button></form><p id="bubble" class="bubble" role="status" hidden></p></section></div>
<script>document.querySelector('form').addEventListener('submit',async e=>{e.preventDefault();const button=e.target.querySelector('button'),bubble=document.querySelector('#bubble');button.disabled=true;bubble.hidden=false;bubble.textContent='Бот печатает…';try{const name=[document.querySelector('#dose').value,document.querySelector('#grade').value].filter(Boolean).join(' ');const r=await fetch('/pharmacy-demo-take',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});const data=await r.json();if(data.html)bubble.innerHTML=data.html;else bubble.textContent=data.error;if(data.spent){const frame=document.querySelector('iframe');frame.contentWindow.postMessage('pharmacy-demo-stock-updated',location.origin);}}catch{bubble.textContent='Не удалось получить сцену.';}finally{button.disabled=false;}});</script></body></html>''')

    async def cleanup(_app):
        await db.close()
        folder.cleanup()

    app.router.add_get('/pharmacy-review', review)
    app.router.add_get('/pharmacy-preview', preview)
    app.router.add_post('/pharmacy-demo-take', take)
    app.on_cleanup.append(cleanup)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8164)
    web.run_app(application(), host='127.0.0.1', port=parser.parse_args().port)
