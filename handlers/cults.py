"""Open the cult hall or send cards from a Telegram group."""

import html
import re

from aiogram import Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from arena_links import arena_link
from telegram_common import require_member
from cults import DIRECTIONS, SIDES
from telegram_common import text_or_caption_regexp


CULT_RE = re.compile(r'^\s*[/!]?(?:культы?|cults?)(?:@(?P<bot>\w+))?(?:\s+(?P<op>позвать|набор))?[.!]?\s*$', re.I)


def create_cult_router(db, bot, username, enabled):
    router = Router(name='cults')

    def keyboard(chat, title, ident=''):
        entry = f'cult_{chat}' + (f'_{ident}' if ident else '')
        return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=title, url=arena_link(username, entry))]])

    def card(cult):
        side = SIDES[cult['side']]
        return (f'{side["mark"]} <b>{html.escape(cult["name"])}</b> · уровень {cult["level"]}\n'
                f'{side["name"]} культ · {DIRECTIONS[cult["direction"]]["name"].lower()} направление\n'
                f'Покровитель: <b>{html.escape(cult["patron"])}</b>\n'
                + ('\n<b>Догматы</b>\n' + html.escape(cult['dogmas']) if cult['dogmas'] else ''))

    @router.message(text_or_caption_regexp(CULT_RE))
    async def command(message):
        match = CULT_RE.fullmatch(message.text or message.caption or '')
        if not match or (match['bot'] and match['bot'].casefold() != username.lstrip('@').casefold()):
            return
        if not message.from_user or message.from_user.is_bot:
            return
        if message.chat.type not in ('group', 'supergroup'):
            await message.answer('У каждого чата свои культы. Напиши /культ в группе.')
            return
        op = (match['op'] or '').casefold()
        if not enabled and op == 'набор':
            return
        if not enabled:
            await message.answer('Для культов нужно подключить мини-приложение.')
            return
        chat, actor = message.chat.id, message.from_user.id
        if op == 'набор':
            # Open the listing, never publish a card or error to the group.
            try:
                ident = await db.cult_open_recruitment(chat, actor)
                if ident:
                    await bot.send_message(actor, 'Набор открыт. Культ виден в мини-приложении, в чате объявлений нет.',
                                           reply_markup=keyboard(chat, 'Открыть культ', ident))
            except (ValueError, TelegramAPIError):
                pass
            return
        try:
            if not op:
                await message.answer('✦ Культы этого чата. Основать культ, изучить гербы и догматы, открыть лавку.',
                                     reply_markup=keyboard(chat, 'Открыть культы'))
            else:
                target = message.reply_to_message and message.reply_to_message.from_user
                if not target or target.is_bot or target.id == actor:
                    raise ValueError('Напиши /культ позвать ответом на сообщение другого игрока.')
                await require_member(bot, chat, target.id)
                cult = await db.cult_invite(chat, actor, target.id)
                text = 'Тебя пригласили в культ.\n\n' + card(cult) + '\n\nПриглашение действует 24 часа.'
                markup = keyboard(chat, 'Открыть приглашение', cult['id'])
                try:
                    await bot.send_message(target.id, text, parse_mode='HTML', reply_markup=markup)
                except TelegramAPIError:
                    await message.reply_to_message.reply(text, parse_mode='HTML', reply_markup=markup)
                else:
                    await message.reply('Приглашение отправлено игроку в личку.')
        except ValueError as error:
            await message.reply(str(error), parse_mode=None)

    return router
