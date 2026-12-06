"""New Year vertical slice: loopback server, native combat, disposable accounts."""
import argparse
import asyncio
from contextlib import ExitStack
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

from aiohttp import web

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from arena_assets import render_arena_index
from arena_engine import xp_for_next_level
from arena_unified_store import catalog
from arena_web import ROOT, create_arena_app
from database import Database
from tools import winter_combat as winter
from tools.winter_art import svg
import arena_unified_queue as queue

TOOLS=Path(__file__).resolve().parent
MSK=timezone(timedelta(hours=3))
HUNT_PACKS=(('dash','seeds'),('rot','dash'),('seeds','rot','dash'),('seeds','rot'))
ITEMS={**winter.GEAR,**winter.SALADS,**winter.COSMETICS}
HAT_REWARDS={'cap':'winter_cap','crown':'winter_crown'}
FOE_SHAPES=('boss','boss-2','boss-3','dash','seeds','rot','puddle','crate','tree')
SESSION_COOKIE='winter_review_v4'


def day():
    return datetime.now(MSK).date().isoformat()


def wallet():
    return dict(slices=0,stones=0,royal_stones=0,xp=0,wins=0,boss_wins=0,hard_wins=0,today=0,day=day(),hunts=0,pack={},
                bought={},equipped={},cosmetic='',active='',last={},crate=False,trail=0)


class WinterDB(Database):
    def _fighter_catalog_locked(self):
        classes,skills=super()._fighter_catalog_locked()
        return classes,{**skills,**winter.SKILLS}

    def load_wallet(self, actor):
        row=self.connection.execute('SELECT payload FROM winter_wallet WHERE actor=?',(actor,)).fetchone()
        value=json.loads(row['payload']) if row else wallet()
        value.setdefault('royal_stones',0)
        if value['day']!=day():
            value.update(day=day(),today=0)
        return value

    def save_wallet(self, actor, value):
        self.connection.execute('INSERT INTO winter_wallet VALUES(?,?) ON CONFLICT(actor) DO UPDATE SET payload=excluded.payload',
                                (actor,json.dumps(value,ensure_ascii=False)))

    def _raid_finish_locked(self,row,data):
        info=data.get('winter')
        if info:
            actor=info['actor']
            value=self.load_wallet(actor)
            hard=info.get('hard',False)
            reward=dict(won=data['won'],slices=0,stones=0,royal_stones=0,bonus=0,boss=info['boss'],hard=hard,practice=info['practice'],
                        token=row['token'],kind=info['kind'],options=dict(info.get('options',{})))
            if data['won'] and not info['practice']:
                if hard:
                    value['hard_wins']=value.get('hard_wins',0)+1
                    reward.update(slices=64,royal_stones=1)
                    data['result']='Усиленный мандарин повержен! +64 дольки и 1 королевская косточка.'
                elif info['boss']:
                    value['boss_wins']+=1
                    self._grant_arena_cosmetic_locked(actor,'winter_cleaned')
                    reward.update(slices=32,stones=1)
                    data['result']='Мандарин повержен! +32 дольки и 1 особо крупная косточка. Усиленный вызов открыт.'
                else:
                    bonus=4 if value['today']<3 else 0
                    value['wins']+=1; value['today']+=1
                    reward.update(slices=(15 if info['kind']=='crate' else 6+info['foes']*2)+bonus,bonus=bonus)
                    data['result']='Мандарины собраны! +'+str(reward['slices'])+' долек'+(f' (из них {bonus} за первые победы дня).' if bonus else '.')
                for currency in ('slices','stones','royal_stones'):
                    value[currency]+=reward[currency]
            elif data['won']:
                data['result']='Фаза пройдена. Тренировка не выдаёт наград.'
            else:
                data['result']='Урожай победил. Дольки и покупки сохранены.'
            value['active']='';value['last']=reward
            self.save_wallet(actor,value)
        return super()._raid_finish_locked(row,data)


