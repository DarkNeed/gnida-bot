/* Bake the atlas paint once at build time instead of filtering the map on every zoom. */
const fs=require('node:fs/promises'),path=require('node:path'),vm=require('node:vm');
const sharp=require('sharp'),{chromium}=require('playwright');
const webapp=path.resolve(__dirname,'../webapp');
const dest=path.join(webapp,'assets','kingdom-paint');

(async()=>{
 const ctx={window:{}};
 vm.runInNewContext(await fs.readFile(path.join(webapp,'kingdom-map.js'),'utf8'),ctx);
 const ground=await fs.readFile(path.join(dest,'ground-v3.webp'));
 const browser=await chromium.launch({channel:process.argv[2]||undefined,headless:true});
 try{
  const page=await browser.newPage({viewport:{width:964,height:652},deviceScaleFactor:1.75});
  for(const [name,svg] of Object.entries(ctx.window.KingdomAtlas.paintSources())){
   const embedded=svg.replace('/static/assets/kingdom-paint/ground-v3.webp','data:image/webp;base64,'+ground.toString('base64'));
   await page.setContent('<!doctype html><style>body{margin:0}svg{display:block}</style>'+embedded);
   const png=await page.locator('svg').screenshot({omitBackground:true});
   const output=await sharp(png).webp({quality:88,alphaQuality:94,effort:6}).toFile(path.join(dest,name+'-v3.webp'));
   console.log(name,output.width+'×'+output.height,output.size+' B');
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
