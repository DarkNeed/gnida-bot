import asyncio
import json
import secrets
import shutil
import subprocess
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

from arena_web import create_arena_app
from handlers.pharmacy import create_pharmacy_router, scene_message
from pharmacy import MACHINES, MATERIALS, PRICES, product_for
from pharmacy_lab import challenge_for, initial, step, verdict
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
        self.assertEqual(result['result'], dict(product='sovestin', machine='press', parts=parts, quality='clean', count=3))
        self.assertEqual(again['doses']['sovestin'], {'clean': 3})
        self.assertEqual(result['discoveries'][0]['parts'], parts)
        self.assertIsNone(again['stage'])
        self.assertEqual((await self.db.pharmacy_view(-200, 10))['doses'], {})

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
        self.assertEqual(closed['result']['quality'], 'clean')
        stalled, model = self.simulate(stage, use=False)
        self.assertEqual(model['progress'], 0)
        self.assertEqual(verdict(stage, stalled, 21_000), 'rough')
        with self.assertRaisesRegex(ValueError, 'запись удержаний'):
            verdict(stage, dict(ticks=stage['limit'], input=[[stage['prep'],True],[stage['prep'],False]]), 21000)

    @unittest.skipUnless(shutil.which('node'), 'Node is needed for replay parity')
    def test_workshop_simulations_match_exactly(self):
        samples = [challenge_for(mode, parts) for mode in MACHINES for parts in (['paste','label'], ['ampoule','noise','label'])]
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
            rng.return_value.choice.side_effect = lambda items: items[0]
            result = await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=10)
            self.assertEqual(result['kind'], 'side')
            self.assertIn('<i>', scene_message(result))
            self.assertNotIn('Картинка:', scene_message(result))
            self.assertIsNone(await self.db.pharmacy_take(self.chat, 20, 'Мелатрахин', message_id=11))
            self.assertIsNone(await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=12))
            with patch('pharmacy.time.time', return_value=now+20):
                self.assertIsNone(await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=10))
                other = await self.db.pharmacy_take(self.chat, 10, 'Мелатрахин', message_id=13)
            self.assertNotEqual(result['story'], other['story'])
        self.assertEqual((await self.db.pharmacy_view(self.chat,10))['doses']['melatrakhin'], {'rough':0,'clean':3})

    async def test_mobile_route_auth_and_telegram_commands(self):
        async with TestClient(TestServer(create_arena_app(self.db, self.bot, test_arena.TOKEN))) as client:
            self.assertEqual((await client.get('/pharmacy')).status, 200)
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
        self.assertEqual(product_for('press',['ampoule','wax']), 'delay')
        self.assertEqual(product_for('heat',['fridge','wax']), 'otpusk')

    async def test_take_with_named_grade_only_spends_that_grade(self):
        with self.db.connection:
            self.db.connection.execute('UPDATE pharmacy_players SET doses=? WHERE chat=? AND actor=10',
                                       (json.dumps(dict(sovestin=dict(clean=1, rough=2))), self.chat))
        result = await self.db.pharmacy_take(self.chat, 10, 'Совестин чистый', message_id=44)
        self.assertEqual(result['quality'], 'Чистая')
        self.assertIn('Партия: чистая', scene_message(result))
        state = await self.db.pharmacy_view(self.chat, 10)
        self.assertEqual(state['doses']['sovestin'], {'clean': 0, 'rough': 2})
        with patch('pharmacy.time.time', return_value=time.time()+20):
            result = await self.db.pharmacy_take(self.chat, 10, 'Совестин чистый', message_id=45)
        self.assertIn('нет штук', result['error'])
