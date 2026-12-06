"""Live seasonal entry points; Telegram identity is resolved by arena_web."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from aiohttp import web

from arena_winter_combat import MOVES, block_pattern
import arena_winter_store as store

TOOLS = Path(__file__).resolve().parent / 'tools'


@lru_cache(maxsize=1)
def patterns():
    text = (TOOLS/'winter_patterns.js').read_text(encoding='utf-8')
    return text.replace('__BLOCK_BOOK__',json.dumps({k:block_pattern(k) for k in MOVES})).replace(
        '__RHYTHM__',json.dumps({k:v[4:6] for k,v in MOVES.items()}))


def add_routes(app, db, actor_key, require_member):
    @lru_cache(maxsize=1)
    def home_html():
        version=hashlib.sha256((TOOLS/'winter.css').read_bytes()+(TOOLS/'winter.js').read_bytes()).hexdigest()[:16]
        return ((TOOLS/'winter_review.html').read_text(encoding='utf-8')
                .replace('<body class="winter-home">','<body class="winter-home" data-live-event="1">')
                .replace('/winter/winter.css',f'/static/winter-event.css?v={version}')
                .replace('/winter/winter.js',f'/static/winter-event.js?v={version}')
                .replace('<script src="/static/arena-winter.js">','<script src="https://telegram.org/js/telegram-web-app.js"></script><script src="/static/arena-winter.js">')
                .replace('НОВОГОДНИЙ ИВЕНТ · ДЕМО','НОВОГОДНИЙ ИВЕНТ')
                .replace('Тестовый инвентарь','Сезонный кошелёк')
                .replace('Тестовая ёлка · без реальных наград','Ёлочная площадь · сезонные награды'))

    async def home(_request):
        return web.Response(text=home_html(),content_type='text/html',headers={'Cache-Control':'no-store'})

    async def pattern_script(_request):
        return web.Response(text=patterns(),content_type='application/javascript')

    async def css(_request):
        return web.FileResponse(TOOLS/'winter.css')

    async def script(_request):
        return web.FileResponse(TOOLS/'winter.js')

    async def account(request):
        chat,actor=int(request.match_info['chat']),request[actor_key]
        member=await require_member(chat,actor)
        if member.user.is_bot:
            raise ValueError('Боты не могут участвовать в нашествии.')
        return chat,actor

    async def state(request):
        return web.json_response(await store.state(db,*await account(request)))

    async def action(request):
        chat,actor=await account(request)
        return web.json_response(await store.action(db,chat,actor,await request.json()))

    app.router.add_get('/winter-event',home)
    app.router.add_get('/static/winter-patterns.js',pattern_script)
    app.router.add_get('/static/winter-event.css',css)
    app.router.add_get('/static/winter-event.js',script)
    app.router.add_get('/api/winter/{chat}',state)
    app.router.add_post('/api/winter/{chat}',action)
