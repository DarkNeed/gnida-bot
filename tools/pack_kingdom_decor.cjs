/* Split the generated transparent atlas decoration sheet into game-sized WebPs. */
const sharp=require('sharp');
const path=require('node:path');
const names=[
 'lanterns','garden','statue','cemetery',
 'road','atlas-banner','atlas-crown','atlas-compass',
 'event-moon','event-star','event-sun','event-cart',
 'special-watchtower','special-temple','special-wonder','special-academy',
];

async function main(){
 const source=process.argv[2];
 if(!source)throw Error('Usage: node tools/pack_kingdom_decor.cjs transparent-sheet.png [output-directory]');
 const sheet=sharp(source),meta=await sheet.metadata();
 if(!meta.hasAlpha)throw Error('Expected transparent RGBA source');
 const dest=process.argv[3]?path.resolve(process.argv[3]):path.resolve(__dirname,'../webapp/assets/kingdom-paint');
 for(const [i,name] of names.entries()){
  const c=i%4,r=Math.floor(i/4);
  const left=Math.round(c*meta.width/4),top=Math.round(r*meta.height/4);
  const width=Math.round((c+1)*meta.width/4)-left,height=Math.round((r+1)*meta.height/4)-top;
  const {data,info}=await sheet.clone().extract({left,top,width,height}).ensureAlpha().raw().toBuffer({resolveWithObject:true});
  let x0=width,y0=height,x1=-1,y1=-1,visible=0;
  for(let y=0;y<height;y++)for(let x=0;x<width;x++)if(data[(y*width+x)*info.channels+3]>=32){
   x0=Math.min(x,x0);x1=Math.max(x,x1);y0=Math.min(y,y0);y1=Math.max(y,y1);visible++;
  }
  if(visible<width*height*.05||visible>width*height*.85)throw Error('Unexpected alpha coverage: '+name);
  x0=Math.max(0,x0-4);y0=Math.max(0,y0-4);x1=Math.min(width-1,x1+4);y1=Math.min(height-1,y1+4);
  const size=name==='atlas-compass'?160:128;
  const out=await sheet.clone().extract({left:left+x0,top:top+y0,width:x1-x0+1,height:y1-y0+1})
   .resize({width:size,height:size,fit:'inside',withoutEnlargement:true})
   .webp({quality:86,alphaQuality:100,effort:6}).toFile(path.join(dest,name+'-v3.webp'));
  console.log(name,out.width+'×'+out.height,out.size+' B');
 }
}
main().catch(err=>{console.error(err);process.exitCode=1;});
