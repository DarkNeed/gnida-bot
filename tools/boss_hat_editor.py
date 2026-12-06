"""Temporary loopback editor. Saves an isolated draft, never the combat presets."""
import argparse
import json
import math
import os
from pathlib import Path
import secrets
import sys
import tempfile

from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from arena_ainz_phases import PHASES
from arena_guild_rules import MONSTERS, art as guild_art
from arena_nazarick import NAMES as LEGACY_NAMES, sprite as legacy_sprite
from arena_nazarick_dungeon_rules import GUARDIANS, sprite as dungeon_sprite
from arena_raid_engine import AVAILABLE_BOSSES, BOSSES, raid_boss_sprite
from arena_progression import choice_avatar

UI = ROOT / 'tools'
WEB = ROOT / 'webapp'
DRAFT = ROOT / 'output' / 'winter-review' / 'boss-hat-fits.json'
CAP = '/static/assets/winter-v2/hat-fit-v2.webp'
LIMITS = dict(x=(0,100),y=(0,100),size=(5,95),angle=(-75,75))


def catalogue():
    result={}

    def add(path, name, variant, group, mirror=False):
        if path not in result and (WEB/path.removeprefix('/static/')).is_file():
            result[path]=dict(sprite=path,name=name,variant=variant,group=group,mirror=mirror)

    for boss in AVAILABLE_BOSSES:
        if boss=='nazarick':
            continue
        info=BOSSES[boss]
        variants={}
        for phase in range(1,info.get('phase_count',1)+1):
            variants.setdefault(raid_boss_sprite(boss,phase),[]).append(phase)
        for path,phases in variants.items():
            add(path,info['name'].split(' — ')[0],
                'Фазы '+', '.join(map(str,phases)) if len(phases)>1 else f'Фаза {phases[0]}' if len(variants)>1 else '',
                'Рейды',boss in ('lei_heng','mimic','kit'))

    for key,label in GUARDIANS.items():
        first=dungeon_sprite(key)
        second=dungeon_sprite(key,2)
        add(first,label[0],'Фаза 1' if first!=second else '','Назарик')
        add(second,label[0],'Фаза 2','Назарик')
    for key in ('shalltear','demiurge','albedo','pandora'):
        for phase in (1,2):
            add(legacy_sprite(key,phase),LEGACY_NAMES[key].split(' — ')[0],f'Фаза {phase}','Назарик')
    for index,phase in enumerate(PHASES,1):
        add('/static/assets/nazarick/'+phase['sprite']+'.png','Аинз',f'{index} · {phase["name"]}','Назарик')
    for phase in (1,2):
        add(legacy_sprite('ainz',phase),'Аинз',f'Старый рейд · фаза {phase}','Назарик')

    for key,mob in MONSTERS.items():
        add(guild_art(key),mob['name'],'Ранг '+mob['rank'],'Гильдия')
    add(guild_art('chest_mimic'),'Сундук-мимик','','Гильдия')

    for cls,name in {
        'warrior':'Воин','mage':'Маг','priest':'Жрец','hunter':'Охотник','assassin':'Ассасин',
        'gambler':'Лудоман','cultist':'Культист','ragamuffin':'Бомж','jock':'Качок','nerd':'Ботаник','cutie':'Милашка',
        'thumb':'Большой палец','index':'Указательный палец','middle':'Средний палец','ring':'Безымянный палец','pinky':'Мизинец',
    }.items():
        add(choice_avatar(cls),name,'Классовый спрайт','Зеркальная пустошь',True)
    return sorted(result.values(),key=lambda item:item['name']!='Лей Хенг')


def normalize(updates, sprites):
    if not isinstance(updates,dict) or updates.keys()-sprites:
        raise ValueError('Есть неизвестный спрайт.')
    for path,fit in updates.items():
        if fit is not None and (
            not isinstance(fit,dict) or fit.keys()!=LIMITS.keys()
            or any(type(fit[key]) not in (int,float) or not lo<=fit[key]<=hi or not math.isfinite(fit[key])
                   for key,(lo,hi) in LIMITS.items())
        ):
            raise ValueError('Некорректная посадка: '+path)
    return {path:{k:round(v,1) for k,v in fit.items()} if fit is not None else None for path,fit in updates.items()}


def create_app(draft=DRAFT):
    entries=catalogue()
    sprites={item['sprite'] for item in entries}
    token=secrets.token_urlsafe(24)
    files={path:WEB/path.removeprefix('/static/') for path in sprites|{CAP,'/static/arena-hats.js','/static/arena-lobby.css'}}
    files.update({'/editor.js':UI/'boss_hat_editor.js','/editor.css':UI/'boss_hat_editor.css'})

    def read():
        try:
            return json.loads(draft.read_text(encoding='utf-8'))['fits']
        except FileNotFoundError:
            return {}
        except (ValueError,KeyError,TypeError) as exc:
            raise web.HTTPServiceUnavailable(text='Не удалось прочитать сохранённый черновик. Файл не изменён.') from exc

    async def index(_request):
        return web.FileResponse(UI/'boss_hat_editor.html',headers={'Cache-Control':'no-cache'})

    async def asset(request):
        path=files.get(request.path)
        if path is None:
            raise web.HTTPNotFound()
        return web.FileResponse(path)

    async def state(_request):
        return web.json_response(dict(entries=entries,cap=CAP,fits=read(),token=token),headers={'Cache-Control':'no-store'})

    async def save(request):
        if not secrets.compare_digest(request.headers.get('X-Hat-Editor-Token',''),token):
            raise web.HTTPForbidden(text='Открой редактор заново.')
        try:
            data=await request.json()
            edits=normalize(data,sprites)
        except (ValueError,TypeError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        fits=read()
        for path,fit in edits.items():
            if fit is None:
                fits.pop(path,None)
            else:
                fits[path]=fit
        content=json.dumps(dict(version=1,cap=CAP,fits=fits),ensure_ascii=False,indent=2,sort_keys=True)+'\n'
        draft.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=draft.parent,prefix='.boss-hat-',delete=False) as tmp:
            tmp.write(content)
            temp=Path(tmp.name)
        try:
            os.replace(temp,draft)
        finally:
            temp.unlink(missing_ok=True)
        return web.json_response(dict(fits=fits))

    async def download(_request):
        return web.json_response(dict(version=1,cap=CAP,fits=read()),headers={
            'Content-Disposition':'attachment; filename=boss-hat-fits.json','Cache-Control':'no-store',
        })

    app=web.Application(client_max_size=64*1024)
    app.router.add_get('/',index)
    app.router.add_get('/editor.js',asset)
    app.router.add_get('/editor.css',asset)
    app.router.add_get('/static/{path:.*}',asset)
    app.router.add_get('/api/state',state)
    app.router.add_post('/api/save',save)
    app.router.add_get('/draft.json',download)
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8176)
    web.run_app(create_app(),host='127.0.0.1',port=parser.parse_args().port)
