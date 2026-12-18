import json
import unittest
import uuid
from unittest.mock import patch

import arena_city_casino as casino
from arena_kingdom_rules import initial
from database import Database


class CasinoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(':memory:')
        await self.db.connect()
        self.now = 72000
        self.clock = lambda: self.now
        with self.db.connection:
            for i,town in enumerate(('a','b','wrong-chat')):
                chat = 1 if i<2 else 2
                self.db.connection.execute('INSERT INTO kingdom_towns(id,chat,owner,name,q,r,data) VALUES(?,?,?,?,?,?,?)',
                    (town,chat,i+1,town,i,0,json.dumps(initial(self.now))))
                self.db.connection.execute('INSERT INTO city_public_buildings VALUES(?,?,?)',(town,1,'casino'))
            for actor in (1,2):
                self.db._add_francs_locked(1, actor, 2000)

    async def asyncTearDown(self):
        await self.db.close()

    async def view(self, actor=1, town='a', **body):
        if body:
            body.setdefault('nonce',uuid.uuid4().hex)
        return await casino.access(self.db,1,actor,town,body or None,clock=self.clock)

    async def test_both_casinos_share_match_and_settle_once(self):
        state=await self.view()
        ident=state['round']['id']
        self.assertIsNone(state['round']['result'])
        self.assertNotIn('seed',state['round'])
        await self.view(game='bet',round=ident,side=0,stake=100)
        second=await self.view(2,'b',game='bet',round=ident,side=1,stake=100)
        self.assertEqual(second['round']['totals'],[100,100])
        with self.assertRaisesRegex(ValueError,'уже есть'):
            await self.view(game='bet',round=ident,side=1,stake=100)
        self.now += casino.ROUND_SECONDS
        with self.assertRaisesRegex(ValueError,'закрыт'):
            await self.view(game='bet',round=ident,side=0,stake=100)
        one,two=await self.view(),await self.view(2,'b')
        self.assertTrue(one['latest']['result']['events'])
        self.assertEqual(one['latest']['result']['events'],two['latest']['result']['events'])
        self.assertEqual(one['balance']+two['balance'],3995)
        self.assertEqual(one['balance'],(await self.view())['balance'])
        with self.assertRaises(ValueError):
            await self.view(2,'wrong-chat')

    async def test_roulette_zero_double_and_retry(self):
        with patch.object(casino.RNG,'randrange',return_value=0):
            zero=await self.view(game='roulette',color='red',stake=30)
        self.assertEqual(zero['game_result']['color'],'green')
        self.assertEqual(zero['balance'],1970)
        nonce=uuid.uuid4().hex
        with patch.object(casino.RNG,'randrange',return_value=32) as rng:
            win=await self.view(game='roulette',color='red',stake=70,nonce=nonce)
            duplicate=await self.view(game='roulette',color='red',stake=70,nonce=nonce)
        self.assertEqual(win['balance'],2040)
        self.assertEqual(win,duplicate)
        rng.assert_called_once()

    async def test_blackjack_does_not_expose_deck_and_expires(self):
        with patch.object(casino.RNG,'shuffle',return_value=None):
            started=await self.view(game='blackjack',stake=90)
        hand=started['hand']
        self.assertIsNone(hand['dealer'][1])
        self.assertNotIn('deck',hand)
        with self.assertRaises(ValueError):
            await self.view(game='stand',hand='old-hand')
        self.now+=301
        self.assertIsNone((await self.view())['hand'])

    def test_pool_math(self):
        bets=[dict(actor=1,side=0,stake=50,town='a'),dict(actor=2,side=0,stake=100,town='b'),
              dict(actor=3,side=1,stake=100,town='a')]
        paid, fees, refunded=casino.payout(bets,0)
        self.assertEqual(paid,{1:82,2:163})
        self.assertEqual(fees,{'a':5})
        self.assertFalse(refunded)
        self.assertEqual(casino.payout(bets[:2],0),({1:50,2:100},{},True))
