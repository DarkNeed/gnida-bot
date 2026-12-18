import asyncio
import json
import secrets
import shutil
import sqlite3
import subprocess
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

from arena_web import create_arena_app, menu_view
from handlers.pharmacy import create_pharmacy_router, scene_message
from pharmacy import MACHINES, MATERIALS, PRICES, _reviewed_scenes, product_for
from pharmacy_lab import challenge_for, initial, step, verdict
from pharmacy_stock import BOOSTS, PharmacyStockMixin, _price, batch_buyback, boost_for, set_pharmacy_boost
import test_arena


class PharmacyTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown = test_arena.ArenaStoreTests.asyncTearDown
    chat = -100

    async def asyncSetUp(self):
        await test_arena.ArenaStoreTests.asyncSetUp(self)
        await self.db.pharmacy_view(self.chat, 10)
        with self.db.connection:
            self.db.connection.execute('UPDATE pharmacy_players SET materials=? WHERE chat=? AND actor=10',
                                       (json.dumps(dict.fromkeys(MATERIALS, 4)), self.chat))
            self.db.connection.executemany('INSERT INTO pharmacy_machines VALUES(?,?,?)', ((self.chat, 10, m) for m in MACHINES))

    async def start(self, machine, parts, actor=10):
        return await self.db.pharmacy_action(self.chat, actor, {'op':'start','machine':machine,'parts':parts})

    @staticmethod
    def simulate(challenge, use=True):
        model = initial(challenge)
        previous = False
        events = []
        for tick in range(1, challenge['limit'] + 1):
            held = False
            if use and tick >= challenge['prep']:
                if challenge['mode'] == 'heat':
                    middle = (model['low'] + model['high']) // 2 if model['low'] else challenge['centers'][0]
                    held = model['value'] + 2 * model['speed'] < middle
                else:
                    cycle = (tick - challenge['prep']) // challenge['cycle']
                    held = cycle < 3 and (cycle != model['cycle'] or (not model['closed'] and model['value'] < challenge['centers'][cycle] - 18))
            if tick >= challenge['prep'] and held != previous:
                previous = held
                events.append([tick, held])
            step(challenge, model, held)
            if model['done']:
                break
        return dict(ticks=model['tick'], input=events), model

    async def test_loading_consumes_stock_only_once_and_press_cannot_double_grant(self):
        parts = ['label','powder','paste']
        first, second = await asyncio.gather(*(self.start('press', parts) for _ in range(2)))
        stage = first['stage']
        self.assertEqual(stage['id'], second['stage']['id'])
        self.assertEqual(stage['parts'], parts)
        self.assertEqual(first['stock']['powder'], 3)
        self.assertNotEqual(product_for('press', parts), product_for('press', ['paste','powder','label']))
        with self.assertRaisesRegex(ValueError, 'купи'):
            await self.start('press', parts, actor=20)
        with self.assertRaisesRegex(ValueError, 'текущую'):
            await self.start('press', list(reversed(parts)))
        proof, _ = self.simulate(stage)
        with self.assertRaisesRegex(ValueError, 'партия уже сменилась'):
            await self.db.pharmacy_action(self.chat, 20, {'op': 'finish', 'id': stage['id'], 'proof': proof})
        request = {'op': 'finish', 'id': stage['id'], 'proof': proof}
        with patch('pharmacy.time.time', return_value=stage['started']+20):
            result = await self.db.pharmacy_action(self.chat, 10, request)
            again = await self.db.pharmacy_action(self.chat, 10, request)
        receipt = result['result']
        self.assertEqual(receipt, again['result'])
        self.assertEqual((receipt['product'], receipt['machine'], receipt['parts']), ('heroin', 'press', parts))
        self.assertIn(receipt['count'], (2, 3))
        self.assertGreater(receipt['quality'], 30)
        self.assertLessEqual(receipt['quality'], 62)
        self.assertEqual(sum(r['count'] for r in again['lots']), receipt['count'])
        self.assertEqual(sum(r['buyback'] * r['count'] for r in again['lots']), receipt['buyback'])
        self.assertEqual(result['discoveries'][0]['parts'], parts)
        self.assertIsNone(again['stage'])
        self.assertEqual((await self.db.pharmacy_view(-200, 10))['lots'], [])

    async def test_heat_validates_elapsed_and_keeps_rough_results(self):
        created = await self.start('heat', ['syrup','label'])
        stage = created['stage']
        proof, result = self.simulate(stage)
        payload = dict(op='finish', id=stage['id'], proof=proof)
        with self.assertRaisesRegex(ValueError, 'не могла закончить'):
            await self.db.pharmacy_action(self.chat, 10, payload)
        self.assertEqual(result['progress'], stage['goal'])
        self.assertLess(result['tick'], stage['limit'])
        with patch('pharmacy.time.time', return_value=stage['started']+21):
            closed = await self.db.pharmacy_action(self.chat,10,payload)
        self.assertGreaterEqual(closed['result']['quality'], 60)
        self.assertLessEqual(closed['result']['quality'], 68)
        stalled, model = self.simulate(stage, use=False)
        self.assertEqual(model['progress'], 0)
        self.assertEqual(verdict(stage, stalled, 21_000), 'rough')
        self.assertEqual(verdict(stage, stalled, 21_000, precision=True), 0)
        with self.assertRaisesRegex(ValueError, 'запись удержаний'):
            verdict(stage, dict(ticks=stage['limit'], input=[[stage['prep'],True],[stage['prep'],False]]), 21000)

    @unittest.skipUnless(shutil.which('node'), 'Node is needed for replay parity')
    def test_workshop_simulations_match_exactly(self):
        samples = [challenge_for(mode, parts, material_cost=sum(PRICES[part] for part in parts))
                   for mode in MACHINES for parts in (['paste','label'], ['ampoule','noise','label'])]
        cases = []
        expected = []
        for c in samples:
            for use in (True, False):
                proof, result = self.simulate(c,use)
                cases.append(dict(challenge=c, proof=proof))
                expected.append(result)
        run = '''require('./webapp/pharmacy-lab.js'); const cases=JSON.parse(require('node:fs').readFileSync(0,'utf8')); console.log(JSON.stringify(cases.map(({challenge:c,proof})=>{const m=PharmacyLab.initial(c), changes=new Map(proof.input);let held=false;for(let t=1;t<=proof.ticks;t++){if(changes.has(t))held=changes.get(t);PharmacyLab.step(c,m,held);}return m;})));'''
        result = subprocess.run(['node','-e',run], input=json.dumps(cases), capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout),expected)

    async def test_text_scene_consumes_rough_first_and_quietly_deduplicates(self):
        await self.db.pharmacy_view(self.chat, 10)
        with self.db.connection:
            self.db.connection.execute('UPDATE pharmacy_players SET doses=? WHERE chat=? AND actor=?',
                (json.dumps(dict(melatrakhin=dict(rough=2,clean=3))), self.chat, 10))
        now = time.time()
        with patch('pharmacy.random.SystemRandom') as rng, patch('pharmacy.time.time', return_value=now):
            rng.return_value.randrange.return_value = 30
            rng.return_value.choices.side_effect = lambda items, **_kw: items[:1]
            result = await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=10)
            self.assertEqual(result['kind'], 'side')
            self.assertEqual(result['quality'], 25)
            self.assertIn('<i>', scene_message(result))
            self.assertNotIn('Картинка:', scene_message(result))
            self.assertIsNone(await self.db.pharmacy_take(self.chat, 20, 'Мелатрахин', message_id=11))
            self.assertIsNone(await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=12))
            with patch('pharmacy.time.time', return_value=now+20):
                self.assertIsNone(await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=10))
                other = await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=13)
            self.assertNotEqual(result['story'], other['story'])
        self.assertEqual([(r['quality'], r['count']) for r in (await self.db.pharmacy_view(self.chat,10))['lots']], [(85, 3)])

    async def test_mobile_route_auth_and_telegram_commands(self):
        async with TestClient(TestServer(create_arena_app(self.db, self.bot, test_arena.TOKEN))) as client:
            self.assertEqual((await client.get('/pharmacy')).status, 200)
            for key in (*BOOSTS,'amphetamine'):
                version = 'v1' if key in ('cocaine','amphetamine') else 'v2'
                response = await client.get(f'/static/assets/pharmacy/products/{key}-{version}.webp')
                self.assertEqual(response.status, 200)
                self.assertEqual(response.content_type, 'image/webp')
                await response.read()
            self.assertEqual((await client.get('/api/pharmacy/-100')).status, 400)
            headers = {'X-Telegram-Init-Data': test_arena.signed(10, int(time.time()))}
            response = await client.post('/api/pharmacy/-100', headers=headers, json=dict(op='start',machine='heat',parts=['powder','label']))
            self.assertEqual(response.status, 200, await response.text())
            self.assertEqual((await response.json())['stage']['mode'], 'heat')
        handler = create_pharmacy_router(self.db, 'TestBot', True).message.handlers[0].callback
        message = SimpleNamespace(text='/аптека',caption=None,chat=SimpleNamespace(type='supergroup',id=self.chat),
                                  from_user=SimpleNamespace(id=10,is_bot=False),message_id=10,reply=AsyncMock())
        await handler(message)
        markup = message.reply.await_args.kwargs['reply_markup']
        self.assertTrue(markup.inline_keyboard[0][0].url.endswith('pharm_-100'))
        message.text = '/принять Совестин'
        message.message_id = 11
        await handler(message)
        self.assertIn('закончился', message.reply.await_args.args[0])

    async def test_exact_shop_prices_transaction_and_retry(self):
        actor = 20
        self.assertEqual(min(PRICES.values()), 30)
        self.assertEqual(max(PRICES.values()), 15000)
        empty = await self.db.pharmacy_view(self.chat, actor)
        self.assertEqual(empty['stock']['ampoule'], 0)
        self.assertEqual(len(empty['components']), 10)
        with self.db.connection:
            self.db._add_francs_locked(self.chat, actor, 15100)
        payload = dict(op='buy', item='ampoule', quantity=1, nonce=secrets.token_hex(16), price=30)
        bought, retry = await asyncio.gather(*(self.db.pharmacy_action(self.chat, actor, payload) for _ in range(2)))
        self.assertEqual(bought['result']['cost'], 15000)
        self.assertEqual((retry['stock']['ampoule'], retry['francs']), (1, 100))
        with self.assertRaisesRegex(ValueError, 'уже использован'):
            await self.db.pharmacy_action(self.chat, actor, dict(payload, item='label'))
        with self.assertRaisesRegex(ValueError, 'Не хватает франков'):
            await self.db.pharmacy_action(self.chat, actor, dict(payload, nonce=secrets.token_hex(16)))
        response = await self.db.pharmacy_action(self.chat, actor, dict(payload, item='label', quantity=2, nonce=secrets.token_hex(16)))
        self.assertEqual((response['stock']['label'], response['francs']), (2, 40))

    async def test_buy_machines_once_and_use_rare_components_on_the_right_machine(self):
        actor=20
        with self.db.connection:
            self.db._add_francs_locked(self.chat,actor,5000)
        payload = dict(op='buy',item='press',quantity=1,nonce=secrets.token_hex(16))
        first = await self.db.pharmacy_action(self.chat,actor,payload)
        self.assertTrue(first['machines']['press']['owned'])
        same = await self.db.pharmacy_action(self.chat,actor,payload)
        self.assertEqual(same['francs'], 1200)
        with self.assertRaisesRegex(ValueError,'только один раз'):
            await self.db.pharmacy_action(self.chat,actor,dict(payload,nonce=secrets.token_hex(16)))
        self.assertEqual(product_for('press',['ampoule','wax']), 'heroin')
        self.assertEqual(product_for('heat',['fridge','wax']), 'necroglycine')
        self.assertEqual({product_for(m, [c, 'label']) for m in MACHINES for c in ['paste','powder','syrup']},
                         set(BOOSTS) - {'cocaine'})
        self.assertEqual(product_for('heat', ['syrup', 'label', 'powder']), 'cocaine')
        self.assertEqual(product_for('heat', ['powder', 'syrup']), 'necroglycine')
        self.assertEqual(product_for('press', ['syrup', 'powder']), 'zigacin')

    async def test_amphetamine_craft_and_one_poem_without_combat_bonus(self):
        from pharmacy_amphetamine import SONGS
        parts=['syrup','label','paste']
        self.assertEqual(product_for('press',parts),'amphetamine')
        self.assertEqual(product_for('press',list(reversed(parts))),'depressants')
        stage=(await self.start('press',parts))['stage']
        proof,_=self.simulate(stage)
        with patch('pharmacy.time.time',return_value=stage['started']+21):
            crafted=await self.db.pharmacy_action(self.chat,10,dict(op='finish',id=stage['id'],proof=proof))
            self.assertEqual(crafted['result']['product'],'amphetamine')
            self.assertIsNone(crafted['lots'][0]['bonus'])
            handler=create_pharmacy_router(self.db,'TestBot',True).message.handlers[0].callback
            message=SimpleNamespace(text='/принять Амфетамин',caption=None,chat=SimpleNamespace(type='supergroup',id=self.chat),
                                    from_user=SimpleNamespace(id=10,is_bot=False),message_id=23,reply=AsyncMock())
            await handler(message)
            message.reply.assert_awaited_once()
            title,story=message.reply.await_args.args[0].split('\n\n',1)
            self.assertIn('Амфетамин',title)
            self.assertIn(story,{verse for _,_,verse,_ in SONGS})
            self.assertIsNone(self.db._pharmacy_boost_locked(10))

    async def test_journal_repeats_old_recipe_without_changing_manual_crafting(self):
        parts=['syrup','label','paste']
        payload=dict(op='start',machine='press',parts=parts,repeat_product='zigacin')
        before=(await self.db.pharmacy_view(self.chat,10))['stock']
        with self.assertRaisesRegex(ValueError,'журнале'):
            await self.db.pharmacy_action(self.chat,10,payload)
        self.assertEqual((await self.db.pharmacy_view(self.chat,10))['stock'],before)
        with self.db.connection:
            self.db.connection.execute('INSERT INTO pharmacy_discoveries VALUES(?,?,?,?,?,?,?)',
                (self.chat,10,'press',json.dumps(parts,separators=(',',':')),'zigacin',75,time.time()))
        stage=(await self.db.pharmacy_action(self.chat,10,payload))['stage']
        retry=(await self.db.pharmacy_action(self.chat,10,payload))['stage']
        self.assertEqual(retry['id'],stage['id'])
        self.assertEqual((await self.start('press',parts))['stage']['id'],stage['id'])
        proof,_=self.simulate(stage)
        with patch('pharmacy.time.time',return_value=stage['started']+21):
            result=await self.db.pharmacy_action(self.chat,10,dict(op='finish',id=stage['id'],proof=proof))
            self.assertEqual(result['result']['product'],'zigacin')
            next_stage=(await self.start('press',parts))['stage']
        self.assertNotEqual(next_stage['id'],stage['id'])
        self.assertEqual(self.db.connection.execute('SELECT recipe FROM pharmacy_batches WHERE chat=? AND actor=?',(self.chat,10)).fetchone()[0],
                         'amphetamine')

    def test_amphetamine_catalog_has_66_distinct_multiline_verses(self):
        from pharmacy import _scene
        from pharmacy_amphetamine import SONGS

        self.assertEqual(len(SONGS),66)
        self.assertEqual(len({story for _,_,story,_ in SONGS}),66)
        self.assertEqual({kind for _,kind,_,_ in SONGS},{'normal','side','rare'})
        for strength,kind,story,caption in SONGS:
            self.assertIn(strength,range(1,6))
            self.assertGreaterEqual(len(story.splitlines()),4)
            self.assertFalse(caption)
            self.assertLess(len(scene_message(dict(product='amphetamine',name='Амфетамин',story=story,caption=caption))),4096)
        for quality in (0,50,100):
            previous,_,story,_=_scene('amphetamine',quality,None)
            next_tag,_,next_story,_=_scene('amphetamine',quality,previous)
            self.assertNotEqual(previous,next_tag)
            self.assertNotEqual(story,next_story)

    async def test_cocaine_craft_and_one_chat_message_for_magic_boost(self):
        stage = (await self.start('heat', ['syrup', 'powder']))['stage']
        self.assertEqual(stage['material_cost'], 1020)
        proof, _ = self.simulate(stage)
        with patch('pharmacy.time.time', return_value=stage['started'] + 21):
            finished = await self.db.pharmacy_action(self.chat, 10, dict(op='finish', id=stage['id'], proof=proof))
        self.assertEqual(finished['result']['product'], 'cocaine')
        self.assertEqual(finished['lots'][0]['bonus']['label'], 'Магическая атака')
        await self.seed_lot(product='cocaine', quality=70)

        before = (await menu_view(self.db, 1, 10))['personal']
        handler = create_pharmacy_router(self.db, 'TestBot', True).message.handlers[0].callback
        message = SimpleNamespace(text='/принять Кокаин 70%', caption=None,
            chat=SimpleNamespace(type='supergroup', id=self.chat),
            from_user=SimpleNamespace(id=10, is_bot=False), message_id=10, reply=AsyncMock())
        now = time.time()
        with patch('pharmacy.time.time', return_value=now):
            await handler(message)
            message.reply.assert_awaited_once()
            notice = message.reply.await_args.args[0]
            self.assertTrue(notice.startswith('💊 <b>Кокаин</b>\n\n'))
            self.assertEqual(notice.count('\n\n'), 2)
            self.assertNotIn('Магическая атака', notice)
            self.assertNotIn('Партия:', notice)
            self.assertNotIn('<i>', notice)
            after = (await menu_view(self.db, 1, 10))['personal']
            self.assertEqual(after['pharmacy_boost']['percent'], 11)
            self.assertEqual(after['pharmacy_boost']['until'], now + 2034)
            self.assertGreater(after['stats']['magic_attack'], before['stats']['magic_attack'])
            self.assertEqual(after['stats']['physical_attack'], before['stats']['physical_attack'])
            pve = await self.db.arena_wasteland(1, 10)
            self.assertEqual(json.loads(pve['state_json'])['sides']['a']['pharmacy_boost']['stat'], 'magic_attack')

    async def test_take_with_named_grade_only_spends_that_grade(self):
        with self.db.connection:
            self.db.connection.execute('UPDATE pharmacy_players SET doses=? WHERE chat=? AND actor=10',
                                       (json.dumps(dict(sovestin=dict(clean=1, rough=2))), self.chat))
        result = await self.db.pharmacy_take(self.chat, 10, 'Совестин чистый', message_id=44)
        self.assertEqual(result['quality'], 85)
        self.assertIn('Партия: 85%', scene_message(result))
        state = await self.db.pharmacy_view(self.chat, 10)
        self.assertEqual([(r['quality'], r['count']) for r in state['lots']], [(25, 2)])
        with patch('pharmacy.time.time', return_value=time.time()+20):
            result = await self.db.pharmacy_take(self.chat, 10, 'Совестин чистый', message_id=45)
        self.assertIn('Нет свободной дозы', result['error'])

    async def seed_lot(self, product='mephedrone', quality=90, count=1, cost=1000, actor=10):
        with self.db.connection:
            self.db._pharmacy_add_locked(self.chat, actor, product, quality, count, cost)
        return next(r for r in (await self.db.pharmacy_view(self.chat, actor))['lots'] if r['product'] == product and r['quality'] == quality)

    async def test_buyback_debits_one_unit_and_credit_is_idempotent(self):
        lot = await self.seed_lot(count=2, quality=80)
        payload = dict(op='sell', id=lot['id'], nonce=secrets.token_hex(16))
        result, again = await asyncio.gather(*(self.db.pharmacy_action(self.chat, 10, payload) for _ in range(2)))
        self.assertEqual(result['result'], again['result'])
        self.assertEqual((again['francs'], again['lots'][0]['count']), (300, 1))
        with self.assertRaisesRegex(ValueError, 'Нет свободной'):
            await self.db.pharmacy_action(-200, 10, payload)

    async def test_batch_buyback_is_atomic_and_preserves_reserved_doses(self):
        lot = await self.seed_lot(count=4, quality=80)
        offer = await self.db.pharmacy_offer(self.chat, 10, 20, None, lot['id'], 250, 5)
        payload = dict(op='sell', id=lot['id'], nonce=secrets.token_hex(16), quantity=3, cost=9_000)
        for bad in (True, -1, 0, '3'):
            with self.assertRaisesRegex(ValueError, 'количество'):
                await self.db.pharmacy_action(self.chat, 10, dict(payload, quantity=bad))
        with self.assertRaisesRegex(ValueError, 'Число свободных доз'):
            await self.db.pharmacy_action(self.chat, 10, dict(payload, quantity=4))
        result, replay = await asyncio.gather(*(self.db.pharmacy_action(self.chat, 10, payload) for _ in range(2)))
        self.assertEqual(result['result'], dict(sold=lot['id'], quantity=3, cost=900))
        self.assertEqual(replay['result'], result['result'])
        self.assertEqual((replay['francs'], replay['lots'][0]['count'], replay['lots'][0]['available']), (900,1,0))
        with self.assertRaisesRegex(ValueError, 'уже использован'):
            await self.db.pharmacy_action(self.chat, 10, dict(payload, quantity=1))
        with self.db.connection:
            self.db._add_francs_locked(self.chat, 20, 250)
        self.assertEqual((await self.db.pharmacy_resolve_offer(self.chat, 20, offer['id'], True))['status'], 'sold')
        self.assertEqual((await self.db.pharmacy_view(self.chat, 10))['lots'], [])

    async def test_trade_reserves_and_accepts_atomically_only_for_buyer(self):
        lot = await self.seed_lot()
        proposal = await self.db.pharmacy_offer(self.chat, 10, 20, None, lot['id'], 200, 5)
        ident = proposal['id']
        self.assertIsNone(await self.db.pharmacy_offer(self.chat, 10, 20, None, lot['id'], 200, 5))
        reserved = (await self.db.pharmacy_view(self.chat, 10))['lots'][0]
        self.assertEqual((reserved['count'], reserved['available']), (1, 0))
        with self.assertRaisesRegex(ValueError, 'Нет свободной'):
            await self.db.pharmacy_action(self.chat, 10, dict(op='sell', id=lot['id'], nonce=secrets.token_hex(16)))
        self.assertIn('Нет свободной', (await self.db.pharmacy_take(self.chat, 10, f'#{lot["id"]}'))['error'])
        for chat, buyer in [(self.chat, 30), (self.chat, 10), (-200, 20)]:
            with self.assertRaisesRegex(ValueError, 'не для тебя'):
                await self.db.pharmacy_resolve_offer(chat, buyer, ident, True)
        with self.assertRaisesRegex(ValueError, 'не хватает'):
            await self.db.pharmacy_resolve_offer(self.chat, 20, ident, True)
        self.assertFalse((await self.db.pharmacy_view(self.chat, 20))['lots'])
        with self.db.connection:
            self.db._add_francs_locked(self.chat, 20, 300)
        accepted = await asyncio.gather(*(self.db.pharmacy_resolve_offer(self.chat, 20, ident, True) for _ in range(2)))
        self.assertEqual([r['status'] for r in accepted], ['sold', 'sold'])
        seller, buyer = [await self.db.pharmacy_view(self.chat, a) for a in (10, 20)]
        self.assertEqual((seller['francs'], buyer['francs'], seller['lots']), (200, 100, []))
        self.assertEqual((buyer['lots'][0]['quality'], buyer['lots'][0]['count']), (90, 1))
        boost = boost_for('mephedrone', 90, 0)
        self.assertEqual(buyer['lots'][0]['bonus'],
                         dict(label=boost['label'], percent=boost['percent'], duration_seconds=boost['until']))

    async def test_offer_timeout_and_selection_do_not_remove_doses(self):
        lot = await self.seed_lot()
        await self.seed_lot(quality=65)
        choose = await self.db.pharmacy_offer(self.chat, 10, 20, 'mephedrone', None, 210, 5)
        self.assertEqual([l['quality'] for l in choose['choices']], [65, 90])
        offer = await self.db.pharmacy_offer(self.chat, 10, 20, None, lot['id'], 210, 6)
        with patch('pharmacy_stock.time.time', return_value=time.time()+601):
            reply = await self.db.pharmacy_resolve_offer(self.chat, 20, offer['id'], True)
            self.assertEqual(reply['status'], 'expired')
            self.assertEqual([r['available'] for r in (await self.db.pharmacy_view(self.chat, 10))['lots']], [1, 1])

    async def test_telegram_sale_command_and_button_use_reply_target(self):
        lot = await self.seed_lot()
        with self.db.connection:
            self.db._add_francs_locked(self.chat, 20, 1800)
        router = create_pharmacy_router(self.db, 'TestBot', True)
        message = SimpleNamespace(text=f'/продать #{lot["id"]} 1800', caption=None,
            chat=SimpleNamespace(type='supergroup', id=self.chat),
            from_user=SimpleNamespace(id=10, is_bot=False),
            reply_to_message=SimpleNamespace(from_user=SimpleNamespace(id=20, is_bot=False, full_name='Покупатель')),
            message_id=5, reply=AsyncMock())
        await router.message.handlers[0].callback(message)
        markup = message.reply.await_args.kwargs['reply_markup']
        self.assertIn('90%', message.reply.await_args.args[0])
        self.assertNotIn('Скорость', message.reply.await_args.args[0])
        click = SimpleNamespace(message=message, from_user=SimpleNamespace(id=20), answer=AsyncMock(),
            data=markup.inline_keyboard[0][0].callback_data, bot=SimpleNamespace(edit_message_text=AsyncMock()))
        await router.callback_query.handlers[0].callback(click)
        click.answer.assert_awaited_with('Сделка состоялась.')
        self.assertEqual((await self.db.pharmacy_view(self.chat, 20))['lots'][0]['quality'], 90)

    async def test_pvp_pve_snapshot_and_arena_only_description(self):
        await self.seed_lot()
        now = time.time()
        before = await menu_view(self.db, 1, 10)
        reply = await self.db.pharmacy_take(self.chat, 10, 'Мефедрон 90%')
        self.assertFalse({'boost', 'stat', 'percent', 'until'} & reply.keys())
        self.assertNotIn('Скорость +', scene_message(reply))
        menu = await menu_view(self.db, 1, 10)
        effect = menu['personal']['pharmacy_boost']
        self.assertEqual(effect['stat'], 'speed')
        self.assertGreater(menu['personal']['stats']['speed'], before['personal']['stats']['speed'])
        pvp = await test_arena.ArenaStoreTests.duel(self)
        state = json.loads(pvp['state_json'])
        self.assertEqual(state['sides']['a']['pharmacy_boost']['quality'], 90)
        self.assertNotIn('pharmacy_boost', state['sides']['b'])
        with patch('pharmacy_stock.time.time', return_value=effect['until']+1):
            self.assertIsNone((await self.db.arena_menu(1, 10))['personal']['pharmacy_boost'])
            stored = self.db.connection.execute('SELECT state_json FROM arena_battles WHERE token=?', (pvp['token'],)).fetchone()[0]
            self.assertEqual(json.loads(stored)['sides']['a']['pharmacy_boost']['quality'], 90)
        await self.db.arena_action(pvp['token'], 10, pvp['revision'], 'surrender')
        pve = await self.db.arena_wasteland(1, 10)
        self.assertEqual(json.loads(pve['state_json'])['sides']['a']['pharmacy_boost']['quality'], 90)
        await self.db.arena_action(pve['token'], 10, pve['revision'], 'surrender')
        raid = await self.db.arena_raid_create(1, 10, 'lei_heng', silent=True)
        raid = await self.db.arena_raid_setup(raid['token'], 10, 'start')
        self.assertEqual(json.loads(raid['data_json'])['players']['10']['fighter']['pharmacy_boost']['quality'], 90)
        self.assertGreater(effect['until'], now)

    def test_press_imperfect_release_has_lower_quality_even_with_three_hits(self):
        challenge = challenge_for('press', ['ampoule', 'ampoule'], material_cost=30_000)
        proof, _ = self.simulate(challenge)
        trial = dict(proof, input=[event.copy() for event in proof['input']])
        trial['input'][1][0] -= 1
        self.assertEqual(verdict(challenge, trial, 20_000), 'clean')
        self.assertEqual(verdict(challenge, proof, 20_000, precision=True), 1)
        self.assertLess(verdict(challenge, trial, 20_000, precision=True), 1)

    def test_batch_return_matches_break_even_and_caps(self):
        for cost, net50, net85, net100 in ((60,-9,11,21), (830,-130,145,291), (7800,-1226,530,1060),
                                             (15030,-2362,1253,2506), (45000,-7071,2000,4000)):
            self.assertEqual([batch_buyback(cost,p)-cost for p in (.5,.7,.85,1)], [net50,0,net85,net100])
            self.assertEqual(batch_buyback(cost, 0), (45*cost+50)//100)

    def test_old_lot_migration_preserves_quote(self):
        conn = sqlite3.connect(':memory:')
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        conn.executescript('''
            CREATE TABLE pharmacy_lots(id INTEGER PRIMARY KEY, chat INTEGER, actor INTEGER,
                product TEXT, quality INTEGER, count INTEGER, unit_cost INTEGER);
            INSERT INTO pharmacy_lots VALUES(1,-100,10,'mephedrone',80,2,1000);
        ''')
        PharmacyStockMixin._connect_pharmacy_stock(SimpleNamespace(connection=conn))
        PharmacyStockMixin._connect_pharmacy_stock(SimpleNamespace(connection=conn))
        row = conn.execute('SELECT * FROM pharmacy_lots').fetchone()
        self.assertEqual((row['id'], row['count'], row['buyback'], _price(row)), (1,2,-1,300))

    async def test_premium_stage_is_server_priced_and_payout_survives_trade(self):
        parts=['ampoule','label']
        created = await self.db.pharmacy_action(self.chat,10,dict(op='start', machine='press', parts=parts, material_cost=0))
        stage = created['stage']
        self.assertEqual((stage['material_cost'], stage['difficulty'], stage['width']), (15030, 1, 42))
        proof, _ = self.simulate(stage)
        with patch('pharmacy.time.time', return_value=stage['started']+20):
            done=await self.db.pharmacy_action(self.chat,10,dict(op='finish',id=stage['id'],proof=proof,buyback=1))
        self.assertEqual((done['result']['precision'],done['result']['quality'],done['result']['buyback']), (100,79,17536))
        self.assertEqual(sum(r['buyback'] * r['count'] for r in done['lots']), 17536)
        self.assertEqual(sorted((r['count'],r['buyback']) for r in done['lots']), [(1,5846),(2,5845)])
        lot=next(r for r in done['lots'] if r['buyback']==5846)
        with self.db.connection:
            self.db._add_francs_locked(self.chat, 20, 10)
        offer=await self.db.pharmacy_offer(self.chat,10,20,None,lot['id'],10,5)
        await self.db.pharmacy_resolve_offer(self.chat,20,offer['id'],True)
        bought=(await self.db.pharmacy_view(self.chat,20))['lots'][0]
        self.assertEqual(bought['buyback'],5846)
        sold=await self.db.pharmacy_action(self.chat,20,dict(op='sell',id=bought['id'],nonce=secrets.token_hex(16)))
        self.assertEqual((sold['francs'],sold['lots']),(5846,[]))

    def test_expensive_heat_has_narrower_zone_but_can_still_finish(self):
        parts=['ampoule','label']
        stages=[challenge_for('heat',parts,material_cost=cost) for cost in (830,7800,15030)]
        self.assertEqual([s['width'] for s in stages], [68,59,46])
        self.assertEqual([s['goal'] for s in stages], [140,148,158])
        proof, model=self.simulate(stages[-1])
        self.assertEqual(model['progress'], stages[-1]['goal'])
        self.assertGreaterEqual(verdict(stages[-1],proof,21_000,precision=True), .85)

    def test_quality_and_single_hp_snapshot(self):
        scenes = _reviewed_scenes()
        self.assertEqual({k: len(v) for k, v in scenes.items()}, dict.fromkeys(BOOSTS, 30) | {'cocaine': 40})
        self.assertEqual(len({story for _, _, story, _ in scenes['cocaine']}), 40)
        for strength, kind, story, caption in scenes['cocaine']:
            self.assertIn(strength, range(1, 6))
            self.assertIn(kind, ('normal', 'side'))
            self.assertEqual(story.count('\n\n'), 1)
            self.assertFalse(caption)
        for key in BOOSTS:
            low, high = (boost_for(key, q, 0) for q in (10, 95))
            self.assertLess(low['percent'], high['percent'])
            self.assertLess(low['until'], high['until'])
        fighter = dict(hp=60, stats=dict(max_hp=100, speed=10))
        set_pharmacy_boost(fighter, boost_for('heroin', 100, 0))
        self.assertEqual((fighter['hp'], fighter['stats']['max_hp']), (60, 118))
        set_pharmacy_boost(fighter, boost_for('mephedrone', 100, 0))
        self.assertEqual((fighter['hp'], fighter['stats']), (60, dict(max_hp=100, speed=11)))
