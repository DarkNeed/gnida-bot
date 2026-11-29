"""Chat access and one text-only fictional scene per use."""

import html
import re

from aiogram import Router
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from arena_links import arena_link
from handlers.routes import text_or_caption_regexp


PHARMACY_RE = re.compile(r'^\s*[/!](?P<op>аптека|pharmacy|принять|takepill)(?:@(?P<bot>\w+))?(?:[ \t]+(?P<item>[^\r\n]{1,72}))?\s*$', re.I)
KINDS = {'normal': '', 'side': ' · побочка', 'rare': ' · редкий приход'}


def scene_message(result):
    if 'error' in result:
        return html.escape(result['error'])
    return (f'💊 <b>{html.escape(result["name"])}</b>{KINDS[result["kind"]]}\n\n'
            f'Партия: {html.escape(result["quality"].lower())}.\n{html.escape(result["story"])}\n\n<i>{html.escape(result["caption"])}</i>')


def create_pharmacy_router(db, username, enabled):
    router = Router(name='pharmacy')

    @router.message(text_or_caption_regexp(PHARMACY_RE))
    async def command(message):
        match = PHARMACY_RE.fullmatch(message.text or message.caption or '')
        if not match or (match['bot'] and match['bot'].casefold() != username.lstrip('@').casefold()):
            return
        if not message.from_user or message.from_user.is_bot:
            return
        if message.chat.type not in ('group', 'supergroup'):
            await message.answer('Аптечные запасы отдельные для каждого чата. Открой /аптека в группе.')
            return
        if not enabled:
            await message.answer('Аптека откроется, когда заработает мини-приложение.')
            return
        chat, actor = message.chat.id, message.from_user.id
        if match['op'].casefold() in ('аптека', 'pharmacy'):
            link = arena_link(username, f'pharm_{chat}')
            markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Открыть аптеку', url=link)]])
            await message.reply('💊 Аптека «Без алиби» · запасы, рабочий стол и магазин.\nПример: /принять Совестин', reply_markup=markup)
            return
        result = await db.pharmacy_take(chat, actor, match['item'] or '', message_id=message.message_id)
        if result is not None:
            await message.reply(scene_message(result), parse_mode='HTML')

    return router
