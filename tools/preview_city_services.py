"""Loopback-only tour with the real tavern/forge API and an isolated town."""
import argparse
import json
from pathlib import Path
import sys
import time

from aiohttp import web

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from arena_city_guilds import region_at
from arena_city_services import access
from arena_kingdom_rules import initial
from arena_raid import raid_day
from database import Database

CHAT,TOWN,ACTOR=-802,'demo',7001


async def build():
    db=Database(':memory:');await db.connect();now=int(time.time())
    await db.upsert_chat(CHAT,'Каменный брод')
    await db.upsert_user(CHAT,ACTOR,'guest','Странник')
    with db.connection:
        db.connection.execute('INSERT INTO kingdom_towns(id,chat,owner,name,q,r,data) VALUES(?,?,?,?,?,?,?)',
                              (TOWN,CHAT,ACTOR,'Каменный брод',5,5,json.dumps(initial(now))))
        db.connection.executemany('INSERT INTO city_public_buildings VALUES(?,?,?)',[(TOWN,1,'inn'),(TOWN,2,'forge')])
        db.connection.execute("INSERT INTO city_homes(chat,actor,town,plot,rent_day) VALUES(?,?,?,?,?)",(CHAT,ACTOR,TOWN,3,raid_day(now)))
        db.connection.execute('INSERT INTO city_guilds VALUES(?,?,1)',(TOWN,'Гильдия Каменного брода'))
        db.connection.execute('INSERT INTO kingdom_budgets VALUES(?,?)',(TOWN,9000))
        db.connection.execute("INSERT INTO city_invasions(town,next_check,state,deadline) VALUES(?,?,'warning',?)",(TOWN,now+604800,now+86400))
        db.connection.execute('INSERT INTO city_temper VALUES(?,?,1)',(ACTOR,region_at(5,5)['id']))
        db._add_francs_locked(CHAT,ACTOR,5500)
        for rank in 'FDE':db._gear_material_locked(ACTOR,rank,9)
        db._gear_grant_locked(ACTOR,'fang','D','rare',affixes=['speed','max_hp'])
        db._gear_grant_locked(ACTOR,'pelt','E','epic',affixes=['magic_defense','evasion'])
        db._gear_grant_locked(ACTOR,'helmet','F','uncommon',affixes=['magic_defense'])

    async def page(_):
        return web.FileResponse(ROOT/'tools'/'preview_city_services.html',headers={'Cache-Control':'no-store'})

    async def service(request):
        try:
            body=await request.json() if request.method=='POST' else None
            if body and body.get('action')=='defend':raise ValueError('В демо можно собрать отряд. Сам бой открывается в арене бота.')
            return web.json_response(await access(db,CHAT,ACTOR,TOWN,request.match_info['kind'],body))
        except ValueError as e:return web.json_response(dict(error=str(e)),status=400)

    app=web.Application();app.router.add_get('/',page);app.router.add_get('/city-services-review',page)
    app.router.add_route('*','/api/kingdom/services/demo/{kind}',service)
    app.router.add_static('/static/',ROOT/'webapp')
    async def cleanup(_):await db.close()
    app.on_cleanup.append(cleanup)
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8200)
    web.run_app(build(),host='127.0.0.1',port=parser.parse_args().port)