def change_shop(value, op, key):
    if key not in ITEMS:
        raise ValueError('Этого товара нет в лавке.')
    owned=value['pack'].get(key,0)
    if op=='buy':
        coin='slices'
        if key in winter.SALADS:
            _,cost,_,limit=winter.SALADS[key]
            if limit and value['bought'].get(key,0)>=limit:
                raise ValueError('Лимит порций на сезон исчерпан.')
        elif key in winter.GEAR:
            _,_,cost,_=winter.GEAR[key]
            if owned: raise ValueError('Предмет уже в коллекции.')
        else:
            _,cost=winter.COSMETICS[key]
            if owned: raise ValueError('Предмет уже в коллекции.')
            if key in winter.TROPHY_PRICES:coin,cost=winter.TROPHY_PRICES[key],1
        if value[coin]<cost:
            raise ValueError({'slices':'Не хватает долек.','stones':'Нужна косточка за победу над обычным боссом.',
                              'royal_stones':'Нужна королевская косточка за победу над усиленным боссом.'}[coin])
        value[coin]-=cost; value['pack'][key]=owned+1
        value['bought'][key]=value['bought'].get(key,0)+1
        return 'Покупка в сумке.',0
    if op=='eat' and owned and key in winter.SALADS:
        xp=winter.SALADS[key][2]
        value['pack'][key]-=1;value['xp']+=xp
        return f'+{xp} боевого опыта.',xp
    if op=='equip' and owned and key in winter.GEAR:
        slot=winter.GEAR[key][1]
        if value['equipped'].get(slot)==key:
            value['equipped'].pop(slot)
            return 'Снаряжение снято.',0
        value['equipped'][slot]=key
        return 'Снаряжение надето. Эффект действует со следующего боя.',0
    if op=='equip' and owned and key in winter.COSMETICS:
        value['cosmetic']='' if value['cosmetic']==key else key
        return 'Облик обновлён.',0
    raise ValueError('Действие недоступно.')


def json_response(payload, status=200):
    return web.json_response(payload,dumps=lambda value:json.dumps(value,ensure_ascii=False),
                             status=status,headers={'Cache-Control':'no-store'})


def boot(actor, token, start=None):
    pairs=dict(auth_date=str(int(time.time())),user=json.dumps(dict(id=actor)))
    secret=hmac.new(b'WebAppData',token.encode(),hashlib.sha256).digest()
    pairs['hash']=hmac.new(secret,'\n'.join(k+'='+v for k,v in sorted(pairs.items())).encode(),hashlib.sha256).hexdigest()
    return '<script>window.Telegram={WebApp:{initData:'+json.dumps(urlencode(pairs))+',initDataUnsafe:{start_param:'+json.dumps(start or f'menu_{actor}')+'},ready(){},expand(){},setHeaderColor(){},setBackgroundColor(){}}};</script>'


def patch_source(filename, before, after):
    text=(ROOT/filename).read_text(encoding='utf-8')
    if before not in text:
        raise RuntimeError(f'Не найден адаптер сезонного демо: {filename}')
    return text.replace(before,after,1)


