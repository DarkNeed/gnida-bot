// Point this at an editor with a disposable draft file.
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const base=process.env.HAT_EDITOR_TEST_URL||'http://127.0.0.1:8177';
const lei='/static/assets/lei_heng.png';

(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1200,height:875}});
    await page.goto(base);
    const hat=page.locator('.stage:not(.loading) .arena-fitted-hat');
    await hat.waitFor();
    assert.equal(await page.locator('#name').innerText(),'Лей Хенг');
    const x=page.locator('[data-fit=x]');
    await page.locator('#zoom').click();
    assert.equal(await page.locator('#zoom').getAttribute('aria-pressed'),'true');
    const r=await hat.boundingBox(),before=Number(await x.inputValue());
    await page.mouse.move(r.x+r.width/2,r.y+r.height/2);
    await page.mouse.down();
    await page.mouse.move(r.x+r.width/2+10,r.y+r.height/2+5,{steps:4});
    await page.mouse.up();
    const dragged=Number(await x.inputValue());
    assert(dragged<before,'dragging right on mirrored art should decrease the source x coordinate');
    await page.locator('#stage').press('Shift+ArrowLeft');
    const changed=Number(await x.inputValue());
    assert(Math.abs(changed-dragged-1)<.11);
    await page.locator('#save').click();
    await page.waitForFunction(()=>document.querySelector('#note').textContent.startsWith('Сохранено в локальный файл'));
    const draft=await (await page.request.get(base+'/draft.json')).json();
    assert.equal(draft.fits[lei].x,changed);
    await page.reload();
    await hat.waitFor();
    assert.equal(Number(await x.inputValue()),changed);
    await page.locator('#next').click();
    await page.waitForFunction(()=>document.querySelector('#name').textContent!=='Лей Хенг');
    await page.locator('#query').fill('Лей');
    assert.equal(await page.locator('#bosses button').count(),1);
    await page.locator('#bosses button').click();
    await page.locator('#reset').click();
    await page.locator('#save').click();
    await page.waitForFunction(()=>document.querySelector('#note').textContent.startsWith('Сохранено в локальный файл'));
    assert.equal((await (await page.request.get(base+'/draft.json')).json()).fits[lei],undefined);
    const mobile=await browser.newPage({viewport:{width:390,height:844},hasTouch:true,isMobile:true});
    await mobile.goto(base);
    await mobile.locator('.arena-fitted-hat').waitFor();
    assert(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    console.log('Boss hat editor: mirrored zoom drag, nudging, saves, reload, filtering and reset work.');
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
