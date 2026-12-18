const assert=require('node:assert/strict');
const {chromium}=require('playwright');

(async()=>{
  const url=process.env.WINTER_LIVE_URL,initData=process.env.WINTER_LIVE_INIT;
  assert(url&&initData,'Launch via tests/test_winter_live.py with WINTER_LIVE_BROWSER=1');
  const browser=await chromium.launch({channel:'msedge',headless:true});
  try{
    const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
    await context.route('https://telegram.org/js/telegram-web-app.js',route=>route.fulfill({
      contentType:'application/javascript',body:'window.Telegram={WebApp:{initData:'+JSON.stringify(initData)+
        ',ready(){},expand(){},setHeaderColor(){},setBackgroundColor(){}}}',
    }));
    const page=await context.newPage(),errors=[];
    page.on('pageerror',err=>errors.push(err.message));
    page.on('response',r=>{if(r.status()>=500)errors.push(r.status()+' '+r.url());});
    await page.goto(url+'/?tgWebAppStartParam=menu_'+process.env.WINTER_LIVE_CHAT);
    await page.locator('.arena-account .arena-avatar-framed .arena-avatar-frame').waitFor();
    const flake=page.locator('.arena-winter-snow .winter-flake').first();
    assert.equal(await flake.evaluate(el=>getComputedStyle(el).animationName),'arena-winter-fall');
    await page.emulateMedia({reducedMotion:'reduce'});
    assert.equal(await flake.evaluate(el=>getComputedStyle(el).animationName),'none');
    await page.getByRole('button',{name:'Настройки боя'}).click();
    const snow=page.getByLabel('Снег в меню');
    await snow.selectOption('on');
    assert.equal(await flake.evaluate(el=>getComputedStyle(el).animationName),'arena-winter-fall');
    await snow.selectOption('off');
    assert.equal(await flake.isVisible(),false);
    await snow.selectOption('auto');
    await page.getByRole('button',{name:'Закрыть настройки боя'}).click();
    await page.emulateMedia({reducedMotion:'no-preference'});
    assert.equal(await page.locator('.arena-profile-avatar .arena-avatar-frame').count(),0);
    await page.getByRole('button',{name:'Облик',exact:true}).click();
    const crate=page.locator('.arena-cosmetic-item').filter({hasText:'Ящик с табличкой «Руки прочь»'});
    await crate.getByRole('button',{name:'Надеть'}).click();
    await crate.getByRole('button',{name:'Снять'}).waitFor();
    await page.locator('.arena-wardrobe-preview .arena-avatar-framed .arena-avatar-frame').waitFor();
    await page.getByRole('button',{name:'Персонаж',exact:true}).click();
    await page.locator('.arena-season-banner').click();
    await page.getByRole('button',{name:'На охоту →'}).waitFor();
    assert.equal(await page.locator('.event-settings').isVisible(),false);
    await page.getByRole('button',{name:'02 Лавка'}).click();
    await page.getByRole('button',{name:'Салаты'}).click();
    await page.getByText('Оливье вчерашнее',{exact:true}).waitFor();
    await page.getByRole('button',{name:'03 Босс'}).click();
    await page.getByRole('button',{name:'Собрать отряд'}).click();
    await page.getByRole('button',{name:'Отправить приглашение в чат'}).click();
    await page.getByText('Приглашение отправлено в чат.').waitFor();
    await page.getByRole('button',{name:'Отменить сбор'}).click();
    await page.getByRole('heading',{name:'Сбор рейда закрыт'}).waitFor();
    await page.getByRole('link',{name:'На Ёлочную площадь'}).click();
    await page.getByRole('button',{name:'На охоту →'}).waitFor();
    await page.getByRole('button',{name:'03 Босс'}).click();
    await page.getByRole('button',{name:'Вызвать усиленного →'}).click();
    await page.getByText(/Отряд: 1 \/ 3/).waitFor();
    await page.getByRole('button',{name:'Начать бой'}).click();
    const dialogue=page.locator('.raid-dialogue[data-boss="winter_mandarin"]');
    await dialogue.waitFor();
    assert.equal(await dialogue.locator('b').textContent(),'Ублюдок ебаный');
    assert.deepEqual(await dialogue.evaluate(node=>{
      const portrait=node.querySelector('.raid-dialogue-portrait'), phase=node.dataset.phase;
      const urls=['1','2','3'].map(value=>{
        node.dataset.phase=value;
        return getComputedStyle(portrait).backgroundImage.match(/\/(boss(?:-[23])?\.webp)/)?.[1];
      });
      node.dataset.phase=phase;
      return urls;
    }),['boss.webp','boss-2.webp','boss-3.webp']);
    await page.getByRole('button',{name:'Покинуть бой без награды'}).click();
    await page.getByRole('button',{name:'Покинуть бой без награды'}).waitFor({state:'hidden'});
    await page.getByRole('link',{name:'На Ёлочную площадь'}).click();
    await page.getByRole('button',{name:'На охоту →'}).click();
    const enemies=page.locator('.winter-fight .raid-enemy .raid-sprite');
    await enemies.first().waitFor();
    assert.equal(await enemies.count(),2);
    await page.locator('.raid-ally .arena-scene-prop').waitFor();
    await page.waitForFunction(()=>[...document.querySelectorAll('.winter-fight .raid-enemy .raid-sprite')].every(img=>img.naturalWidth>0));
    const field=page.locator('.winter-fight .raid-field');
    await page.waitForFunction(()=>getComputedStyle(document.querySelector('.winter-fight .raid-field')).backgroundImage.includes('plaza-clear.webp'));
    assert((await field.boundingBox()).width<=390);
    assert.deepEqual(errors,[]);
    console.log('Live winter arena: signed entry, shop, solo hard boss, phase portraits, hunt, mobile art OK');
  }finally{
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
