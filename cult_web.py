"""Authorized cult Mini App and bounded raster uploads."""

import asyncio
import io
import re

from aiohttp import web
from PIL import Image, ImageOps


CHAT = re.compile(r'-[1-9][0-9]{0,15}')
ART = {
    'emblem': (512 * 1024, 'герба — до 512 КБ', 2048, 192),
    'wallpaper': (2 * 1024 * 1024, 'обоев — до 2 МБ', 4096, 1440),
}


def normalize_cult_art(data, kind):
    _, limit_text, max_edge, output_edge = ART[kind]
    try:
        with Image.open(io.BytesIO(data), formats=('PNG', 'JPEG', 'WEBP')) as raw:
            if max(raw.size) > max_edge or raw.width * raw.height > 10_000_000 or getattr(raw, 'is_animated', False):
                raise ValueError(f'Изображение должно быть статичным: до {max_edge} px по длинной стороне и до 10 Мп.')
            raw.thumbnail((output_edge, output_edge), Image.Resampling.LANCZOS)
            img = ImageOps.exif_transpose(raw).convert('RGBA' if kind == 'emblem' else 'RGB')
            result = io.BytesIO()
            img.save(result, format='WEBP', quality=85 if kind == 'emblem' else 78)
            if result.tell() > ART[kind][0]:
                raise ValueError(f'Размер файла {limit_text}.')
            return result.getvalue()
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError('Не удалось прочитать изображение. Нужен PNG, JPEG или WebP.') from error


def normalize_emblem(data):
    return normalize_cult_art(data, 'emblem')


def register_cults(app, db, bot, actor_key, require_member, root):
    image_slots = asyncio.Semaphore(1)

    async def scope(request):
        raw = request.match_info['chat']
        if not CHAT.fullmatch(raw) or abs(int(raw)) >= 2**52:
            raise ValueError('Культы создаются внутри группы. Открой их командой /культ.')
        chat, actor = int(raw), request[actor_key]
        member = await require_member(bot, chat, actor)
        if member.user.is_bot:
            raise ValueError('Боты не могут вступать в культы.')
        return chat, actor, member.user

    async def page(_):
        return web.FileResponse(root / 'cult.html', headers={'Cache-Control': 'no-store'})

    async def state(request):
        chat, actor, _ = await scope(request)
        return web.json_response(await db.cult_view(chat, actor, request.query.get('cult')))

    async def action(request):
        chat, actor, user = await scope(request)
        body = await request.json()
        if isinstance(body, dict) and body.get('op') in ('create', 'join'):
            await db.upsert_user(chat, actor, getattr(user, 'username', None), getattr(user, 'full_name', None) or str(actor), touch=False)
        return web.json_response(await db.cult_action(chat, actor, body))

    async def art(request):
        chat, actor, _ = await scope(request)
        ident = request.match_info['cult']
        kind = request.match_info['kind']
        read_or_write = db.cult_wallpaper if kind == 'wallpaper' else db.cult_emblem
        if request.method in ('GET', 'HEAD'):
            image = await read_or_write(chat, actor, ident)
            return web.Response(body=image, content_type='image/webp', status=200 if image else 404)
        if request.method == 'DELETE':
            return web.json_response(await read_or_write(chat, actor, ident, b''))
        await db.cult_require_art_editor(chat, actor, ident)
        max_upload, limit_text, _, _ = ART[kind]
        if request.content_length and request.content_length > max_upload:
            raise ValueError(f'Размер файла {limit_text}.')
        if request.content_type not in ('image/png', 'image/jpeg', 'image/webp'):
            raise ValueError('Выбери PNG, JPEG или WebP.')
        async with image_slots:
            data = bytearray()
            async for chunk in request.content.iter_chunked(64 * 1024):
                data.extend(chunk)
                if len(data) > max_upload:
                    raise ValueError(f'Размер файла {limit_text}.')
            image = await asyncio.to_thread(normalize_cult_art, bytes(data), kind)
            return web.json_response(await read_or_write(chat, actor, ident, image))

    app.router.add_get('/cults', page)
    base = '/api/cult/{chat}'
    app.router.add_get(base, state)
    app.router.add_post(base, action)
    asset = base + '/{kind:emblem|wallpaper}/{cult}'
    app.router.add_get(asset, art)
    app.router.add_put(asset, art)
    app.router.add_delete(asset, art)
