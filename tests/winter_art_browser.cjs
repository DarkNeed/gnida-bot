const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require('playwright');
const base=process.env.WINTER_DEMO_URL||'http://127.0.0.1:8169';
const assets='/static/assets/winter-v2/';
const output='output/winter-v2';
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 fs.mkdirSync(output,{recursive:true});
 try{
  for(const width of [390,1280]){
   const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390,isMobile:width===390});
   const errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   page.on('response',r=>{if(r.url().includes(assets)&&r.status()>=400)errors.push(r.status()+' '+r.url());});
   await page.goto(base+'/winter-review#hunt');
   await page.getByRole('heading',{name:'Ёлочная площадь'}).waitFor();
   assert.equal(await page.locator('.winter-snow .winter-flake').count(),24);
   await page.waitForFunction(()=>Array.from(document.images).every(i=>i.complete&&i.naturalWidth));
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.screenshot({path:output+'/square-'+width+'.png',fullPage:true,animations:'disabled'});
   for(const n of ['snowflake','hat','hat-knit','garland','tree','frost','boss','boss-2','boss-3','dash','seeds','rot','puddle','crate','olivier','herring','mittens','shop-pom','lights','slice','stone','crown','shop-crate','plaza-clear',...Array.from({length:6},(_,i)=>'flake-'+(i+1))]){
    const r=await page.request.get(base+assets+n+'.webp');assert.equal(r.status(),200,n);
    assert.equal(r.headers()['content-type'],'image/webp',n);
   }
   await page.locator('[data-tab="shop"]').click();
   await page.locator('[data-group="salads"]').click();
   await page.waitForFunction(()=>[...document.querySelectorAll('.event-item img')].every(i=>i.complete&&i.naturalWidth));
   await page.screenshot({path:output+'/shop-'+width+'.png',fullPage:true,animations:'disabled'});
   const r=await page.request.post(base+'/winter/api/action',{data:{op:'boss',phase:3,party:width===1280}});
   assert.equal(r.status(),200,await r.text());
   await page.goto(base+(await r.json()).url);
   await page.locator('.raid-sprite[src*="boss-3.svg"]').waitFor();
   assert(await page.locator('.raid-sprite[src*="boss-3.svg"]').evaluate((el)=>getComputedStyle(el).content.includes('winter-v2/boss-3.webp')));
   assert(await page.locator('.raid-field').evaluate((el)=>getComputedStyle(el).backgroundImage.includes('winter-v2/plaza-clear.webp')));
   assert((await page.locator('.enemy-0 .raid-art').boundingBox()).height>=(width===1280?220:140));
   assert.equal(await page.locator('.arena-winter-snow .winter-flake').count(),24);
   if(width===1280){
    const anchors=await page.locator('.raid-field').evaluate(el=>{
     const center=node=>{const r=node.getBoundingClientRect();return r.x+r.width/2;};
     return [center(el.querySelector('.raid-ally.slot-1 .raid-art')),center(el.querySelector('.enemy-2 .raid-art'))];
    });
    assert(anchors[1]-anchors[0]>135,'Allied mage and mandarin must stand in separate lanes');
   }
   await page.screenshot({path:output+'/boss-'+width+'.png',fullPage:true,animations:'disabled'});
   assert.deepEqual(errors,[]);
   await page.close();
  }
  console.log('30 WebP assets, 6 falling flake variants, clear plaza and larger boss on mobile and desktop.');
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
