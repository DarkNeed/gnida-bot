(() => {
  'use strict';
  const book=__BLOCK_BOOK__, rawRhythm=__RHYTHM__;
  const rhythm=Object.fromEntries(Object.entries(rawRhythm).map(([k,v])=>['winter_'+k,v]));
  const tau=Math.PI*2, orange='#ffa54e', pale='#ffe4a3', mint='#a4d899';
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  const sprites={};
  const spriteNames={winter_seed:'stone',winter_fruit:'dash',winter_slice:'slice',winter_hat:'hat'};
  function prepare(s,e,add,id){
    const k=(id||'').slice(7);
    if(!id?.startsWith('winter_')||!Object.hasOwn(book,k))return false;
    const i=e.index,{x,y}=s.player,angle=e.angle,sign=i%2===0?1:-1,side=sign>0?32:688,center=clamp(y,78,242);
    const shape=(h,dur,delay,w,color=orange)=>add({...h,weight:w,color,tier:w>=.5?'heavy':w>=.25?'normal':'minor'},delay,dur);
    const shot=(x,y,a,v,r,d=0,t=2,w=.18,motif='winter_seed',c=pale,extra={})=>shape(
      {type:'bullet',x,y,vx:Math.cos(a)*v,vy:Math.sin(a)*v,r,motif,...extra},t,d,w,c);
    const fan=(x,y,tx,ty,n,g,v,d=0,m='winter_seed',w=.17,c=pale)=>{
      const a=Math.atan2(ty-y,tx-x);
      for(let j=0;j<n;j++)shot(x,y,a+(j-(n-1)/2)*g,v,7,d,2.15,w,m,c);
    };
    const disc=(x,y,r,d,t,w,c=orange)=>shape({type:'circle',x,y,r,motif:'winter_pulp'},t,d,w,c);
    const growingDisc=(x,y,r,d,t,w,c,group)=>shape(
      {type:'circle',x,y,r:9,growTo:r,growSpeed:(r-9)/.54,motif:'winter_drip',damageGroup:group},t,d,w,c);
    const aimed=(bx,by,tx,ty,v,r,d,t,w,m,c,extra={})=>shot(
      bx,by,Math.atan2(ty-by,tx-bx),v,r,d,t,w,m,c,extra);
    if(k==='roll'||k==='dash'){
      const a=sign>0?0:Math.PI;
      shot(side,center,a,k==='roll'?380:300,k==='roll'?19:12,0,1.88,k==='roll'?.54:.31,'winter_fruit',orange);
      if(k==='roll'){
        shot(720-side,center,a+Math.PI,305,17,1.24,2.19,.49,'winter_fruit',orange,{turn:sign*(i%2?-1:1)*.57});
        fan(720-side,center,360,320-center,3,.30,285,1.12);
      }
    }else if(k==='juice'){
      fan(side,center,x,y,9,.145,390,0,'winter_juice',.24,orange);
      fan(720-side,320-center,x,y,6,.19,326,.60);
    }else if(k==='hat'){
      const ay=sign>0?48:272;
      shot(side,ay,Math.atan2(y-ay,x-side),330,18,0,2.54,.58,'winter_hat','#ff7271',{waveA:31*sign,waveF:4.2});
      disc(clamp(x+sign*45,52,668),center,53,.72,.32,.30);
    }else if(k==='final'){
      const gap=angle+.35;
      for(let j=0;j<8;j++){
        const a=gap+(j+.5)*tau/8,leave=.66+j*.095,b=a+1.58*sign*leave;
        shot(360+Math.cos(a)*85,160+Math.sin(a)*85,a,0,11,0,leave,.22,'winter_slice',orange,
          {orbit:true,cx:360,cy:160,orbitAngle:a,orbitSpeed:1.58*sign,orbitRadius:85,spiral:0});
        shot(360+Math.cos(b)*85,160+Math.sin(b)*85,b+sign*Math.PI/2,375,12,leave,1.96,.32,'winter_slice',orange);
      }
      shape({type:'ring',x:360,y:160,r:19,speed:240,gap,gapWidth:1.48,thickness:12},1.26,1.22,.66);
    }else if(k==='seeds')fan(side,320-center,x,y,6,.23,308);
    else if(k==='rot'){
      disc(clamp(x+sign*40,60,660),center,51,0,.65,.35,mint);
      fan(side,center,x,320-y,3,.21,225,.23,'winter_juice',.13,mint);
    }else if(k==='puddle')disc(360,160,68,0,2.95,.43,mint);
    else if(k==='hunt_dash'){
      const a=sign>0?0:Math.PI,offset=center<160?48:-48;
      shot(side,center,a,430,15,0,1.88,.35,'winter_fruit',orange);
      shot(720-side,center+offset,a+Math.PI,390,13,.56,1.94,.28,'winter_fruit',orange,{turn:sign*.21});
      for(let j=0;j<4;j++)shot(side,center+offset*(j-1.5)*.52,a+sign*(j-1.5)*.095,365,6,.24+j*.045,1.85,.13);
    }else if(k==='hunt_seeds'){
      fan(side,320-center,x,y,9,.13,410);
      fan(720-side,center,x,y,5,.19,365,.60,'winter_seed',.14);
    }else if(k==='hunt_rot'){
      disc(clamp(x+sign*35,60,660),center,51,0,.61,.32,mint);
      fan(side,center,x,320-y,5,.18,340,.19,'winter_juice',.13,mint);
      fan(720-side,320-center,x,y,4,.22,355,.66,'winter_juice',.13,mint);
    }else if(k==='hunt_puddle'){
      disc(360,160,68,0,2.95,.43,mint);
      const gap=Math.atan2(y-160,x-360);
      for(let j=0;j<6;j++){
        const a=gap+(j+1)*tau/7;
        shot(360+Math.cos(a)*55,160+Math.sin(a)*55,a,345,7,.36,1.32,.16,'winter_juice',mint);
      }
    }else if(k==='hunt_dash_v2'){
      const gap=(2+i*2)%5;
      for(let j=0;j<5;j++){
        if(j===gap)continue;
        const bx=j%2===0?side:720-side,a=bx<360?0:Math.PI;
        shot(bx,24+68*j,a,550-17*j,17,(j%3)*.10,1.37,.30,'winter_fruit',orange);
        shot(bx,24+68*j,a+sign*(j-2)*.065,480,7,.24+j*.075,1.28,.14);
      }
      [154,564].forEach((bx,j)=>{
        const by=(i+j)%2===0?12:308;
        aimed(bx,by,bx+sign*(76-152*j),320-by,490,12,.49+j*.17,.87,.23,'winter_fruit',orange);
      });
    }else if(k==='hunt_puddle_v2'){
      for(let j=0;j<6;j++){
        const cx=43+125*j+sign*(j%2===0?17:-13),cy=[40,158,280][(j+2*i)%3];
        growingDisc(cx,cy,70,.06+(j%3)*.18,1.20,.22,mint,'drizzle:'+(j%2));
      }
      growingDisc(clamp(x,18,702),clamp(y,18,302),76,.22,1.26,.37,mint,'drip_aim');
      growingDisc(360+sign*135,160,61,.64,1.02,.18,mint,'drizzle:0');
    }else if(k==='roll_v2'){
      const gap=(i*2+1)%5;
      for(let j=0;j<5;j++){
        if(j===gap)continue;
        const lane=28+j*66;
        [side,720-side].forEach((bx,n)=>{
          const a=bx<360?0:Math.PI;
          shot(bx,lane,a,525-22*n,n?15:20,(j%2)*.105+n*.32,1.45,.27,
            'winter_fruit',orange,{damageGroup:'rush:'+j});
        });
      }
      [107,275,445,613].forEach((bx,j)=>{
        const by=(i+j)%2===0?12:308;
        aimed(bx,by,bx+sign*(j%2===0?126:-126),320-by,505,13,.18+j*.09,1,.20,'winter_fruit',orange);
      });
    }else if(k==='hat_v2'){
      const wiggle=48*Math.sin(angle);
      [[side,46],[720-side,274]].forEach(([bx,by],j)=>{
        const twist=sign*(1-2*j);
        aimed(bx,by,clamp(x+wiggle*twist,18,702),clamp(y+twist*35,18,302),
          512-29*j,16,j*.24,1.53,.39,'winter_hat','#ff7271',{turn:.37*twist,waveA:19*twist,waveF:5.1});
      });
      fan(360+wiggle*2,sign>0?12:308,x,y,5,.16,430,.32,'winter_juice',.14,'#ffb194');
      growingDisc(clamp(x-wiggle*.5,20,700),clamp(y,18,302),67,.61,1.03,.28,'#ff7271','hat_landing');
    }else if(k==='final_v2'){
      const gap=angle+.35+i*.67;
      for(let j=0;j<10;j++){
        const a=gap+(j+.5)*tau/10,leave=.43+j*.052,b=a+1.81*sign*leave;
        shot(360+Math.cos(a)*86,160+Math.sin(a)*86,a,0,9,0,leave,.18,'winter_slice',orange,
          {orbit:true,cx:360,cy:160,orbitAngle:a,orbitSpeed:1.81*sign,orbitRadius:86,spiral:0});
        shot(360+Math.cos(b)*86,160+Math.sin(b)*86,b+sign*Math.PI/2,438,11,leave,1.45,.25,'winter_slice',orange);
      }
      shape({type:'ring',x:360,y:160,r:23,speed:265,gap,gapWidth:1.58,thickness:12},1.43,.86,.56);
      [[32,27],[688,27],[688,293],[32,293]].forEach(([cx,cy],j)=>
        growingDisc(cx,cy,91,.31+((j+i)%3)*.15,1.16,.33,'#ff8b67','edge'));
    }
    return true;
  }
  function block(p,seed,params){
    const id=p.skill.base_id;
    if(!id?.startsWith('winter_')||!book[id.slice(7)])return null;
    return book[id.slice(7)].map(([at,a,kind,w],i)=>({id:'block:'+i,at,angle:a+(seed%8)*Math.PI/4,kind,
      weight:w,warning:Math.max(.49,params.warning)+(kind==='wave'?.10:0),
      tier:w>=.5?'heavy':w>=.25?'normal':'minor',strike:0,resolved:false}));
  }
  function glyph(ctx,g,t){
    if(!g.motif?.startsWith('winter_'))return false;
    if(!sprites[g.motif]&&spriteNames[g.motif]&&typeof Image!=='undefined'){
      const image=new Image();image.src='/static/assets/winter-v2/'+spriteNames[g.motif]+'.webp';sprites[g.motif]=image;
    }
    ctx.translate(g.x,g.y);ctx.rotate(g.motif==='winter_fruit'?t*5:Math.atan2(g.vy,g.vx));
    const r=g.r;ctx.strokeStyle='#fff2c1';ctx.lineWidth=1.4;ctx.fillStyle=g.color||orange;
    const image=sprites[g.motif];
    if(image?.complete&&image.naturalWidth){
      const size=r*(g.motif==='winter_seed'?3:2.6);
      const w=size*Math.min(1,image.naturalWidth/image.naturalHeight);
      const h=size*Math.min(1,image.naturalHeight/image.naturalWidth);
      ctx.drawImage(image,-w/2,-h/2,w,h);
      return true;
    }
    ctx.beginPath();
    if(g.motif==='winter_hat'){
      ctx.moveTo(-.85*r,-.20*r);ctx.quadraticCurveTo(.3*r,-1.6*r,.98*r,-.72*r);ctx.lineTo(.39*r,.45*r);
      ctx.lineTo(-.7*r,.59*r);ctx.closePath();ctx.fill();ctx.stroke();
      ctx.fillStyle='#fff2df';ctx.fillRect(-.8*r,.34*r,1.38*r,.32*r);
    }else if(g.motif==='winter_slice'){
      ctx.arc(0,0,r,-.95,.95);ctx.closePath();ctx.fill();ctx.stroke();
    }else{
      ctx.ellipse(0,0,g.motif==='winter_seed'?r*1.4:r,r*.87,0,0,tau);ctx.fill();ctx.stroke();
      if(g.motif==='winter_fruit'){ctx.fillStyle='#753638';ctx.fillRect(-r*.53,-r*.26,r*.5,r*.12);ctx.fillRect(-r*.08,-r*.26,r*.5,r*.12);}
    }
    return true;
  }
  globalThis.WinterPatterns={prepare,block,rhythm,glyph};
})();
