const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require('playwright');
const base=process.env.WINTER_DEMO_URL||'http://127.0.0.1:8175';
const shots='output/winter-review';
const cap='/static/assets/winter-v2/hat-fit-v2.webp';

(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true});
  fs.mkdirSync(shots,{recursive:true});
  try{
    for(const width of [390,1280]){
      const p=await browser.newPage({viewport:{width,height:880},isMobile:width<500,hasTouch:width<500});
      assert.equal((await p.goto(base+'/winter/arena?view=lei-heng')).status(),200);
      const boss=p.locator('.raid-enemy .arena-dressed-sprite');
      await boss.locator('.arena-fitted-hat').waitFor();
      assert.equal(await boss.locator('.arena-sprite-art').getAttribute('src'),'/static/assets/lei_heng.png');
      assert.equal(await boss.locator('.arena-fitted-hat').getAttribute('src'),cap);
      const actual=await boss.evaluate(node=>{
        const g=window.ArenaHats.geometry(node),art=node.querySelector('.arena-fitted-hat');
        return [100*(parseFloat(art.style.left)-g.left)/g.width,
          100*(parseFloat(art.style.top)-g.top)/g.height,
          100*parseFloat(art.style.width)/Math.min(g.width,g.height)];
      });
      assert(actual.every((n,i)=>Math.abs(n-[39.5,3.8,16][i])<.02),actual.join(', '));
      assert(await boss.locator('.arena-sprite-art').evaluate((img,[x,y])=>{
        const canvas=document.createElement('canvas');canvas.width=canvas.height=100;
        const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(img,0,0,100,100);
        return ctx.getImageData(Math.floor(x),Math.floor(y),1,1).data[3]>224;
      },actual),'The brim anchor must land on the hood, not on transparent pixels');
      // The central cutout below the front trim must not cover the character.
      assert(await boss.locator('.arena-fitted-hat').evaluate(async img=>{
        await img.decode();
        const canvas=document.createElement('canvas');canvas.width=canvas.height=100;
        const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(img,0,0,100,100);
        return ctx.getImageData(38,92,1,1).data[3]===0&&ctx.getImageData(38,70,1,1).data[3]>240;
      }));
      await p.locator('.raid-field').screenshot({path:shots+'/lei-heng-hat-'+width+'.png',animations:'disabled'});
      await p.close();
    }
    const p=await browser.newPage({viewport:{width:1280,height:900}});
    await p.goto(base+'/winter/arena?view=hat');
    await p.locator('[data-do=hatfit]').click();
    assert.equal(await p.locator('.arena-hat-fit .arena-fitted-hat').getAttribute('src'),cap);
    // Close-ups use the production renderer and keep the original boss pixels.
    await p.locator('.arena-hat-fit [data-close]').click();
    await p.evaluate(async({cap,portraits})=>{
      const grid=document.createElement('section');
      grid.style.cssText='display:grid;grid-template-columns:repeat(4,1fr);width:min(1150px,100%);margin:auto;gap:10px;background:#172532;padding:12px';
      for(const path of portraits){
        const card=document.createElement('section'),windowBox=document.createElement('div');
        const sprite=document.createElement('span'),art=new Image(),hat=new Image(),label=document.createElement('div');
        windowBox.style.cssText='overflow:hidden;height:145px;background:#243745';
        sprite.className='arena-dressed-sprite';sprite.dataset.bossHat='';
        sprite.style.cssText='width:100%;height:255px;transform-origin:50% 0';
        art.className='arena-sprite-art';art.src='/static/assets/'+path+'.png';
        hat.className='arena-fitted-hat';hat.src=cap;
        label.textContent=path.split('/').at(-1);label.style.cssText='padding:5px;text-align:center;color:white';
        sprite.append(art,hat);windowBox.append(sprite);card.append(windowBox,label);grid.append(card);
      }
      document.querySelector('#app').replaceChildren(grid);
      await Promise.all([...grid.querySelectorAll('img')].map(img=>img.decode()));
      ArenaHats.mount(grid);
      for(const sprite of grid.querySelectorAll('.arena-dressed-sprite')){
        const brim=parseFloat(sprite.querySelector('.arena-fitted-hat').style.top);
        sprite.style.transform='translateY('+(75-brim)+'px) scaleX(-1)';
      }
    },{cap,portraits:[
      'lei_heng','doofenshmirtz','whaler','mimic','kit','kit_phase_two','kit_phase_three','chaplain',
      'nazarick/ainz-mage-v3','nazarick/ainz-warrior-v3','nazarick/ainz-bow-v3','nazarick/ainz-death-v3',
      'nazarick/shalltear1','nazarick/demiurge2','nazarick/albedo2','nazarick/pandora',
      'nazarick-dungeon-v2/aura','nazarick-dungeon-v2/mare','nazarick-dungeon-v2/gargantua-v2','nazarick-dungeon-v2/cocytus',
    ]});
    await p.locator('#app > section').screenshot({path:shots+'/bosses-hat-closeups.png',animations:'disabled'});
    console.log('Lei Heng: smaller, forehead-aligned, clear cap on mobile and desktop; fitting uses the same cutout.');
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
