(() => {
  'use strict';
  const get=id=>document.getElementById(id);
  const stage=get('stage'),node=get('sprite'),art=node.querySelector('.arena-sprite-art'),hat=node.querySelector('.arena-fitted-hat');
  const controls=Array.from(document.querySelectorAll('[data-fit]'));
  const limits={x:[0,100],y:[0,100],size:[5,95],angle:[-75,75]};
  const keys=Object.keys(limits),pending=new Map();
  let entries=[],fits={},token='',entry=null,initial=null,current=null,mirror=false,zoom=false;
  let saving=false,loading=false,ticket=0,drag=null,focus=null;
  const format=(key,n)=>Math.round(Math.min(limits[key][1],Math.max(limits[key][0],n))*10)/10;
  const say=message=>{get('note').textContent=message;};
  const visible=()=>{
    const query=get('query').value.trim().toLocaleLowerCase().replaceAll('ё','е');
    return entries.filter(item=>(!get('group').value||item.group===get('group').value)&&
       [item.name,item.variant,item.sprite].join(' ').toLocaleLowerCase().replaceAll('ё','е').includes(query));
  };
  function buttonState(){
    get('save').disabled=saving||!pending.size;
    get('next').disabled=saving||loading||!current;
    get('reset').disabled=loading||!current;
  }
  function roster(){
    const list=get('bosses'),scroll=list.scrollTop;
    list.replaceChildren();
    for(const item of visible()){
      const btn=document.createElement('button'),label=document.createElement('span'),badge=document.createElement('span');
      label.textContent=item.name;btn.type='button';btn.dataset.sprite=item.sprite;
      btn.setAttribute('aria-current',String(entry?.sprite===item.sprite));
      badge.className='badge'+(pending.has(item.sprite)?' dirty':'');
      badge.textContent=pending.has(item.sprite)?'Черновик':Object.hasOwn(fits,item.sprite)?'✓':'';
      btn.append(label,badge);
      if(item.variant){const hint=document.createElement('small');hint.textContent=item.variant;btn.append(hint);}
      btn.addEventListener('click',()=>select(item));list.append(btn);
    }
    list.scrollTop=scroll;
    get('progress').textContent=`Сохранено ${Object.keys(fits).length} из ${entries.length}`+
      (pending.size?` · не сохранено: ${pending.size}`:'');
    buttonState();
  }
  function viewpoint(){
    const g=ArenaHats.geometry(node);
    get('flip').setAttribute('aria-pressed',String(mirror));
    get('zoom').setAttribute('aria-pressed',String(zoom));
    if(!g)return;
    const width=node.clientWidth,scale=zoom?2.3:1,xf=focus??current??initial;
    const x=g.left+g.width*(xf?.x??50)/100,y=g.top+g.height*(xf?.y??20)/100;
    const dx=zoom?width/2-(mirror?width-x:x)*scale:0;
    const dy=zoom?node.clientHeight*.48-y*scale:0;
    node.style.transform=`translate(${dx}px,${dy}px) scale(${scale})`+(mirror?` translateX(${width}px) scaleX(-1)`:'');
    ArenaHats.layout(node);
  }
  function apply(next,edited=false){
    current=Object.fromEntries(keys.map(key=>[key,format(key,next[key])]));
    if(edited){
      pending.set(entry.sprite,current);
      get('progress').textContent=`Сохранено ${Object.keys(fits).length} из ${entries.length} · не сохранено: ${pending.size}`;
      const label=Array.from(get('bosses').children).find(e=>e.dataset.sprite===entry.sprite)?.querySelector('.badge');
      if(label){label.textContent='Черновик';label.classList.add('dirty');}
      say('Изменения в черновике. Сохрани перед закрытием.');
    }
    for(const input of controls){
      const k=input.dataset.fit;input.value=current[k];
      input.parentElement.querySelector('output').value=current[k]+(k==='angle'?'°':'%');
    }
    node._hatFit=current;ArenaHats.layout(node);
    buttonState();
  }
  async function select(item){
    const id=++ticket;
    entry=item;mirror=item.mirror;initial=current=focus=null;
    stage.classList.add('loading');loading=true;
    get('variant').textContent=[item.group,item.variant].filter(Boolean).join(' · ');
    get('name').textContent=item.name;art.alt=item.name;art.src=item.sprite;
    roster();
    try{
      await art.decode();
      if(id!==ticket)return;
      initial=ArenaHats.auto(art,true);
      apply(pending.get(item.sprite)??fits[item.sprite]??initial);
      focus=current;viewpoint();stage.classList.remove('loading');say('');
    }catch{
      if(id===ticket)say('Не удалось загрузить этот спрайт.');
    }finally{if(id===ticket){loading=false;buttonState();}}
  }
  function pointer(ev){
    const box=node.getBoundingClientRect(),g=ArenaHats.geometry(node);
    if(!g||!box.width||!box.height)return;
    const lx=(ev.clientX-box.left)*node.clientWidth/box.width,ly=(ev.clientY-box.top)*node.clientHeight/box.height;
    return {x:((mirror?node.clientWidth-lx:lx)-g.left)/g.width*100,y:(ly-g.top)/g.height*100};
  }
  stage.addEventListener('pointerdown',ev=>{
    if(!current||saving||ev.button!==0||stage.classList.contains('compare'))return;
    const p=pointer(ev);if(!p)return;
    ev.preventDefault();
    stage.focus({preventScroll:true});
    const onHat=ev.target===hat;
    drag={id:ev.pointerId,dx:onHat?current.x-p.x:0,dy:onHat?current.y-p.y:0};
    stage.setPointerCapture(ev.pointerId);stage.classList.add('dragging');
    if(!onHat)apply({...current,...p},true);
  });
  stage.addEventListener('pointermove',ev=>{
    if(!current||drag?.id!==ev.pointerId)return;
    const p=pointer(ev);if(p)apply({...current,x:p.x+drag.dx,y:p.y+drag.dy},true);
  });
  for(const event of ['lostpointercapture','pointercancel'])stage.addEventListener(event,()=>{
    drag=null;stage.classList.remove('dragging');
  });
  stage.addEventListener('keydown',ev=>{
    const dirs={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
    if(!current||saving||!dirs[ev.key])return;
    ev.preventDefault();
    const [x,y]=dirs[ev.key],step=ev.shiftKey?1:.2;
    apply({...current,x:current.x+x*step*(mirror?-1:1),y:current.y+y*step},true);
  });
  for(const input of controls)input.addEventListener('input',()=>{
    if(current&&!saving)apply({...current,[input.dataset.fit]:Number(input.value)},true);
  });
  get('flip').onclick=()=>{mirror=!mirror;viewpoint();};
  get('zoom').onclick=()=>{zoom=!zoom;focus=current;viewpoint();};
  get('compare').onclick=()=>{
    get('compare').setAttribute('aria-pressed',String(stage.classList.toggle('compare')));
  };
  get('reset').onclick=()=>{
    if(!current||saving)return;
    apply(initial);focus=current;
    const saved=Object.hasOwn(fits,entry.sprite);
    if(saved)pending.set(entry.sprite,null);
    else pending.delete(entry.sprite);
    viewpoint();roster();say(saved?'Возвращена исходная посадка. Сохрани, чтобы убрать правку из файла.':'Возвращена исходная посадка.');
  };
  async function save(next=false){
    if(saving)return;
    const old=entry;
    if(next&&current&&!pending.has(old.sprite)&&!Object.hasOwn(fits,old.sprite))pending.set(old.sprite,current);
    if(pending.size){
      const submitted=Object.fromEntries(pending);
      saving=true;buttonState();
      try{
        const res=await fetch('/api/save',{method:'POST',headers:{
          'Content-Type':'application/json','X-Hat-Editor-Token':token,
        },body:JSON.stringify(submitted)});
        if(!res.ok)throw Error(await res.text());
        fits=(await res.json()).fits;pending.clear();
      }catch(error){say('Не сохранено. '+error.message);return;}
      finally{saving=false;roster();}
    }
    if(next&&entry===old){
      const list=visible(),index=list.findIndex(item=>item===old);
      if(index>=0&&index+1<list.length)await select(list[index+1]);
    }
    say('Сохранено в локальный файл. Боевой пресет не изменён.');
  }
  get('save').onclick=()=>save();
  get('next').onclick=()=>save(true);
  get('query').addEventListener('input',roster);
  get('group').addEventListener('change',roster);
  new ResizeObserver(viewpoint).observe(stage);
  window.addEventListener('beforeunload',ev=>{if(pending.size){ev.preventDefault();ev.returnValue='';}});
  (async()=>{
    try{
      const response=await fetch('/api/state',{cache:'no-store'});
      if(!response.ok)throw Error(await response.text());
      const data=await response.json();({entries,fits,token}=data);hat.src=data.cap;
      for(const name of new Set(entries.map(e=>e.group))){
        get('group').append(new Option(name,name));
      }
      ArenaHats.mount(stage);
      await select(entries[0]);
    }catch(error){say(error.message);}
  })();
})();
