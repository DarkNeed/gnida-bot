"""Local casino preview: actual server rules with an isolated wallet and demo clock."""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid

from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from arena_city_casino import access
from arena_kingdom_rules import initial
from database import Database

CHAT,TOWN,ACTOR = -555555,'demo',7001
PERIOD = 120


async def build():
    db = Database(':memory:')
    await db.connect()
    offset = -PERIOD - int(time.time())%PERIOD
    clock = lambda: time.time()+offset

    with db.connection:
        db.connection.execute('INSERT INTO kingdom_towns(id,chat,owner,name,q,r,data) VALUES(?,?,?,?,?,?,?)',
                              (TOWN,CHAT,ACTOR,'Чёрный жетон',5,5,json.dumps(initial(int(clock())))))
        db.connection.execute('INSERT INTO city_public_buildings VALUES(?,?,?)',(TOWN,1,'casino'))
        for player,name in ((ACTOR,'Ты'),(7002,'Хозяин Таверны'),(7003,'Лесной барон')):
            db.connection.execute('INSERT INTO users(chat_id,user_id,display_name,last_seen) VALUES(?,?,?,?)',(CHAT,player,name,int(clock())))
            db._add_francs_locked(CHAT,player,10000)

    async def seed():
        state = await access(db,CHAT,ACTOR,TOWN,clock=clock,period=PERIOD)
        for i in range(2):
            await access(db,CHAT,7002+i,TOWN,dict(game='bet',side=i,stake=200+i*120,
                round=state['round']['id'],nonce=uuid.uuid4().hex),clock=clock,period=PERIOD)

    await seed()
    offset += PERIOD
    await seed()

    async def page(request):
        return web.FileResponse(ROOT/'tools'/'preview_city_casino.html', headers={'Cache-Control':'no-store'})

    async def casino(request):
        try:
            body = await request.json() if request.method=='POST' else None
            return web.json_response(await access(db,CHAT,ACTOR,TOWN,body,clock=clock,period=PERIOD))
        except ValueError as exc:
            return web.json_response(dict(error=str(exc)),status=400)

    async def advance(request):
        nonlocal offset
        offset += PERIOD-int(clock())%PERIOD
        await seed()
        return await casino(request)

    app = web.Application()
    app.router.add_get('/',page)
    app.router.add_get('/casino-review',page)
    app.router.add_route('*','/api/kingdom/casino/demo',casino)
    app.router.add_get('/demo/advance',advance)
    app.router.add_static('/static/', ROOT/'webapp')

    async def cleanup(_):
        await db.close()
    app.on_cleanup.append(cleanup)
    return app


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8198)
    web.run_app(build(),host='127.0.0.1',port=parser.parse_args().port)
