/* Export the three generated transparent 3×2 sheets as small WebP atlas sprites. */
const sharp=require('sharp');
const path=require('node:path');
const dest=path.resolve(__dirname,'../webapp/assets/kingdom-paint');
const groups=[
 ['oak','pines','coppice','slate','crags','boulders'],
 ['bog-tree','cypresses','reeds','pool','puddles','moss-rock'],
 ['snow-firs','snow-pine','frost-brush','snow-crags','snow-rocks','snowdrift'],
];

async function pack(sheet,names){
 const image=sharp(sheet),meta=await image.metadata();
 if(!meta.hasAlpha)throw Error(sheet+': expected a transparent PNG');
 for(const [i,name] of names.entries()){
  const c=i%3,r=Math.floor(i/3);
  const left=Math.round(c*meta.width/3),top=Math.round(r*meta.height/2);
  const width=Math.round((c+1)*meta.width/3)-left,height=Math.round((r+1)*meta.height/2)-top;
  const {data,info}=await image.clone().extract({left,top,width,height}).ensureAlpha().raw().toBuffer({resolveWithObject:true});
  let x0=width,y0=height,x1=-1,y1=-1,visible=0;
  for(let y=0;y<height;y++)for(let x=0;x<width;x++)if(data[(y*width+x)*info.channels+3]>=32){
   x0=Math.min(x,x0);x1=Math.max(x,x1);y0=Math.min(y,y0);y1=Math.max(y,y1);visible++;
  }
  if(visible<width*height*.012||visible>width*height*.86)throw Error(sheet+': invalid sprite '+name);
  const gutter=8;
  x0=Math.max(0,x0-gutter);y0=Math.max(0,y0-gutter);
  x1=Math.min(width-1,x1+gutter);y1=Math.min(height-1,y1+gutter);
  const out=await image.clone().extract({left:left+x0,top:top+y0,width:x1-x0+1,height:y1-y0+1})
   .resize({width:192,height:192,fit:'inside',withoutEnlargement:true})
   .webp({quality:89,alphaQuality:100,effort:6}).toFile(path.join(dest,name+'-v3.webp'));
  console.log(name,out.width+'×'+out.height,out.size+' B');
 }
}

(async()=>{
 const sheets=process.argv.slice(2);
 if(sheets.length!==groups.length)throw Error('Usage: node tools/pack_kingdom_biomes.cjs temperate.png swamp.png snow.png');
 await Promise.all(groups.map((names,i)=>pack(sheets[i],names)));
})().catch(err=>{console.error(err);process.exitCode=1;});
