"""Loopback-only cult review. Uses real cult routes with fake Telegram and a temporary DB."""

import argparse
import hashlib
import hmac
import io
import json
import math
from pathlib import Path
import secrets
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlencode

from aiohttp import web
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arena_web import ROOT, create_arena_app
from cult_web import normalize_cult_art, normalize_emblem
from database import Database


CHAT = -100
PLAYERS = {10: 'Лира · хранительница зари', 20: 'Сомнительный сторож', 30: 'Приглашённый', 40: 'Без культа', 50: 'Пепельный переписчик'}


def heraldry(dark=False):
    ink = '#dfc3ff' if dark else '#ffe1a6'
    image = Image.new('RGBA', (192, 192), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    shield = [(26, 26), (96, 13), (166, 26), (157, 108), (139, 140), (96, 177), (53, 140), (35, 108)]
    draw.polygon(shield, fill='#30243e' if dark else '#3d3328', outline=ink, width=4)
    if dark:
        draw.ellipse((52, 44, 140, 132), outline=ink, width=4)
        for y in (67, 85, 103):
            draw.line((74, y, 118, y), fill=ink, width=5)
        draw.line((88, 124, 105, 124), fill=ink, width=3)
    else:
        for i in range(8):
            a = i * math.pi / 4
            draw.line((96+math.cos(a)*23, 89+math.sin(a)*23, 96+math.cos(a)*45, 89+math.sin(a)*45), fill=ink, width=4)
        draw.ellipse((76, 69, 116, 109), fill=ink)
    data = io.BytesIO()
    image.save(data, 'PNG')
    return normalize_emblem(data.getvalue())


async def application():
    folder = tempfile.TemporaryDirectory(prefix='gnida-cult-review-')
    db = Database(Path(folder.name) / 'demo.sqlite3')
    await db.connect()
    token = secrets.token_urlsafe(32)
    await db.upsert_chat(CHAT, 'Город у Чёрного тракта · демо')
    for actor, name in PLAYERS.items():
        await db.upsert_user(CHAT, actor, None, name)
        db._add_francs_locked(CHAT, actor, 12000)
        wallet = db._forge_wallet_locked(CHAT, actor)
        wallet['pages']['common'] = 24
        db._forge_save_wallet_locked(CHAT, actor, wallet)
    db.connection.commit()

    async def found(actor, **details):
        state = await db.cult_action(CHAT, actor, dict(op='create', **details))
        return state['cult']['id']

    light = await found(10, name='Братство Первой Зари', patron='Латунное Солнце', side='light', direction='craft',
                       description='Солнце, которое гильдейские кузнецы починили так хорошо, что оно стало вставать по расписанию.',
                       dogmas='I. Не оставляй живых в подземелье.\nII. Мёртвые всё равно не подпишут ведомость.\nIII. Книгу держи подальше от горна.')
    dark = await found(20, name='Орден Ночного Стука', patron='Тун Тун Сахур', side='dark', direction='war',
                      description='Покровитель приходит на третий стук. На первые два приходит управляющая компания.',
                      dogmas='I. Стук важнее слов.\nII. Кто не стучит перед входом, сам становится дверью.\nIII. Табурет на алтаре не занимать.')
    await db.cult_emblem(CHAT, 10, light, heraldry())
    await db.cult_emblem(CHAT, 20, dark, heraldry(dark=True))
    backgrounds = ROOT / 'assets'
    await db.cult_wallpaper(CHAT, 10, light, normalize_cult_art((backgrounds / 'nazarick-dungeon-v2/bg_royal.webp').read_bytes(), 'wallpaper'))
    await db.cult_wallpaper(CHAT, 20, dark, normalize_cult_art((backgrounds / 'nazarick-dungeon-v2/bg_catacombs.webp').read_bytes(), 'wallpaper'))
    await db.cult_action(CHAT, 10, dict(op='recruit', cult=light, open=True))
    await db.cult_action(CHAT, 50, dict(op='join', cult=light))
    await db.cult_action(CHAT, 10, dict(op='appoint', cult=light, target=50))
    await db.cult_invite(CHAT, 20, 30)
    with db.connection:
        db.connection.executemany('UPDATE cults SET xp=? WHERE id=?', [(94, light), (1400, dark)])
        db.connection.executemany('UPDATE cult_members SET balance=?,total=? WHERE chat=? AND actor=?',
                                  [(35, 54, CHAT, 10), (245, 480, CHAT, 20), (7, 40, CHAT, 50)])

    async def get_chat_member(chat, actor):
        allowed = chat == CHAT and actor in PLAYERS
        return SimpleNamespace(status='member' if allowed else 'left',
                               user=SimpleNamespace(is_bot=False, username=None, full_name=PLAYERS.get(actor, 'Игрок')))

    app = create_arena_app(db, SimpleNamespace(get_chat_member=get_chat_member), token)

    def link(actor, cult=''):
        return '/cult-preview?' + urlencode(dict(actor=actor, entry=f'cult_{CHAT}' + ('_' + cult if cult else '')))

    async def preview(request):
        actor = request.query.get('actor', '10')
        if actor not in {str(i) for i in PLAYERS}:
            raise web.HTTPBadRequest()
        pairs = dict(auth_date=str(int(time.time())), user=json.dumps(dict(id=int(actor))))
        secret = hmac.digest(b'WebAppData', token.encode(), 'sha256')
        pairs['hash'] = hmac.new(secret, '\n'.join(k+'='+v for k, v in sorted(pairs.items())).encode(), hashlib.sha256).hexdigest()
        source = (ROOT / 'cult.html').read_text(encoding='utf-8').replace(
            '<script src="https://telegram.org/js/telegram-web-app.js"></script>',
            '<script>window.Telegram={WebApp:{initData:' + json.dumps(urlencode(pairs)) + ',ready(){},expand(){}}};</script>',
        ).replace('<a id="arena" hidden>Арена ↗</a>',
                  '<a id="arena" onclick="event.preventDefault();window.top.location.href=\'/cult-review\'" hidden>К демо ↗</a>')
        return web.Response(text=source, content_type='text/html', headers={'Cache-Control': 'no-store'})

    async def review(_request):
        from html import escape

        entries = [(link(10), '✦ Светлый культ'), (link(20), '☾ Тёмный культ'),
                   (link(30, dark), 'Вход по приглашению'), (link(40), 'Создать свой')]
        links = ''.join(f'<a target="cult" href="{escape(url)}">{escape(title)}</a>' for url, title in entries)
        return web.Response(text=f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Культы · демо</title>
<style>html{{color-scheme:dark}}*{{box-sizing:border-box}}body{{display:flex;flex-direction:column;height:100dvh;margin:0;background:#0b111b;color:#ecf2ff;font:14px system-ui}}header{{display:grid;gap:8px;padding:11px 14px;background:#161f2d;border-bottom:1px solid #3f5069}}nav{{display:flex;gap:6px;flex-wrap:wrap}}a,button{{text-decoration:none;background:#202e44;border:1px solid #425776;color:#d9e7ff;padding:4px 8px;border-radius:7px;font:inherit}}a:hover,button:hover{{border-color:#aec9ff}}small{{color:#b3c2d9}}iframe{{display:block;border:0;width:100%;margin:0 auto;max-width:100%;flex:1;min-height:0}}</style></head>
<body><header><strong>КУЛЬТЫ · ДЕМО</strong><nav>{links}<button type="button" onclick="document.querySelector('iframe').style.width='390px'">390 px</button><button type="button" onclick="document.querySelector('iframe').style.width='100%'">Весь экран</button></nav>
<small>Открой нижнюю кнопку «Культ» → «Настроить культ», чтобы сменить обои. Набор виден только в мини‑аппе. База тестовая.</small></header>
<iframe name="cult" title="Мини-приложение культов" src="{escape(link(10))}"></iframe></body></html>''',
                            content_type='text/html', headers={'Cache-Control': 'no-store'})

    async def cleanup(_app):
        await db.close()
        folder.cleanup()

    app.router.add_get('/cult-preview', preview)
    app.router.add_get('/cult-review', review)
    app.on_cleanup.append(cleanup)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8160)
    web.run_app(application(), host='127.0.0.1', port=parser.parse_args().port)
