// Developer contact sheet: grid coordinates are relative to the full sprite.
const fs=require('node:fs');
const sharp=require('sharp');
const root='webapp/assets/';
const headMode=process.argv.includes('--heads');
const names=[
  ...fs.readdirSync(root).filter(n=>/^(mimic|kit|doofenshmirtz|lei_heng|whaler|chaplain).*\.png$/.test(n)&&!/(background|hall)/.test(n)),
  ...['nazarick','nazarick-dungeon-v2','ainz'].flatMap(dir=>fs.existsSync(root+dir)?fs.readdirSync(root+dir).filter(n=>n.endsWith('.png')&&!/(_thumb|-prop-|-qte-|staff_floating)/.test(n)).map(n=>dir+'/'+n):[]),
  ...['warrior','mage','priest','hunter'].map(n=>'rpg/'+n+'.png'),
];
(async()=>{
  fs.mkdirSync('output/winter-review',{recursive:true});
  if(headMode){
    const w=240,h=174,cols=5;
    const cells=await Promise.all(names.map(async name=>{
      const input=sharp(root+name), meta=await input.metadata();
      const fraction=/gargantua|victim|cocytus/.test(name)?.64:.43;
      const cut=Math.floor(meta.height*fraction);
      const {data,info:{width,height}}=await input.extract({left:0,top:0,width:meta.width,height:cut})
        .resize(w-20,h-30,{fit:'inside'}).png().toBuffer({resolveWithObject:true});
      const left=Math.floor((w-width)/2),top=16;
      const lines=Array.from({length:9},(_,i)=>{
        const k=(i+1)*.1,x=left+width*k,y=top+height*k/fraction;
        return '<path d="M'+x+' '+top+'v'+height+'"/><text x="'+x+'" y="10">'+(i+1)+'</text>'+
          (k<=fraction?'<path d="M'+left+' '+y+'h'+width+'"/><text x="'+(left-6)+'" y="'+y+'">'+(i+1)+'</text>':'');
      }).join('');
      const svg='<svg width="'+w+'" height="'+h+'" xmlns="http://www.w3.org/2000/svg"><style>text{fill:white;font:9px monospace;text-anchor:middle}path{stroke:#8ad6e2;stroke-width:.7;stroke-dasharray:2 3;opacity:.6}</style>'+lines+
        '<text x="'+(w/2)+'" y="'+(h-4)+'">'+name.split('/').at(-1)+' '+meta.width+'×'+meta.height+'</text></svg>';
      return sharp({create:{width:w,height:h,channels:4,background:'#23313d'}})
        .composite([{input:data,left,top},{input:Buffer.from(svg)}]).png().toBuffer();
    }));
    for(let from=0;from<cells.length;from+=20){
      const group=cells.slice(from,from+20);
      await sharp({create:{width:w*cols,height:h*Math.ceil(group.length/cols),channels:4,background:'#23313d'}})
        .composite(group.map((input,i)=>({input,left:(i%cols)*w,top:Math.floor(i/cols)*h})))
        .png().toFile('output/winter-review/hat-heads-'+(1+from/20)+'.png');
    }
    return;
  }
  const cells=await Promise.all(names.map(async name=>{
    const {data,info:{width,height}}=await sharp(root+name).resize(132,132,{fit:'inside'}).png().toBuffer({resolveWithObject:true});
    const label=name.split('/').at(-1).replace('.png',''),left=Math.floor((144-width)/2),top=Math.floor((139-height)/2);
    const lines=[.25,.5,.75].map(x=>'<path d="M'+(left+width*x)+' '+top+'v'+height+' M'+left+' '+(top+height*x)+'h'+width+'"/>').join('');
    const markup='<svg width="144" height="159" xmlns="http://www.w3.org/2000/svg"><g fill="none" stroke="#96cad8" stroke-opacity=".65"><rect x="'+left+'" y="'+top+'" width="'+width+'" height="'+height+'"/>'+lines+'</g><text x="72" y="154" fill="white" font-family="monospace" font-size="9" text-anchor="middle">'+label+'</text></svg>';
    return sharp({create:{width:144,height:159,channels:4,background:'#23313d'}}).composite([{input:data,left,top},{input:Buffer.from(markup)}]).png().toBuffer();
  }));
  const width=8;
  await sharp({create:{width:144*width,height:159*Math.ceil(cells.length/width),channels:4,background:'#23313d'}})
    .composite(cells.map((input,i)=>({input,left:(i%width)*144,top:Math.floor(i/width)*159})))
    .png().toFile('output/winter-review/hat-anchor-grid.png');
})().catch(error=>{console.error(error);process.exitCode=1;});
