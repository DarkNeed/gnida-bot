"""Chat access and one text-only fictional scene per use."""

import html
import re

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from arena_links import arena_link
from handlers.routes import text_or_caption_regexp
from pharmacy import PRODUCTS, recipe_key, take_choice


PHARMACY_RE = re.compile(r'^\s*[/!](?P<op>аптека|pharmacy|принять|takepill|продать)(?:@(?P<bot>\w+))?(?:[ \t]+(?P<item>[^\r\n]{1,72}))?\s*$', re.I)
OFFER_RE = re.compile(r'^pharmsale:([0-9a-f]{20}):([ac])$')
KINDS = {'normal': '', 'side': ' · побочка', 'rare': ' · редкий приход'}


def scene_message(result):
    if 'error' in result:
        return html.escape(result['error'])
    icon = '🎵' if result.get('product') == 'amphetamine' else '💊'
    title = f'{icon} <b>{html.escape(result["name"])}</b>'
    story = html.escape(result['story'])
    if not result['caption']:
        return f'{title}\n\n{story}'
    return (f'{title}{KINDS[result["kind"]]}\n\n'
            f'Партия: {result["quality"]}%.\n{story}\n\n<i>{html.escape(result["caption"])}</i>')


async def sell_command(db, message, argument):
    target = getattr(getattr(message, 'reply_to_message', None), 'from_user', None)
    terms = re.fullmatch(r'(.+?)[ \t]+([1-9][0-9]{0,7})', (argument or '').strip())
    if not target or target.is_bot or target.id == message.from_user.id or not terms:
        await message.reply('Для сделки ответь покупателю: /продать Мелатрахин 1800. Продать аптеке можно в запасах /аптека.')
        return
    item, price = terms[1], int(terms[2])
    _, _, ident = take_choice(item)
    product = recipe_key(item) if ident is None else None
    if product is None and ident is None:
        await message.reply('Укажи название аптечного препарата или номер партии: /продать #42 1800.')
        return
    chat, seller, buyer = message.chat.id, message.from_user.id, target.id
    try:
        offer = await db.pharmacy_offer(chat, seller, buyer, product, ident, price, message.message_id)
    except ValueError as exc:
        await message.reply(str(exc))
        return
    if not offer:
        return
    if 'choices' in offer:
        options = '\n'.join(f'#{lot["id"]} · {lot["quality"]}% · {lot["available"]} шт.' for lot in offer['choices'])
        await message.reply(f'Выбери партию и ответь покупателю ещё раз: /продать #номер {price}\n\n{options}')
        return
    ident = offer['id']
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text='Принять', callback_data=f'pharmsale:{ident}:a'),
        InlineKeyboardButton(text='Отменить', callback_data=f'pharmsale:{ident}:c'),
    ]])
    name = html.escape(PRODUCTS[offer['product']]['name'])
    recipient = html.escape(getattr(target, 'full_name', '') or 'покупатель')
    try:
        await message.reply(f'💊 {name} · {offer["quality"]}% · 1 шт.\nЦена: <b>{price} ₣</b>.\n'
                            f'Для {recipient}. Предложение действует 10 минут.', parse_mode='HTML', reply_markup=markup)
    except Exception:
        await db.pharmacy_resolve_offer(chat, seller, ident, False)
        raise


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
            await message.reply('💊 Аптека «Без алиби» · запасы, рабочий стол и магазин.\nПример: /принять Мелатрахин', reply_markup=markup)
            return
        if match['op'].casefold() == 'продать':
            await sell_command(db, message, match['item'])
            return
        result = await db.pharmacy_take(chat, actor, match['item'] or '', message_id=message.message_id)
        if result is not None:
            await message.reply(scene_message(result), parse_mode='HTML')

    @router.callback_query(F.data.regexp(OFFER_RE))
    async def sale(callback):
        match = OFFER_RE.fullmatch(callback.data or '')
        message = callback.message
        if not match or not message or message.chat.type not in ('group', 'supergroup'):
            await callback.answer('Предложение недоступно.', show_alert=True)
            return
        try:
            row = await db.pharmacy_resolve_offer(message.chat.id, callback.from_user.id, match[1], match[2] == 'a')
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        status = {'sold': 'Сделка состоялась.', 'expired': 'Срок предложения истёк.', 'cancelled': 'Предложение отменено.'}[row['status']]
        await callback.answer(status)
        try:
            await callback.bot.edit_message_text(
                f'💊 {PRODUCTS[row["product"]]["name"]} · {row["quality"]}% · {row["price"]} ₣\n{status}',
                chat_id=message.chat.id, message_id=message.message_id)
        except TelegramBadRequest:
            # Telegram can no longer edit a deleted message or an already resolved offer.
            pass

    return router