async def application():
    stack=ExitStack()
    folder=stack.enter_context(tempfile.TemporaryDirectory(prefix='gnida-winter-review-'))
    db=WinterDB(Path(folder)/'winter.sqlite3')
    try:
        await db.connect()
        db.connection.execute('CREATE TABLE winter_wallet(actor INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        db.connection.commit()
        winter.hooks(stack)
    except BaseException:
        await db.close();stack.close()
        raise
    fake_token=secrets.token_urlsafe(32)
    preview_photo=(ROOT/'assets'/'winter-v2'/'dash.webp').read_bytes()
    async def fake_profile_photos(user_id,limit):
        photo=SimpleNamespace(file_id='demo',width=160,height=160,file_size=len(preview_photo))
        return SimpleNamespace(photos=[[photo]] if (user_id-70000)%3==0 else [])
    async def fake_download(file_path,destination):
        destination.write(preview_photo)
    bot=SimpleNamespace(
        get_chat_member=AsyncMock(return_value=SimpleNamespace(status='member',user=SimpleNamespace(is_bot=False))),
        get_user_profile_photos=fake_profile_photos,
        get_file=AsyncMock(return_value=SimpleNamespace(file_path='demo',file_size=len(preview_photo))),
        download_file=fake_download,
    )
    app=create_arena_app(db,bot,fake_token)
    sessions={}
    edits={
        '/static/client.js':patch_source('battle-client','const form=cultFormSprite(data);',
                '''if(/^[/]winter[/]art[/][a-z0-9-]+[.]svg$/.test(data.sprite_url||''))return data.sprite_url;
  const form=cultFormSprite(data);''').replace('function raidPhaseLabel(data){',
                '''function raidPhaseLabel(data){
  if(data.data?.winter)return (data.data.winter.hard?'УСИЛЕННЫЙ · LV.25 · ':'')+(data.data.winter.boss?'ФАЗА '+data.data.phase+' / 3':'МАНДАРИНОВОЕ НАШЕСТВИЕ')+' · РАУНД '+data.data.round;''',1
                ).replace("Object.entries(d.enemies).map(([key,f],i)=>encounterPortrait(f,key,i)).join('')",
                           "Object.entries(d.enemies).map(([key,f],i)=>!d.winter||f.hp>0?encounterPortrait(f,key,i):'').join('')",1
                ).replace("body+='<div class=\"card\"><h2>'+esc(d.result)+'</h2>'",
                           """body+='<div class="card"><h2>'+esc(d.result)+'</h2>'+
          (d.winter&&!d.winter.boss&&!d.winter.practice&&d.won?'<button type="button" class="event-primary" data-winter-continue="'+esc(data.token)+'">Продолжить охоту →</button>':'')+
          (d.winter?.boss&&!d.winter.hard&&!d.winter.practice&&d.won?'<a class="event-quiet" href="/winter-review#boss">К усиленному вызову →</a>':'')""",1),
        '/static/qte-engine.js': patch_source('qte-unique/engine',
                'if(cultPrepare(s,e,add,id)){',
                'if(globalThis.WinterPatterns?.prepare(s,e,add,id)){}else if(cultPrepare(s,e,add,id)){').replace(
                'const CULT_RHYTHM={','const CULT_RHYTHM={...globalThis.WinterPatterns?.rhythm,',1),
        '/qte-lab/block/engine.js': patch_source('qte-block/engine','const cult=E.cultBlockThreats(p,seed,params);',
                'const cult=globalThis.WinterPatterns?.block(p,seed,params)||E.cultBlockThreats(p,seed,params);'),
        '/static/qte-view.js':patch_source('qte-view','else if(window.NazarickDungeonQTE?.glyph',
                'else if(window.WinterPatterns?.glyph(ctx,g,t)){}\n          else if(window.NazarickDungeonQTE?.glyph'),
    }
    setup_lock=asyncio.Lock()
    # Keep the official event schedule out of the demo: local testing never
    # depends on a calendar switch. New sessions are independent.
    async def session(request, allow_new=False):
        sid=request.cookies.get(SESSION_COOKIE)
        if sid in sessions:
            return sid, sessions[sid]
        if not allow_new:raise web.HTTPForbidden(text='Открой демо с главной страницы.')
        sid=secrets.token_urlsafe(22)
        async with setup_lock:
            actor=70000+3*len(sessions)
            await db.upsert_chat(actor,'Ёлочная площадь · демо')
            for offset,name,cls in ((0,'Охотник за дольками','warrior'),(1,'Дед Мороз на подмене','mage'),(2,'Распорядитель ёлки','ragamuffin')):
                uid=actor+offset
                await db.upsert_user(actor,uid,'mandarin_hunter' if offset==0 else None,name)
                if offset==2:continue
                db._arena_profile_locked(actor,uid,True)
                xp=sum(xp_for_next_level(level) for level in range(1,15))
                db.connection.execute('UPDATE personal_profiles SET xp=?,level=15,class_id=?,progression_level=15,progression_pending_level=0 WHERE user_id=?',(xp,cls,uid))
            db.save_wallet(actor,wallet());db.connection.commit()
            sessions[sid]=actor
        return sid,actor

    def set_cookie(response, sid):
        response.set_cookie(SESSION_COOKIE,sid,httponly=True,samesite='Strict',path='/')
        return response

    @web.middleware
    async def preview_only(request,handler):
        if request.path in edits:
            return web.Response(text=edits[request.path],content_type='application/javascript',headers={'Cache-Control':'no-store'})
        if request.path.startswith('/winter/api/'):
            # Owner is the isolated demo cookie, not a live Telegram account.
            try:
                return await request.match_info.handler(request)
            except (ValueError, TypeError) as exc:
                return json_response({'error':str(exc)},400)
            except web.HTTPForbidden as exc:
                return json_response({'error':exc.text},403)
        if request.path.startswith('/api/menu/') and sessions.get(request.cookies.get(SESSION_COOKIE)):
            response=await handler(request)
            if response.status==200 and response.content_type=='application/json':
                payload=json.loads(response.body)
                target=payload if request.method=='GET' else payload.get('menu')
                if isinstance(target,dict):target['winter_event']=True
                return json_response(payload)
            return response
        if request.path.startswith('/api/raid/'):
            token=request.path.rsplit('/',1)[-1]
            row=db.connection.execute('SELECT chat_id FROM arena_raids WHERE token=?',(token,)).fetchone()
            if row and row['chat_id']!=sessions.get(request.cookies.get(SESSION_COOKIE)):
                return json_response({'error':'Это бой другого демо-сеанса.'},403)
            response=await handler(request)
            if response.status!=200 or response.content_type!='application/json':
                return response
            payload=json.loads(response.body)
            data=payload.get('data') or {}
            if not data.get('winter'):
                return response
            info=data['winter']
            payload.update(guild_boss_encounter=info['boss'],master_name='Распорядитель ёлки')
            for unit in data.get('enemies',{}).values():
                variant=unit['winter_unit']
                if variant=='boss' and unit.get('winter_phase',1)>1:
                    variant+='-'+str(unit['winter_phase'])
                unit.update(sprite_url='/winter/art/'+variant+'.svg',class_avatar_url='/winter/art/'+variant+'.svg',
                            sprite_flip=False,class_name=unit['winter_role'],class_rarity='legendary' if variant.startswith('boss') else 'uncommon')
            return json_response(payload)
        return await handler(request)

    app.middlewares.insert(0,preview_only)

    async def home(request):
        sid,_=await session(request,True)
        response=web.Response(text=(TOOLS/'winter_review.html').read_text(encoding='utf-8'),
                              content_type='text/html',headers={'Cache-Control':'no-store'})
        return set_cookie(response,sid)

    async def preview(request):
        sid,actor=await session(request,True)
        value=db.load_wallet(actor)
        start=None
        if request.query.get('view')=='lei-heng':
            async with setup_lock:
                existing=db.connection.execute(
                    "SELECT token FROM arena_raids WHERE chat_id=? AND creator_id=? AND boss_id='lei_heng' AND status IN ('active','finished') ORDER BY created_at DESC LIMIT 1",
                    (actor,actor),
                ).fetchone()
                if existing:
                    start='r_'+existing['token']
                else:
                    try:
                        raid=await db.arena_raid_create(actor,actor,'lei_heng',silent=True)
                        raid=await db.arena_raid_setup(raid['token'],actor,'start')
                    except ValueError as exc:
                        return set_cookie(web.Response(status=409,text=str(exc)),sid)
                    start='r_'+raid['token']
        if request.query.get('view')=='hat':
            async with db._lock:
                with db.connection:
                    db._grant_arena_cosmetic_locked(actor,'winter_cap')
                    if not db._arena_hat_locked(actor):
                        db._arena_cosmetic_equip_locked(actor,'hat','winter_cap')
        if request.query.get('view')=='duel':
            async with setup_lock:
                existing=db.connection.execute(
                    "SELECT token FROM arena_battles WHERE chat_id=? AND a_owner=? AND mode='personal' AND status IN ('active','finished') ORDER BY id DESC LIMIT 1",
                    (actor,actor),
                ).fetchone()
                if existing:
                    start='b_'+existing['token']
                else:
                    try:
                        duel=await db.arena_offer(actor,actor,actor+1)
                        await db.arena_set_message(duel['token'],1)
                        duel=await db.arena_setup(duel['token'],actor+1,'accept')
                    except ValueError as exc:
                        return web.Response(status=409,text=str(exc))
                    start='b_'+duel['token']
        # Demo CSS, input hooks and Santa hats are loaded only on these pages.
        css='<link rel="stylesheet" href="/winter/winter.css">'
        script='<script src="/winter/patterns.js"></script><script src="/winter/winter_snow.js"></script>'
        page=render_arena_index(ROOT,winter_boss_hats=True).replace('<script src="https://telegram.org/js/telegram-web-app.js"></script>',boot(actor,fake_token,start)+script)
        wardrobe=' data-wardrobe="1"' if request.query.get('view') in ('wardrobe','hat') else ''
        selected=await db.arena_cosmetics(actor)
        frame=dict((c['slot'],c['id']) for c in selected if c['equipped']).get('frame')
        page=page.replace('</head>',css+'</head>').replace('</body>',
            '<script src="/winter/winter_decor.js" data-cosmetic="'+value['cosmetic']+'"'+wardrobe+
            (' data-frame="frost"' if frame=='winter_frost' else '')+'></script></body>')
        response=web.Response(text=page,content_type='text/html',headers={'Cache-Control':'no-store'})
        return set_cookie(response,sid)

    async def state(request):
        _,actor=await session(request)
        async with db._lock:
            value=db.load_wallet(actor)
            active=value['active']
            if active:
                row=db.connection.execute('SELECT status FROM arena_raids WHERE token=?',(active,)).fetchone()
                if not row or row['status']!='active':
                    value['active']=''
                    db.save_wallet(actor,value);db.connection.commit()
        return json_response(dict(wallet=value, gear=winter.GEAR,salads=winter.SALADS,cosmetics=winter.COSMETICS,
                                  trophy_prices=winter.TROPHY_PRICES,
                                  wardrobe=await db.arena_cosmetics(actor)))

    async def start(actor, kind, options, value):
        hard=kind=='hard_boss'
        boss=kind in ('boss','hard_boss')
        if hard and not value['boss_wins']:
            raise ValueError('Сначала победи обычного босса.')
        party=hard or options.get('party') is True
        practice=int(options.get('phase',0)) if boss else 0
        if practice not in (0,1,2,3):raise ValueError('Нет такой фазы.')
        defense='block' if options.get('defense')=='block' else 'dodge'
        active=value['active']
        if active:
            async with db._lock:
                row=db.connection.execute('SELECT status FROM arena_raids WHERE token=?',(active,)).fetchone()
                if row and row['status']=='active':return active
        pattern=(
            ('boss',*winter.HARD_WAVES[0]) if hard else
            ('boss','dash','seeds') if boss else ('dash','rot','seeds') if kind=='crate' else
            HUNT_PACKS[value['hunts']%len(HUNT_PACKS)]
        )
        await db.arena_combat_settings(actor,enabled=options.get('fast') is not True,defense_mode=defense)
        await db.arena_combat_settings(actor+1,enabled=False)
        row=await db.arena_encounter_create(actor,actor+2,['goblin']*len(pattern))
        token=row['token']
        try:
            await db.arena_raid_set_message(token,1)
            await db.arena_raid_setup(token,actor,'join')
            if party: await db.arena_raid_setup(token,actor+1,'join')
            row=await db.arena_raid_setup(token,actor+2,'start')
            async with db._lock:
                with db.connection:
                    data=json.loads(row['data_json']);sample=data['enemies']['e1']
                    data['winter']=dict(actor=actor,ally=actor+1,boss=boss,hard=hard,kind=kind,practice=bool(practice),foes=len(pattern),
                                        options=dict(defense=defense,party=party,fast=options.get('fast') is True))
                    data['enemies']={f'e{i+1}':winter.enemy(sample,k,f'e{i+1}',party,hard=hard) for i,k in enumerate(pattern)}
                    data['boss']=data['enemies']['e1']
                    data.update(rp_mode=False,phase=1)
                    skills=catalog(db)
                    for key,p in data['players'].items():
                        f=p['fighter']; is_own=key==str(actor)
                        f['winter_perks']={gear:False for gear in value['equipped'].values()} if is_own else {}
                        if hard:
                            winter.equip_demo_build(f,skills)
                            continue
                        maximum=(235 if boss else 132) if is_own else (162 if boss else 104)
                        f['stats'].update(max_hp=maximum,speed=21 if is_own else 12,
                                          physical_defense=12,magic_defense=12,evasion=14)
                        f.update(hp=maximum,loadout=winter.LOADOUT.copy())
                    if hard:
                        data['dialogue']=dict(speaker=winter.BOSS,text=winter.QUOTES[0],persistent=True,id='winter-hard-phase-1')
                        winter.summon_pair(data,1)
                    elif boss:
                        reserve=data['enemies']['e3'];reserve.update(hp=0,winter_reserve=True)
                        data['dialogue']=dict(speaker=winter.BOSS,text=winter.QUOTES[0],persistent=True,id='winter-phase-1')
                        data['enemies']['e2']['stats']['max_hp']=data['enemies']['e2']['hp']=36 if not party else 46
                        for side in (data['enemies']['e2'], reserve):
                            side['stats']['speed']=21
                    else:
                        # A rush in the opening wave, not a sequence of duels.
                        # All frontliners' first native casts end together at
                        # 1.95 while keeping later attack tempos independent.
                        for unit in data['enemies'].values():
                            first_kind=unit['winter_unit']
                            base=winter.SKILLS['winter_'+first_kind].cast_base
                            speed=max(0,round((base/1.95-1)/.035,5))
                            unit['winter_open_speed']=unit['stats']['speed']
                            unit['stats']['speed']=speed
                    data.pop('_unified',None)
                    winter.intents(data)
                    if practice:
                        for _ in range(practice-1):
                            b=data['boss'];b['hp']=round(b['stats']['max_hp']*(.66 if b['winter_phase']==1 else .30))
                            winter.advance_phase(data,skills)
                        if not hard and not party:
                            for k in ('e2','e3'):
                                data['enemies'][k].update(hp=0,winter_reserve=False)
                        elif not hard and practice>=2:
                            data['enemies']['e2']['hp']=0
                            if practice==3:
                                # Exact completion tie even if the helper also
                                # finishes a player-side cast in this window.
                                data['enemies']['e3']['stats']['speed']=17.5
                        winter.intents(data)
                    queue.initialize(data,skills)
                    for unit in data['enemies'].values():
                        if 'winter_open_speed' in unit:
                            unit['stats']['speed']=unit.pop('winter_open_speed')
                    value['active']=token;value['last']={}
                    if kind in ('hunt','wasteland'):value['hunts']+=1
                    db.save_wallet(actor,value); db._raid_save_locked(row,data)
        except BaseException:
            async with db._lock:
                with db.connection:
                    db.connection.execute("UPDATE arena_raids SET status='cancelled' WHERE token=?",(token,))
            raise
        return token

    action_lock=asyncio.Lock()

    async def action(request):
        _,actor=await session(request)
        data=await request.json()
        if not isinstance(data,dict):raise ValueError('Нужен объект действия.')
        op,key=data.get('op'),data.get('key','')
        async with action_lock:
            value=db.load_wallet(actor)
            if op in ('hunt','boss','hard_boss','wasteland','open','continue'):
                if op=='hard_boss' and not value['boss_wins']:
                    raise ValueError('Сначала победи обычного босса.')
                if value['active']:
                    row=db.connection.execute('SELECT status FROM arena_raids WHERE token=?',(value['active'],)).fetchone()
                    if row and row['status']=='active':
                        return json_response({'url':'/winter/arena?tgWebAppStartParam=r_'+value['active']})
                    value['active']=''
                if op=='continue':
                    last=value['last']
                    if (not last.get('won') or last.get('boss') or last.get('practice')
                            or last.get('token')!=data.get('previous')):
                        raise ValueError('Продолжить можно после последней победы на охоте.')
                    token=await start(actor,'hunt',last.get('options',{}),value)
                    return json_response({'url':'/winter/arena?tgWebAppStartParam=r_'+token})
                if op=='wasteland':
                    if value['trail']<2 and secrets.randbelow(3)==0:
                        value['trail']+=1
                        with db.connection:db.save_wallet(actor,value)
                        return json_response({'notice':'На тракте пусто. Под снегом только пара косточек и ветка.'})
                    value['trail']=0
                if op=='hunt' and not value['crate'] and value['hunts']%5==2:
                    value['crate']=True
                    with db.connection:db.save_wallet(actor,value)
                    return json_response({'notice':'В снегу шевелится ящик. Можно открыть его или пройти мимо.'})
                if op=='open':
                    if not value['crate']:raise ValueError('Ящика пока нет.')
                    value['crate']=False
                    value['hunts']+=1
                    if secrets.randbelow(2)==0:
                        value['slices']+=12
                        with db.connection:db.save_wallet(actor,value)
                        return json_response({'notice':'В ящике пусто. Если не считать 12 долек и накладной на тебя.'})
                if op=='hunt':value['crate']=False
                token=await start(actor,'crate' if op=='open' else op,data,value)
                return json_response({'url':'/winter/arena?tgWebAppStartParam=r_'+token})
            if op=='leave':
                async with db._lock:
                    with db.connection:
                        value=db.load_wallet(actor)
                        if value['active']:
                            db.connection.execute("UPDATE arena_raids SET status='cancelled' WHERE token=? AND chat_id=? AND status='active'",(value['active'],actor))
                            db.connection.execute('DELETE FROM arena_qte_flows WHERE token=?',(value['active'],))
                        value['active']='';db.save_wallet(actor,value)
                return json_response({'notice':'Бой оставлен. Дольки и сумка сохранены.'})
            if not isinstance(key,str):raise ValueError('Неверный товар.')
            async with db._lock:
                with db.connection:
                    value=db.load_wallet(actor)
                    if op=='equip' and key=='frame' and value['pack'].get(key,0):
                        item=next(x for x in db._arena_cosmetics_locked(actor) if x['id']=='winter_frost')
                        notice=db._arena_cosmetic_equip_locked(actor,'frame','' if item['equipped'] else 'winter_frost')
                        return json_response({'notice':notice})
                    if op=='equip' and key in HAT_REWARDS and value['pack'].get(key,0):
                        hat=HAT_REWARDS[key]
                        notice=db._arena_cosmetic_equip_locked(actor,'hat','' if db._arena_hat_locked(actor)==hat else hat)
                        return json_response({'notice':notice})
                    notice,xp=change_shop(value,op,key)
                    if op=='buy' and key=='frame':db._grant_arena_cosmetic_locked(actor,'winter_frost')
                    if op=='buy' and key in HAT_REWARDS:db._grant_arena_cosmetic_locked(actor,HAT_REWARDS[key])
                    if xp:db._grant_profile_xp_locked('personal_profiles',actor,actor,xp)
                    db.save_wallet(actor,value)
            return json_response({'notice':notice})

    # A single source for the pattern catalogue. The browser mirrors only
    # the small aiming transform; the authored constants are generated here.
    async def patterns(request):
        book={k:list(winter.block_pattern(k)) for k in winter.MOVES}
        rhythm={k:[v[4],v[5]] for k,v in winter.MOVES.items()}
        text=(TOOLS/'winter_patterns.js').read_text(encoding='utf-8').replace('__BLOCK_BOOK__',json.dumps(book)).replace('__RHYTHM__',json.dumps(rhythm))
        return web.Response(text=text,content_type='application/javascript',headers={'Cache-Control':'no-store'})

    async def art(request):
        name=request.match_info['name']
        if name not in FOE_SHAPES:raise web.HTTPNotFound()
        return web.Response(text=svg(name),content_type='image/svg+xml')

    async def asset(request):
        name=request.match_info['name']
        if name not in ('winter.css','winter.js','winter_decor.js','winter_snow.js'):raise web.HTTPNotFound()
        return web.FileResponse(TOOLS/name,headers={'Cache-Control':'no-cache'})

    app.router.add_get('/winter-review',home)
    app.router.add_get('/winter/arena',preview)
    app.router.add_get('/winter/patterns.js',patterns)
    app.router.add_get('/winter/art/{name}.svg',art)
    app.router.add_get('/winter/{name}',asset)
    app.router.add_get('/winter/api/state',state)
    app.router.add_post('/winter/api/action',action)
    async def close(_):
        try:await db.close()
        finally:stack.close()
    app.on_cleanup.append(close)
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8169)
    web.run_app(application(),host='127.0.0.1',port=parser.parse_args().port)
