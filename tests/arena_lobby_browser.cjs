const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require('playwright');
const base=process.env.WINTER_DEMO_URL||'http://127.0.0.1:8170';
const shots='output/winter-review';

async function contained(page){
  await page.locator('.arena-fighter-portrait').waitFor();
  assert(await page.evaluate(()=>{
    const frame=document.querySelector('.arena-profile-avatar');
    const outer=frame.getBoundingClientRect();
    return [...frame.querySelectorAll('img')].every(img=>{
      const inner=img.getBoundingClientRect();
      return inner.width>0&&inner.height>0&&inner.left>=outer.left-1&&inner.top>=outer.top-1&&
        inner.right<=outer.right+1&&inner.bottom<=outer.bottom+1;
    })&&document.documentElement.scrollWidth<=innerWidth;
  }));
}

(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  fs.mkdirSync(shots,{recursive:true});
  try{
    for(const width of [390,1280]){
      const context=await browser.newContext({viewport:{width,height:850},isMobile:width<500,hasTouch:width<500});
      const p=await context.newPage(),errors=[];
      p.on('pageerror',e=>errors.push(e.message));
      p.on('response',r=>{if(r.status()>=500)errors.push(r.status()+' '+r.url());});
      await p.goto(base+'/winter/arena');
      await p.locator('.arena-account .arena-tg-avatar img').waitFor();
      assert.match(await p.locator('.arena-account').innerText(),/@mandarin_hunter/);
      await contained(p);
      await p.screenshot({path:shots+'/profile-'+width+'.png'});
      const primary=p.getByRole('button',{name:'В бой',exact:true});
      await primary.click();
      await p.getByRole('button',{name:'В Пустошь',exact:true}).waitFor();
      await p.getByRole('button',{name:'Рейды',exact:true}).click();
      await p.getByRole('heading',{name:'Великая гробница Назарик'}).waitFor();
      await p.getByRole('button',{name:'Облик',exact:true}).click();
      await contained(p);
      await p.getByRole('button',{name:'Свой спрайт'}).waitFor();
      if(width===390)await p.screenshot({path:shots+'/wardrobe-'+width+'.png'});
      const access=await p.evaluate(async()=>{
        const path=document.querySelector('.arena-account [data-arena-avatar]').dataset.arenaAvatar;
        const headers={'X-Telegram-Init-Data':Telegram.WebApp.initData};
        const foreign=path.replace(/\d+$/,id=>String(Number(id)+1));
        const urls=[fetch(path,{headers}),fetch(path),fetch(foreign,{headers})];
        return (await Promise.all(urls)).map(r=>r.status);
      });
      assert.deepEqual(access,[200,400,404]);
      await p.goto(base+'/winter/arena?view=duel');
      await p.locator('.battle .hud .arena-tg-avatar img').waitFor();
      assert.equal(await p.locator('.battle .hud .arena-combat-identity').count(),2);
      assert.equal(await p.locator('.battle .hud .arena-tg-avatar img').count(),1);
      assert.match(await p.locator('.battle .hud .arena-combat-identity').allTextContents().then(v=>v.join(' ')),/Дед Мороз на подмене/);
      await p.screenshot({path:shots+'/duel-'+width+'.png'});
      await p.goto(base+'/winter/arena');
      await p.getByRole('button',{name:'Продолжить бой',exact:true}).click();
      await p.locator('.battle .hud .arena-combat-identity').first().waitFor();
      assert.deepEqual(errors,[]);
      await context.close();
    }
    const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    const page=await context.newPage();
    await page.goto(base+'/winter-review');
    for(const party of [false,true]){
      const response=await context.request.post(base+'/winter/api/action',{data:{op:'hunt',party,fast:true}});
      assert.equal(response.status(),200,await response.text());
      await page.goto(base+(await response.json()).url);
      await page.locator('.raid-field').waitFor();
      assert.equal(await page.locator('.raid-ally .arena-combat-identity').count(),party?2:0);
      assert.equal(await page.locator('.raid-enemy .arena-tg-avatar').count(),0);
      if(party){
        await page.locator('.raid-ally .arena-tg-avatar img').waitFor();
        assert(await page.locator('.raid-ally .raid-hud').evaluateAll(cards=>{
          const bounds=cards.map(card=>card.getBoundingClientRect()).sort((a,b)=>a.left-b.left);
          return bounds.every((card,index)=>index===0||bounds[index-1].right<=card.left);
        }), 'Mobile ally HP panels must not overlap');
        await page.locator('.raid-field').screenshot({path:shots+'/party-390.png'});
      }
      await context.request.post(base+'/winter/api/action',{data:{op:'leave'}});
    }
    console.log('arena lobby: contained portraits, navigation, PvP, solo and party identity, photo authorization OK');
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
