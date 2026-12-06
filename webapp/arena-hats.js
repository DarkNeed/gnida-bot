(() => {
  'use strict';
  // Player-approved boss fittings, bound to the exact art file. Do not
  // apply them to equipped player hats that happen to use the same sprite.
  const bossHeads = {
    "/static/assets/assassin.png": [66.5, 14, 32.3, -33.6],
    "/static/assets/casino/gambler.png": [57.8, 4.6, 22.4, -17.1],
    "/static/assets/chaplain.png": [49.7, 29.4, 13.9, -4],
    "/static/assets/chaplain_phase_four.png": [50.5, 16.3, 25, -5],
    "/static/assets/chaplain_phase_three.png": [48.3, 30.2, 15.2, 5],
    "/static/assets/cultist.png": [49, 17, 25.7, -30.3],
    "/static/assets/cutie.png": [57, 9.7, 23, 10.3],
    "/static/assets/doofenshmirtz.png": [59, 8, 18, -6],
    "/static/assets/guild/ancient-v1.png": [19.7, 14, 19, 15.8],
    "/static/assets/guild/chest_mimic-v2.png": [50.5, 19.9, 33.6, 0],
    "/static/assets/guild/deathlord-v1.png": [46.1, 7.5, 15.9, 0],
    "/static/assets/guild/dragon-v1.png": [19, 14, 19, 24.5],
    "/static/assets/guild/goblin-v1.png": [38, 11, 33, 11.4],
    "/static/assets/guild/golem-v1.png": [33.6, 12, 17.2, 0],
    "/static/assets/guild/lich-v1.png": [48.3, 10.4, 18.5, -10.6],
    "/static/assets/guild/orc-v1.png": [41.7, 9.7, 22, 20.2],
    "/static/assets/guild/shaman-v1.png": [39.5, 20.7, 29.7, 31.1],
    "/static/assets/guild/slime-v1.png": [33.6, 22.9, 46.8, 37.7],
    "/static/assets/guild/spider-v1.png": [37.3, 39.7, 27, 0],
    "/static/assets/guild/troll-v1.png": [40.2, 14, 20, 19.1],
    "/static/assets/guild/wolf-v1.png": [16.8, 25, 36.3, 19.1],
    "/static/assets/guild/wraith-v1.png": [47.5, 9, 17.2, 9.2],
    "/static/assets/guild/wyvern-v1.png": [15.4, 31.6, 26.4, 16.9],
    "/static/assets/index.png": [48, 7.5, 22, 0],
    "/static/assets/jock.png": [52.7, 6, 24, 0],
    "/static/assets/kit.png": [54.1, 16.3, 11.3, 3],
    "/static/assets/kit_phase_three.png": [53.4, 15.5, 15.9, 0],
    "/static/assets/kit_phase_two.png": [63.6, 29.4, 13.9, 8],
    "/static/assets/lei_heng.png": [39.5, 3.8, 16, 5],
    "/static/assets/middle.png": [49, 6, 25.1, 0],
    "/static/assets/mimic.png": [67.3, 17.7, 17.2, 9.2],
    "/static/assets/mimic_final.png": [67.3, 19.2, 19.1, 14.7],
    "/static/assets/nazarick-dungeon-v2/aura.png": [58, 17, 32.3, 4],
    "/static/assets/nazarick-dungeon-v2/cocytus.png": [46.8, 43, 19.1, 7],
    "/static/assets/nazarick-dungeon-v2/cz.png": [56, 27, 23, 5],
    "/static/assets/nazarick-dungeon-v2/entoma.png": [36.6, 23.6, 26, 5],
    "/static/assets/nazarick-dungeon-v2/gargantua-phase2-v1.png": [53.4, 35.3, 28, -16],
    "/static/assets/nazarick-dungeon-v2/gargantua-v2.png": [55, 42.6, 29, -12.8],
    "/static/assets/nazarick-dungeon-v2/lupusregina.png": [51.2, 11.9, 24, 0.4],
    "/static/assets/nazarick-dungeon-v2/mare.png": [43.9, 13.3, 33.6, -6],
    "/static/assets/nazarick-dungeon-v2/narberal.png": [49, 9.5, 22, -6],
    "/static/assets/nazarick-dungeon-v2/sebas.png": [43.1, 5.5, 23, -6],
    "/static/assets/nazarick-dungeon-v2/sebas_dragon.png": [38, 20, 26.4, -10],
    "/static/assets/nazarick-dungeon-v2/solution.png": [54.8, 18, 25, -6],
    "/static/assets/nazarick-dungeon-v2/victim.png": [32.9, 49, 38, -8],
    "/static/assets/nazarick-dungeon-v2/yuri.png": [43, 10, 24, -4],
    "/static/assets/nazarick/ainz-axe-v3.png": [58.5, 11.2, 18, 10.3],
    "/static/assets/nazarick/ainz-blades-v3.png": [45, 16.3, 20.5, 0.4],
    "/static/assets/nazarick/ainz-bow-v3.png": [60, 23.6, 25.1, 10.3],
    "/static/assets/nazarick/ainz-death-v3.png": [47.5, 4.6, 19.8, 11.4],
    "/static/assets/nazarick/ainz-mage-v3.png": [51.9, 12.6, 23, -3],
    "/static/assets/nazarick/ainz-warrior-v3.png": [53.4, 5.3, 22, 5],
    "/static/assets/nazarick/ainz.png": [45, 5, 20, 0],
    "/static/assets/nazarick/ainz_front.png": [47.5, 5, 16.5, 0],
    "/static/assets/nazarick/ainz_unbound.png": [44.6, 5, 15.2, 0],
    "/static/assets/nazarick/albedo1.png": [57, 15.5, 23, 4],
    "/static/assets/nazarick/albedo2.png": [52.7, 19.2, 14.5, -8.4],
    "/static/assets/nazarick/demiurge1.png": [46.8, 6, 21, -6.2],
    "/static/assets/nazarick/demiurge2.png": [41, 11, 19, 8],
    "/static/assets/nazarick/pandora.png": [37.3, 7.5, 21.8, -35.8],
    "/static/assets/nazarick/shalltear1.png": [46.8, 8.5, 22, -6],
    "/static/assets/nazarick/shalltear2.png": [59.2, 15.5, 21.1, -9.5],
    "/static/assets/nerd.png": [46.8, 7.5, 21, 15.8],
    "/static/assets/pinky.png": [57, 7.5, 22, 0],
    "/static/assets/ragamuffin.png": [56.3, 6.8, 29, -21.5],
    "/static/assets/ring.png": [44, 6.8, 26.4, -19.3],
    "/static/assets/rpg/hunter.png": [50.5, 9.7, 23.8, 14.7],
    "/static/assets/rpg/mage.png": [45, 6.8, 22, -4],
    "/static/assets/rpg/priest.png": [47.5, 11.9, 26, 3.7],
    "/static/assets/rpg/warrior.png": [53, 6, 23, 5],
    "/static/assets/thumb.png": [46.8, 6, 22, 0],
    "/static/assets/whaler.png": [52, 8, 23, 7],
  };
  // Brim center at the upper forehead/crown, measured against each original
  // sprite (including transparent margins): [x%, y%, cap width % of short side, tilt].
  const heads = {
    chaplain:[51,8,27,-5],chaplain_phase_three:[50,9,26,5],chaplain_phase_four:[61,10,25,-5],
    doofenshmirtz:[59,8,18,-6],lei_heng:[40.5,7.7,16,5],whaler:[52,8,23,-9],
    kit:[55,10,20,3],kit_phase_two:[60,16.5,21,8],kit_phase_three:[50,10,24,0],
    mimic:[65,20.5,23,7],mimic_final:[65,19.5,22,7],
    'ainz-axe-v1':[62,23,17,6],'ainz-axe-v2':[43,10,20,-7],'ainz-axe-v3':[57,12.5,18,0],
    'ainz-blades-v1':[43,7.5,19,-9],'ainz-blades-v2':[50,10,22,-6],'ainz-blades-v3':[45,12.5,19,8],
    'ainz-bow-v1':[60,19,18,4],'ainz-bow-v2':[61,23,20,4],'ainz-bow-v3':[56,23.5,24,5],
    'ainz-death-v2':[50,9,19,-3],'ainz-death-v3':[47,6,20,-2],
    'ainz-mage-v2':[48,10,20,4],'ainz-mage-v3':[47,15,23,-3],
    'ainz-warrior-v1':[65,10.5,21,6],'ainz-warrior-v2':[60,9.5,22,6],'ainz-warrior-v3':[53,9,22,5],
    ainz:[45,5,20,0],ainz_front:[45,5,20,0],ainz_unbound:[47,5,21,0],
    albedo1:[59,17,23,4],albedo2:[58,23,21,3],demiurge1:[45,7.5,21,7],demiurge2:[41,11,19,8],
    pandora:[37,8.5,24,9],shalltear1:[44,8.5,22,-6],shalltear2:[61,15.5,18,3],
    aura:[58,17,23,4],mare:[44,11,25,-6],cocytus:[52,43,26,7],
    gargantua:[52,31,27,4],'gargantua-v2':[55,40,29,4],'gargantua-phase2-v1':[42,32.5,28,-8],
    sebas:[43,5.5,23,-6],sebas_dragon:[38,20,31,-10],victim:[36,49,38,-8],
    cz:[56,27,23,5],entoma:[38,22,26,5],lupusregina:[55,11.5,24,6],
    narberal:[49,9.5,22,-6],solution:[54,18,25,-6],yuri:[43,10,24,-4],
    warrior:[53,8.5,23,5],mage:[45,9,22,-4],priest:[46,16,26,-6],hunter:[47,13,31,13],
  };
  const defaults = new Map(),known = new WeakSet();
  const round = n => Math.round(n);
  const clamp = (n,lo,hi) => Math.max(lo,Math.min(hi,n));
  function auto(img,boss=false) {
    const src=img.getAttribute('src')||'';
    if(boss&&Object.hasOwn(bossHeads,src))return params(...bossHeads[src]);
    const key=src.split('/').pop()?.split('.')[0];
    const preset = src.startsWith('/static/assets/')&&Object.hasOwn(heads,key)?heads[key]:null;
    if(preset)return params(...preset);
    if(defaults.has(src))return defaults.get(src);
    let base=params(50,13,27,0);
    try{
      const canvas=document.createElement('canvas'), n=64;
      canvas.width=canvas.height=n;
      const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(img,0,0,n,n);
      const pixels=ctx.getImageData(0,0,n,n).data;
      let x0=n,x1=-1,y0=n,y1=-1;
      for(let y=0;y<n;y++)for(let x=0;x<n;x++)if(pixels[4*(y*n+x)+3]>128){
        x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y);
      }
      if(x1>=x0&&y1>y0){
        const width=x1-x0+1,height=y1-y0+1;
        const lo=y0+Math.floor(height*.055), hi=y0+Math.ceil(height*.135);
        let sum=0, count=0, left=n,right=-1;
        for(let y=lo;y<=Math.min(y1,hi);y++)for(let x=x0;x<=x1;x++)if(pixels[4*(y*n+x)+3]>128){
          sum+=x;count++;left=Math.min(left,x);right=Math.max(right,x);
        }
        const bodyWidth=width*img.naturalWidth/n,bodyHeight=height*img.naturalHeight/n;
        const headWidth=(right-left+1)*img.naturalWidth/n,min=Math.min(img.naturalWidth,img.naturalHeight);
        base=params(round(100*(count?sum/count:(x0+x1)/2)/n),round(100*(y0+height*.115)/n),
          clamp(round(100*Math.min(bodyWidth*.36,bodyHeight*.205,count?headWidth*.88:Infinity)/min),13,42),0);
      }
    }catch{} // Same-origin art normally exposes alpha; defaults also work with an opaque image.
    defaults.set(src,base);
    if(defaults.size>96)defaults.delete(defaults.keys().next().value);
    return base;
  }
  function params(x,y,size,angle){return {x,y,size,angle};}
  function geometry(node){
    const img=node.querySelector('.arena-sprite-art');
    if(!img?.naturalWidth||!node.clientWidth||!node.clientHeight)return null;
    const w=node.clientWidth,h=node.clientHeight;
    const scale=Math.min(w/img.naturalWidth,h/img.naturalHeight);
    const width=img.naturalWidth*scale,height=img.naturalHeight*scale;
    const pos=getComputedStyle(img).objectPosition.split(' ').map(v=>v.endsWith('%')?Number.parseFloat(v)/100:.5);
    return {img,width,height,left:(w-width)*(pos[0]??.5),top:(h-height)*(pos[1]??.5)};
  }
  function layout(node){
    const g=geometry(node), hat=node.querySelector('.arena-fitted-hat');
    if(!g||!hat)return;
    const def=auto(g.img,node.hasAttribute('data-boss-hat'));
    const fit=node._hatFit??Object.fromEntries(Object.keys(def).map(k=>[k,node.dataset[k]===undefined?def[k]:Number(node.dataset[k])]));
    // The new asset ends at the fur, rather than extending down to the old lining.
    const crown=hat.src.endsWith('/crown.webp'), brimX=crown?50:39,brimY=crown?82:79;
    hat.style.cssText='left:'+(g.left+g.width*fit.x/100)+'px;top:'+(g.top+g.height*fit.y/100)+'px;width:'+
      Math.min(g.width,g.height)*fit.size/100+'px;transform-origin:'+brimX+'% '+brimY+'%;transform:translate(-'+brimX+'%,-'+brimY+'%) rotate('+fit.angle+'deg);visibility:visible';
  }
  const watched=new Map();
  const observer=new ResizeObserver(entries=>{
    for(const e of entries){if(e.target.isConnected)layout(e.target);else{observer.unobserve(e.target);watched.delete(e.target);}}
  });
  function mount(root){
    for(const [node] of watched)if(!node.isConnected){observer.unobserve(node);watched.delete(node);}
    for(const node of root.querySelectorAll('.arena-dressed-sprite')){
      if(!known.has(node)){
        known.add(node);node.querySelector('.arena-sprite-art').addEventListener('load',()=>layout(node));
      }
      if(!watched.has(node)){watched.set(node,true);observer.observe(node);}
      layout(node);
    }
  }
  window.ArenaHats={mount,auto,layout,geometry};
})();
