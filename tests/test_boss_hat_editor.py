import json
from pathlib import Path
import tempfile
import unittest

from aiohttp.test_utils import TestClient, TestServer
from tools.boss_hat_editor import CAP, create_app


class BossHatEditorTests(unittest.IsolatedAsyncioTestCase):
    async def test_saves_only_catalogue_sprites_and_preserves_previous_draft(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'fits.json'
            async with TestClient(TestServer(create_app(path))) as client:
                response=await client.get('/api/state')
                state=await response.json()
                self.assertEqual(state['entries'][0]['name'],'Лей Хенг')
                self.assertEqual(sum(e['name']=='Аинз' and 'Старый' not in e['variant'] for e in state['entries']),6)
                self.assertEqual((await client.get(CAP)).status,200)
                self.assertEqual((await client.get('/static/index.html')).status,404)
                sprite,other=[item['sprite'] for item in state['entries'][:2]]
                fit=dict(x=40.74,y=9.5,size=15.8,angle=-6)
                headers={'X-Hat-Editor-Token':state['token']}
                self.assertEqual((await client.post('/api/save',json={sprite:fit})).status,403)
                self.assertEqual((await client.post('/api/save',json={'outside.png':fit},headers=headers)).status,400)
                self.assertFalse(path.exists())
                self.assertEqual((await client.post('/api/save',json={sprite:fit},headers=headers)).status,200)
                self.assertEqual((await client.post('/api/save',json={other:fit},headers=headers)).status,200)
                self.assertEqual((await client.post('/api/save',json={sprite:dict(fit,x=200)},headers=headers)).status,400)
                persisted=json.loads(path.read_text(encoding='utf-8'))['fits']
                self.assertEqual(persisted,{sprite:dict(fit,x=40.7),other:dict(fit,x=40.7)})
            async with TestClient(TestServer(create_app(path))) as reopened:
                self.assertEqual((await (await reopened.get('/draft.json')).json())['fits'],persisted)
