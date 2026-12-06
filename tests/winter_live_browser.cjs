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
    await page.goto(url+'/?tgWebAppStartParam=menu_1');
    await page.locator('.arena-season-banner').click();
    await page.getByRole('button',{name:'На охоту →'}).waitFor();
    assert.equal(await page.locator('.event-settings').isVisible(),false);
    await page.getByRole('button',{name:'02 Лавка'}).click();
    await page.getByRole('button',{name:'Салаты'}).click();
    await page.getByText('Оливье вчерашнее',{exact:true}).waitFor();
    await page.getByRole('button',{name:'03 Босс'}).click();
    assert.equal(await page.getByRole('button',{name:'Вызвать усиленного →'}).isDisabled(),true);
    await page.getByRole('button',{name:'Собрать отряд'}).click();
    await page.getByRole('button',{name:'Поделиться приглашением'}).waitFor();
    await page.getByRole('button',{name:'Отменить сбор'}).click();
    await page.getByRole('heading',{name:'Сбор рейда закрыт'}).waitFor();
    await page.getByRole('link',{name:'На Ёлочную площадь'}).click();
    await page.getByRole('button',{name:'На охоту →'}).click();
    const enemies=page.locator('.winter-fight .raid-enemy .raid-sprite');
    await enemies.first().waitFor();
    assert.equal(await enemies.count(),2);
    await page.waitForFunction(()=>[...document.querySelectorAll('.winter-fight .raid-enemy .raid-sprite')].every(img=>img.naturalWidth>0));
    const field=page.locator('.winter-fight .raid-field');
    await page.waitForFunction(()=>getComputedStyle(document.querySelector('.winter-fight .raid-field')).backgroundImage.includes('plaza-clear.webp'));
    assert((await field.boundingBox()).width<=390);
    assert.deepEqual(errors,[]);
    console.log('Live winter arena: signed entry, shop, boss lobby, hunt, mobile art OK');
  }finally{
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
