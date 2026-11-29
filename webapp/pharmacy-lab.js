/* Fixed integer game step. pharmacy_lab.py replays the same recorded inputs. */
(() => {
  'use strict';
  function initial(c){return {value:c.mode==='heat'?390:0,speed:0,cycle:-1,progress:0,misses:0,warning:0,closed:false,pressed:false,hit:false,done:false,low:0,high:0,tick:0,strokes:[]};}
  function close(s,hit){s.closed=true;s.hit=hit;s.strokes.push(hit);if(hit)s.progress++;else s.misses++;}
  function step(c,s,held){
    if(s.done)return;
    const tick=++s.tick;
    if(tick>=c.prep){
      const pos=tick-c.prep;
      if(c.mode==='heat'){
        const i=Math.min(Math.floor(pos/80),c.centers.length-2),part=Math.min(80,pos-i*80);
        const middle=Math.floor((c.centers[i]*(80-part)+c.centers[i+1]*part)/80);
        s.low=middle-c.width;s.high=middle+c.width;
        s.speed=held?Math.min(c.push,s.speed+4):Math.max(-c.drop,s.speed-4);
        const surge=Math.floor(pos/12)%2?c.surge:-c.surge;
        s.value=Math.min(1000,Math.max(0,s.value+s.speed+surge));
        if(s.value>=s.low&&s.value<=s.high)s.progress++;
        if(s.value>s.high+82){if(++s.warning>7)s.misses++;}else s.warning=0;
        if(s.progress>=c.goal)s.done=true;
      }else{
        const cycle=Math.floor(pos/c.cycle);
        if(cycle>=3){if(!s.closed)close(s,false);s.done=true;return;}
        if(cycle!==s.cycle){if(s.cycle>=0&&!s.closed)close(s,false);Object.assign(s,{cycle,value:0,speed:0,closed:false,pressed:false,hit:false});}
        const center=c.centers[cycle];s.low=center-c.width;s.high=center+c.width;
        if(!s.closed){
          if(held){s.pressed=true;s.speed=Math.min(c.push,s.speed+6);s.value=Math.min(1000,s.value+s.speed);if(s.value>s.high)close(s,false);}
          else if(s.pressed)close(s,s.value>=s.low&&s.value<=s.high);
        }
        if(cycle===2&&s.closed)s.done=true;
      }
    }
    if(tick>=c.limit)s.done=true;
  }
  globalThis.PharmacyLab={initial,step};
})();
