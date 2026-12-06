/* Lossless atlas slicing + mobile WebP export; never color-keys the background. */
const sharp=require('sharp');
const fs=require('node:fs/promises');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const masters=path.join(root,'art','winter-v2');
const dest=path.join(root,'webapp','assets','winter-v2');

const atlases={
  mobs:[2,2,['dash','seeds','rot','crate'],384],
  boss:[2,2,['boss','boss-2','boss-3','puddle'],448],
  decor:[3,2,['snowflake','hat','hat-knit','garland','tree','frost'],384],
  shop:[3,3,['olivier','herring','mittens','shop-pom','lights','slice','stone','crown','shop-crate'],180],
  flakes:[3,2,['flake-1','flake-2','flake-3','flake-4','flake-5','flake-6'],88],
};

async function pack(sheet,columns,rows,names,limit){
  const input=path.join(masters,sheet+'.png');
  const {data,info}=await sharp(input).ensureAlpha().raw().toBuffer({resolveWithObject:true});
  const {width,height}=info;
  const strongest=Array(names.length).fill(null);
  const seen=new Uint8Array(width*height), queue=new Int32Array(width*height);
  // Find the main silhouette of each asset before cropping: the odd branch
  // or pompom can extend a little across the nominal grid divider.
  for(let seed=0;seed<seen.length;seed++){
    if(seen[seed]||data[seed*4+3]<112)continue;
    let tail=1,head=0,x0=width,y0=height,x1=0,y1=0,xSum=0,ySum=0;
    seen[seed]=1;queue[0]=seed;
    const enqueue=k=>{
      if(seen[k]||data[k*4+3]<112)return;
      seen[k]=1; queue[tail++]=k;
    };
    while(head<tail){
      const index=queue[head++],x=index%width,y=Math.floor(index/width);
      x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y);
      xSum+=x;ySum+=y;
      if(x>0)enqueue(index-1);
      if(x+1<width)enqueue(index+1);
      if(y>0)enqueue(index-width);
      if(y+1<height)enqueue(index+width);
    }
    const i=Math.floor(xSum/tail/width*columns)+columns*Math.floor(ySum/tail/height*rows);
    if(!strongest[i]||tail>strongest[i].size)strongest[i]={x0,x1,y0,y1,size:tail};
  }
  for(const [i,name] of names.entries()){
    const c=strongest[i],cell=width*height/names.length;
    if(!c||c.size<.01*cell||c.size>.98*cell)throw Error(sheet+'/'+name+': no transparent sprite in the cell');
    const left=Math.max(0,c.x0-3),top=Math.max(0,c.y0-3);
    const bounds={left,top,width:Math.min(width,c.x1+4)-left,height:Math.min(height,c.y1+4)-top};
    const padding=Math.max(3,Math.round(.024*Math.max(bounds.width,bounds.height)));
    await sharp(input).extract(bounds).extend({top:padding,right:padding,bottom:padding,left:padding,
      background:{r:0,g:0,b:0,alpha:0}}).resize({width:name==='garland'?640:limit,height:limit,fit:'inside',withoutEnlargement:true})
      .webp({quality:91,alphaQuality:100,effort:6}).toFile(path.join(dest,name+'.webp'));
    console.log(sheet,name,JSON.stringify(bounds));
  }
}

(async()=>{
  await fs.mkdir(dest,{recursive:true});
  const selected=new Set(process.argv.slice(2));
  const all=!selected.size;
  for(const [key,[cols,rows,names,limit]] of Object.entries(atlases))
    if(all||selected.has(key))await pack(key,cols,rows,names,limit);
  for(const key of ['plaza','plaza-clear'])if(all||selected.has(key))
    await sharp(path.join(masters,key+'.png')).resize({width:1440,withoutEnlargement:true})
      .webp({quality:84,effort:5}).toFile(path.join(dest,key+'.webp'));
  if(all||selected.has('hat-fit'))await sharp(path.join(masters,'hat-fit-v2.png'))
    .resize({width:384,withoutEnlargement:true}).webp({quality:92,alphaQuality:100,effort:6})
    .toFile(path.join(dest,'hat-fit-v2.webp'));
  if(all||selected.has('statuses'))for(const name of ['peel','opening','retinue']){
    const key='status-'+name;
    await sharp(path.join(masters,key+'.png')).resize(96,96)
      .webp({quality:91,alphaQuality:100}).toFile(path.join(dest,key+'.webp'));
  }
})().catch(e=>{console.error(e);process.exitCode=1;});
