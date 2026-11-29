"""Telegram-authorized inventory and production endpoints."""

import re

from aiohttp import web


def register_pharmacy(app, db, bot, actor_key, require_member, root):
    async def scope(request):
        raw = request.match_info['chat']
        if not re.fullmatch(r'-[1-9][0-9]{0,15}', raw) or abs(int(raw)) >= 2**52:
            raise ValueError('Открой аптеку командой /аптека внутри группы.')
        chat, actor = int(raw), request[actor_key]
        member = await require_member(bot, chat, actor)
        if member.user.is_bot:
            raise ValueError('Роботам здесь продают только машинное масло.')
        return chat, actor

    async def page(_request):
        return web.FileResponse(root / 'pharmacy.html', headers={'Cache-Control': 'no-store'})

    async def view(request):
        chat, actor = await scope(request)
        return web.json_response(await db.pharmacy_view(chat, actor))

    async def action(request):
        chat, actor = await scope(request)
        return web.json_response(await db.pharmacy_action(chat, actor, await request.json()))

    app.router.add_get('/pharmacy', page)
    app.router.add_get('/api/pharmacy/{chat}', view)
    app.router.add_post('/api/pharmacy/{chat}', action)
