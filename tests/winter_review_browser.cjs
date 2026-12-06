const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require('playwright');
const base=process.env.WINTER_DEMO_URL||'http://127.0.0.1:8169';
const shots='output/winter-review';

(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  fs.mkdirSync(shots,{recursive:true});
  try{
    const ctx=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    const p=await ctx.newPage(),errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.on('response',r=>{if(r.status()>=500)errors.push(r.status()+' '+r.url());});
    await p.goto(base+'/winter-review');
    await p.getByRole('heading',{name:'Ёлочная площадь'}).waitFor();
    const locked=await ctx.request.post(base+'/winter/api/action',{data:{op:'hard_boss'}});
    assert.equal(locked.status(),400);
    assert.match(await locked.text(),/Сначала победи обычного босса/);
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await p.screenshot({path:shots+'/square-mobile.png',fullPage:true});
    await p.locator('#fx').click();
    assert(await p.locator('html').evaluate(e=>e.classList.contains('winter-quiet')));
    await p.locator('#fx').click();
    async function event(op, extra={}){
      const r=await ctx.request.post(base+'/winter/api/action',{data:{op,...extra}});
      assert.equal(r.status(),200,await r.text());
      return r.json();
    }
    const state=async()=>(await (await ctx.request.get(base+'/winter/api/state')).json()).wallet;
    const enter=async options=>{
      await p.goto(base+options.url);
      await p.locator('.raid-field').waitFor();
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      const token=new URL(p.url()).searchParams.get('tgWebAppStartParam').slice(2);
      return token;
    };
    const raid=async(token,body)=>p.evaluate(async ({token,body})=>{
      const r=await fetch('/api/raid/'+token,{method:body?'POST':'GET',headers:{
        'Content-Type':'application/json','X-Telegram-Init-Data':Telegram.WebApp.initData},body:body?JSON.stringify(body):undefined});
      const data=await r.json();
      if(!r.ok)throw Error(data.error+' ('+r.status+')');
      return data;
    },{token,body});
    const act=(t,s,skill,target)=>raid(t,{action:'skill',skill,round:s.data.round,choice_id:s.data.players[s.actor_id].choice_id,target});
    const playFast=async opts=>{
      const t=await enter(opts);
      let s=await raid(t);
      for(let i=0;s.status==='active'&&i<60;i++){
        const f=s.data.players[s.actor_id].fighter;
        const choices=f.skill_details.filter(x=>!x.unavailable_reason&&!f.cooldowns[x.skill_id]&&f.resource>=x.cost);
        const living=Object.keys(s.data.enemies).filter(k=>s.data.enemies[k].hp>0);
        const target=s.data.winter.boss?(living.find(k=>k!=='e1')||living[0]):living[0];
        const pick=(f.hp<f.stats.max_hp*.52&&choices.find(x=>x.skill_id==='winter_aid'))||
          (f.resource<31&&choices.find(x=>x.skill_id==='winter_fizz'))||
          choices.find(x=>x.skill_id==='winter_crack')||choices.find(x=>x.skill_id==='winter_tap');
        s=await act(t,s,pick?.skill_id||'defend',target);
      }
      assert.equal(s.status,'finished');return s;
    };
    const hunt=await event('hunt',{fast:true});
    const huntToken=await enter(hunt);
    const opening=await raid(huntToken);
    const attacks=opening.data.action_queue.entries.filter(e=>e.actor.startsWith('e'));
    assert(attacks.length>=2&&attacks.length<=3);
    assert.equal(new Set(attacks.map(e=>e.at)).size,1);
    const result=await playFast(hunt);
    assert(result.data.won);
    const won=await state();
    assert.equal(won.slices,14); assert.equal(won.today,1);
    await p.reload();
    await p.getByRole('button',{name:/Продолжить охоту/}).click();
    await p.waitForURL(url=>url.pathname==='/winter/arena'&&!url.search.includes(huntToken));
    await p.locator('.raid-field').waitFor();
    const nextFight=new URL(p.url()).searchParams.get('tgWebAppStartParam').slice(2);
    const next=await raid(nextFight);
    assert(next.data.winter.options.fast);
    assert.equal((await state()).slices,14);
    await event('leave');
    await event('buy',{key:'olivier'});await event('eat',{key:'olivier'});
    assert.equal((await state()).slices,6);assert.equal((await state()).xp,65);
    const training=await playFast(await event('boss',{phase:3,fast:true}));
    assert(training.data.won);assert.equal((await state()).stones,0);assert.equal((await state()).slices,6);
    const boss=await playFast(await event('boss',{party:true,fast:true}));
    assert(boss.data.won,boss.data.result+' '+boss.data.log.slice(-4).map(e=>e.text).join(' | '));
    assert.equal(boss.data.phase,3);
    assert.equal((await state()).stones,1);
    const ordinary=await ctx.request.post(base+'/winter/api/action',{data:{op:'buy',key:'crown'}});
    assert.equal(ordinary.status(),400);
    assert.match(await ordinary.text(),/королевская косточка/);
    assert.equal((await state()).royal_stones,0);
    await event('buy',{key:'crate'});
    assert.equal((await state()).pack.crate,1);assert.equal((await state()).stones,0);
    assert.equal((await state()).slices,38);
    await event('buy',{key:'frame'});
    await event('buy',{key:'cap'});
    await p.goto(base+'/winter/arena?view=wardrobe');
    await p.getByRole('heading',{name:'Облик'}).waitFor();
    await p.locator('button[data-do="cosmetic:title:winter_cleaned"]').click();
    await p.locator('.arena-account .arena-title-tag').waitFor();
    await p.locator('button[data-do="cosmetic:frame:winter_frost"]').click();
    await p.locator('.arena-wardrobe-preview .arena-cosmetic-overlay').waitFor();
    await p.locator('button[data-do="cosmetic:hat:winter_cap"]').click();
    await p.getByRole('button',{name:'Подогнать шапку',exact:true}).click();
    const fitting=p.getByRole('dialog',{name:'Подогнать шапку'});
    await fitting.locator('.arena-fitted-hat').waitFor();
    const stage=fitting.locator('.arena-hat-preview'), r=await stage.boundingBox();
    await p.mouse.move(r.x+r.width*.5,r.y+r.height*.2);
    await p.mouse.down();
    await p.mouse.move(r.x+r.width*.57,r.y+r.height*.24,{steps:4});
    await p.mouse.up();
    const x=await fitting.locator('[data-fit=x]').inputValue();
    await fitting.locator('[data-fit=y]').evaluate(input=>{
      input.value=11;input.dispatchEvent(new Event('input',{bubbles:true}));
    });
    await fitting.locator('[data-fit=angle]').evaluate(input=>{
      input.value=12;input.dispatchEvent(new Event('input',{bubbles:true}));
    });
    await fitting.screenshot({path:shots+'/hat-fit-mobile.png'});
    await fitting.getByRole('button',{name:'Сохранить',exact:true}).click();
    await fitting.waitFor({state:'hidden'});
    await p.reload();
    await p.locator('.arena-wardrobe-preview .arena-dressed-sprite[data-angle="12"]').waitFor();
    await p.locator('.arena-wardrobe-preview .arena-cosmetic-overlay').waitFor();
    assert.equal(await p.locator('.arena-account .arena-title-tag').textContent(),'Почистил ублюдка');
    assert.equal(await p.locator('.arena-wardrobe-preview .arena-title-tag').textContent(),'Почистил ублюдка');
    await p.locator('button[data-do="tab:personal"]').click();
    await p.locator('.arena-profile-card .arena-cosmetic-overlay').waitFor();
    await p.screenshot({path:shots+'/arena-menu-mobile.png',fullPage:true});
    await p.getByRole('button',{name:'Бои',exact:true}).click();
    await p.getByRole('heading',{name:'Походы'}).waitFor();
    await p.goto(base+'/winter-review#shop');
    await p.getByRole('heading',{name:'Праздничная лавка'}).waitFor();
    await p.locator('[data-group=cosmetics]').click();
    assert(await p.getByRole('button',{name:'1 королевская косточка'}).isDisabled());
    await p.screenshot({path:shots+'/shop-mobile.png',fullPage:true});
    for(const defense of ['dodge','block']){
      const demo=await event('boss',{phase:3,defense,party:defense==='block'});
      const t=await enter(demo);
      assert.equal((await state()).active,t);
      const squad=await raid(t);
      assert.equal(squad.data.phase,3);
      await p.locator('.raid-sprite[src*="boss-3.svg"]').waitFor();
      const own=p.locator('.raid-own .arena-dressed-sprite');
      assert.equal(await own.getAttribute('data-x'),x);
      assert.equal(await own.locator(':scope > .arena-fitted-hat').count(),1);
      if(defense==='dodge')await p.screenshot({path:shots+'/boss-mobile.png',fullPage:true});
      for(let i=0;i<4&&!await p.locator('.qte-window').count();i++){
        await p.locator('[data-raid="skill:defend"]').click();
        await p.waitForTimeout(450);
      }
      await p.locator('.qte-window').waitFor({timeout:9000});
      await p.waitForTimeout(1500);
      if(defense==='dodge')assert.match(await p.locator('.qte-heading').textContent(),/почистился/);
      if(defense==='block'){
        const caption=await p.locator('.qte-heading').textContent();
        assert.match(caption,/почистился/);assert.match(caption,/Мандарин с косточками/);
      }
      await p.screenshot({path:shots+'/'+defense+'-mobile.png'});
      assert.equal(await p.locator('.qte-window canvas').count(),1);
      await p.getByRole('button',{name:/Пропустить/}).click();
      await p.locator('.qte-window').waitFor({state:'hidden',timeout:10000}).catch(()=>{});
      await event('leave');
    }
    await p.goto(base+'/winter-review#boss');
    await p.getByRole('button',{name:'Вызвать усиленного →'}).waitFor();
    assert(await p.getByRole('button',{name:'Вызвать усиленного →'}).isEnabled());
    const hardToken=await enter(await event('hard_boss',{phase:2,fast:true}));
    const hard=await raid(hardToken);
    assert.equal((await state()).royal_stones,0);
    assert.equal(hard.data.phase,2);
    assert.equal(hard.data.enemies.e1.level,25);
    assert.equal(hard.data.enemies.e1.stats.max_hp,1020);
    assert(Object.values(hard.data.players).every(player=>player.fighter.level===20));
    assert.equal(Object.keys(hard.data.players).length,2);
    assert.equal(Object.values(hard.data.enemies).filter(f=>f.hp>0).length,3);
    await p.locator('.encounter-enemy[data-winter-hard]').first().waitFor();
    assert(await p.locator('.raid-field .raid-hud').evaluateAll(huds=>{
      const rects=huds.map(hud=>hud.getBoundingClientRect());
      return rects.every((a,i)=>rects.slice(i+1).every(b=>a.right<=b.left||b.right<=a.left||a.bottom<=b.top||b.bottom<=a.top));
    }), 'Hard boss and minion/ally HP panels must not overlap');
    await p.locator('.raid-field').screenshot({path:shots+'/hard-boss-mobile.png'});
    const guard=p.getByRole('button',{name:/Мандариновая свита/});
    await guard.waitFor();
    assert.match(await guard.locator('image').getAttribute('href'),/status-retinue\.webp/);
    await guard.click();
    await p.getByText(/снижают прямой урон по боссу на 36%/).waitFor();
    await p.locator('.raid-field').screenshot({path:shots+'/hard-retinue-status.png'});
    await event('leave');
    const other=await browser.newPage({viewport:{width:1280,height:900}});
    await other.goto(base+'/winter-review#boss');
    await other.getByRole('heading',{name:'Ублюдок ебаный'}).waitFor();
    await other.screenshot({path:shots+'/boss-desktop.png',fullPage:true});
    const independent=await other.request.get(base+'/winter/api/state');
    assert.equal((await independent.json()).wallet.xp,0);
    await other.goto(base+'/winter/arena');
    await other.getByRole('button',{name:'Бои',exact:true}).click();
    await other.getByRole('button',{name:'Рейды',exact:true}).click();
    await other.locator('[data-do="raidcreate:mimic"]').click();
    await other.locator('[data-raid="start"]').click();
    const hat=other.locator('.raid-enemy .raid-sprite > .arena-fitted-hat');
    await hat.waitFor();
    assert.equal(await other.locator('.raid-ally .arena-fitted-hat').count(),0);
    const sprite=other.locator('.raid-enemy .arena-dressed-sprite');
    assert(await sprite.evaluate(el=>{
      el.style.animation='none';el.style.transform='none';
      const hat=el.querySelector('.arena-fitted-hat'),art=el.querySelector('.arena-sprite-art');
      const before=[hat.getBoundingClientRect().x,art.getBoundingClientRect().x];
      el.style.transform='translateX(-36px)';
      const after=[hat.getBoundingClientRect().x,art.getBoundingClientRect().x];
      el.style.animation='';el.style.transform='';
      return after.every((x,i)=>Math.abs(x-before[i]+36)<1);
    }));
    await other.locator('.raid-field').screenshot({path:shots+'/winter-raid-hat.png'});
    assert.deepEqual(errors,[]);
    console.log('winter preview: wallet, real battle, shop/XP, boss phases, dodge/block, mobile and isolated session OK');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
