"""Loopback-only pharmacy preview with real inventory routes and a local chat simulator."""

import argparse
import hashlib
import hmac
import json
from pathlib import Path
import re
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
from pharmacy import MATERIALS, PRODUCTS, recipe_key
from pharmacy_stock import BOOSTS


CHAT = -100
ACTOR = 10
BUYER = 20


async def application():
    folder = tempfile.TemporaryDirectory(prefix='gnida-pharmacy-review-')
    db = Database(Path(folder.name) / 'pharmacy.sqlite3')
    await db.connect()
    await db.upsert_chat(CHAT, 'Демо · аптека')
    await db.upsert_user(CHAT, ACTOR, None, 'Испытатель')
    await db.upsert_user(CHAT, BUYER, None, 'Тестовый покупатель')
    await db.pharmacy_view(CHAT, ACTOR)
    with db.connection:
        db._add_francs_locked(CHAT, ACTOR, 120_000)
        db._add_francs_locked(CHAT, BUYER, 50_000)
        db.connection.execute('UPDATE pharmacy_players SET materials=? WHERE chat=? AND actor=?',
                              (json.dumps(dict.fromkeys(MATERIALS, 4)), CHAT, ACTOR))
        for key in BOOSTS:
            db._pharmacy_add_locked(CHAT, ACTOR, key, 45, 2, 240)
            db._pharmacy_add_locked(CHAT, ACTOR, key, 90, 1, 2500)
    token = secrets.token_urlsafe(32)

    async def member(chat, actor):
        return SimpleNamespace(status='member' if (chat, actor) == (CHAT, ACTOR) else 'left', user=SimpleNamespace(is_bot=False))

    app = create_arena_app(db, SimpleNamespace(get_chat_member=member), token)

    def preview_page(file, *, start=''):
        pairs = dict(auth_date=str(int(time.time())), user=json.dumps(dict(id=ACTOR)))
        secret = hmac.digest(b'WebAppData', token.encode(), 'sha256')
        pairs['hash'] = hmac.new(secret, '\n'.join(k+'='+v for k, v in sorted(pairs.items())).encode(), hashlib.sha256).hexdigest()
        source = (ROOT / file).read_text(encoding='utf-8').replace(
            '<script src="https://telegram.org/js/telegram-web-app.js"></script>',
            '<script>window.Telegram={WebApp:{initData:' + json.dumps(urlencode(pairs)) + ',initDataUnsafe:{start_param:'
            + json.dumps(start) + '},ready(){},expand(){}}};</script>')
        return web.Response(text=source, content_type='text/html', headers={'Cache-Control': 'no-store'})

    async def preview(_request):
        return preview_page('pharmacy.html')

    async def preview_arena(_request):
        return preview_page('index.html', start=f'menu_{CHAT}')

    async def take(request):
        body = await request.json()
        name = body.get('name') if isinstance(body, dict) else None
        if not isinstance(name, str) or len(name) > 72:
            return web.json_response({'error': 'Укажи название.'}, status=400)
        result = await db.pharmacy_take(CHAT, ACTOR, name)
        if result is None:
            return web.json_response({'error': 'Слишком рано. На человека действует пауза в 18 секунд.'}, status=429)
        return web.json_response({'html': scene_message(result), 'spent': 'story' in result})

    async def offer(request):
        body = await request.json()
        price = body.get('price')
        quality = body.get('quality')
        product = recipe_key(str(body.get('name', '')))
        lots = (await db.pharmacy_view(CHAT, ACTOR))['lots']
        lot = next((r for r in lots if r['product'] == product and r['available'] and
                    (quality is None or r['quality'] == quality)), None)
        if lot is None:
            return web.json_response({'error': 'Такой свободной дозы нет.'}, status=400)
        try:
            result = await db.pharmacy_offer(CHAT, ACTOR, BUYER, None, lot['id'], price, secrets.randbits(48))
        except ValueError as exc:
            return web.json_response({'error': str(exc)}, status=400)
        return web.json_response(result | {'name': PRODUCTS[product]['name']})

    async def resolve(request):
        body = await request.json()
        ident, accept = body.get('id'), body.get('accept')
        if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{20}', ident) or type(accept) is not bool:
            return web.json_response({'error': 'Некорректное предложение.'}, status=400)
        try:
            row = await db.pharmacy_resolve_offer(CHAT, BUYER, ident, accept)
        except ValueError as exc:
            return web.json_response({'error': str(exc)}, status=400)
        buyer = await db.pharmacy_view(CHAT, BUYER)
        count = sum(r['count'] for r in buyer['lots'] if r['product'] == row['product'] and r['quality'] == row['quality'])
        return web.json_response(dict(status=row['status'], name=PRODUCTS[row['product']]['name'],
                                      francs=buyer['francs'], count=count, quality=row['quality']))

    async def review(_request):
        return web.Response(content_type='text/html', text='''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Аптека «Без алиби» · демо</title>
<style>html{color-scheme:dark}*{box-sizing:border-box}body{height:100dvh;margin:0;background:#10191b;color:#f4f2e8;font:15px system-ui;display:flex;flex-direction:column}header{padding:10px 13px;border-bottom:1px solid #43534d}header small{color:#b7c6bb;display:block;margin-top:5px}.layout{display:grid;flex:1;min-height:0;grid-template-columns:minmax(0,2fr) minmax(295px,1fr)}iframe{display:block;border:0;width:100%;height:100%;background:#0d1518}.chat{border-left:1px solid #43534d;padding:12px;overflow:auto}form{display:grid;gap:6px}button,select{font:inherit;border:1px solid #587369;border-radius:7px;padding:7px;background:#213832;color:#edfaf1}.bubble{margin:10px 0;border-radius:10px;background:#223433;padding:10px;white-space:pre-line}.bubble i{color:#c9d1c5}.hint{font-size:.8rem;color:#bec9be;margin-bottom:10px}@media(max-width:680px){.layout{display:flex;flex-direction:column;overflow:auto}iframe{min-height:590px}.chat{overflow:visible;border:0;border-top:1px solid #43534d}}</style></head>
<body><header><b>АПТЕКА «БЕЗ АЛИБИ» · ДЕМО</b><small>Купи машинку в магазине и загрузи 2–3 компонента в её приёмник на столе. Франки, сырьё и чат тестовые.</small></header><div class="layout"><iframe src="/pharmacy-preview?entry=pharm_-100&tab=stock" title="Запасы, стол и магазин"></iframe><section class="chat"><b>Имитация чата</b><p class="hint">Запасы здесь и в мини‑аппе общие. Качество можно указать в конце команды.</p><form id="commands"><label for="dose">Препарат</label><select id="dose"><option>Мелатрахин</option><option>Некроглицин</option><option>Депрессанты</option><option>Зигацин</option><option>Мефедрон</option><option>Героин</option><option>Кокаин</option></select><label for="grade">Качество</label><select id="grade"><option value="">Автоматически</option><option value="45%">45%</option><option value="90%">90%</option></select><button>/принять</button><label for="price">Цена сделки в ₣</label><input id="price" type="number" min="1" max="10000000" value="1800">
<button type="button" id="offer">/продать тестовому игроку</button></form>
<div id="deal" class="bubble" hidden><p id="terms"></p><button type="button" id="accept">Принять за покупателя</button> <button type="button" id="cancel">Отменить</button></div>
<p><a style="color:#b5ddff" href="/pharmacy-arena-preview" target="_blank" rel="noopener">Открыть Арену → Личный персонаж</a></p><p id="bubble" class="bubble" role="status" hidden></p></section></div>
<script>
const el = id => document.getElementById(id);
const refreshStock = () => document.querySelector('iframe').contentWindow.postMessage('pharmacy-demo-stock-updated', location.origin);
const notice = (text, rich = false) => {
  const bubble = el('bubble');
  bubble.hidden = false;
  if (rich) bubble.innerHTML = text; else bubble.textContent = text;
};
const post = async (path, payload) => {
  const response = await fetch('/pharmacy-demo-' + path, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const data = await response.json();
  if (data.error) throw new Error(data.error);
  return data;
};
const name = () => el('dose').value;
let pending, busy = false;
async function run(task) {
  if (busy) return;
  busy = true;
  try { await task(); } catch (error) { notice(error.message); } finally { busy = false; }
}
el('commands').addEventListener('submit', event => {
  event.preventDefault();
  void run(async () => {
    const data = await post('take', {name: [name(), el('grade').value].filter(Boolean).join(' ')});
    notice(data.html, true);
    if (data.spent) refreshStock();
  });
});
el('offer').onclick = () => void run(async () => {
  const quality = el('grade').value ? Number(el('grade').value.slice(0,-1)) : null;
  const result = await post('offer', {name: name(), quality, price: Number(el('price').value)});
  pending = result.id;
  el('terms').textContent = result.name + ' · ' + result.quality + '% · ' + result.price + ' ₣';
  el('deal').hidden = false;
  refreshStock();
});
for (const [id, accept] of [['accept',true],['cancel',false]]) el(id).onclick = () => void run(async () => {
  if (!pending) return;
  const result = await post('resolve', {id:pending, accept});
  pending = null;
  el('deal').hidden = true;
  notice(result.status === 'sold'
    ? 'Сделка состоялась. У покупателя: ' + result.name + ' · ' + result.quality + '% ×' + result.count + '. Остаток: ' + result.francs + ' ₣.'
    : result.status === 'expired' ? 'Предложение истекло.' : 'Предложение отменено.');
  refreshStock();
});
</script></body></html>''')

    async def cleanup(_app):
        await db.close()
        folder.cleanup()

    app.router.add_get('/pharmacy-review', review)
    app.router.add_get('/pharmacy-preview', preview)
    app.router.add_get('/pharmacy-arena-preview', preview_arena)
    app.router.add_post('/pharmacy-demo-take', take)
    app.router.add_post('/pharmacy-demo-offer', offer)
    app.router.add_post('/pharmacy-demo-resolve', resolve)
    app.on_cleanup.append(cleanup)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8164)
    web.run_app(application(), host='127.0.0.1', port=parser.parse_args().port)
