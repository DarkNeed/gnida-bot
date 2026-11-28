(() => {
  'use strict';
  const tg=window.Telegram?.WebApp, params=new URLSearchParams(location.search);
  const entry=(params.get('entry')||params.get('tgWebAppStartParam')||tg?.initDataUnsafe?.start_param||'').match(/^cult_(-[1-9]\d{0,15})(?:_([a-f0-9]{16}))?$/);
  const shell=document.querySelector('#cult-app'), screen=document.querySelector('#cult-screen'), notice=document.querySelector('#notice'), arena=document.querySelector('#arena');
  const wallpaper=document.querySelector('#wallpaper');
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  if(!entry||!tg?.initData){screen.textContent='Открой зал культов из Telegram командой /культ в группе.';return;}
  tg.ready?.();tg.expand?.();const base='/api/cult/'+entry[1];
  arena.href='/?tgWebAppStartParam=menu_'+entry[1]+location.hash;arena.hidden=false;
  const headers={'X-Telegram-Init-Data':tg.initData};
  let state, tab='home', busy=false, pendingTrade=null, emblems, wallpaperKey='', wallpaperURL='';
  const images=new Map();
  const btn=(text,op,cls='',arg='',disabled=false)=>`<button type="button" class="${cls}" data-op="${op}" data-arg="${esc(arg)}"${disabled?' disabled':''}>${esc(text)}</button>`;
  const fmt=n=>Number(n).toLocaleString('ru-RU');
  function alert(text='',error=false){notice.textContent=text;notice.hidden=!text;notice.classList.toggle('error',error);}
  async function json(path=base, options={}){
    let response;
    try{response=await fetch(path,{...options,headers:{...headers,...options.headers}});}
    catch{const error=new Error('Не удалось связаться с ботом. Проверь соединение и повтори.');error.network=true;throw error;}
    const data=await response.json();if(!response.ok)throw new Error(data.error||'Запрос не выполнен.');return data;
  }
  function emblem(c){return `<span class="emblem" ${c.emblem_version?`data-emblem="${esc(c.id)}" data-version="${c.emblem_version}"`:''} aria-label="Герб">${esc(state.sides[c.side].mark)}</span>`;}
  function fillEmblems(){
    emblems?.disconnect();
    const load=async el=>{
      const key=el.dataset.emblem+':'+el.dataset.version;
      try{
        if(!images.has(key)){
          images.set(key,fetch(base+'/emblem/'+el.dataset.emblem,{headers}).then(r=>{if(!r.ok)throw Error();return r.blob();}).then(b=>URL.createObjectURL(b)));
          if(images.size>24){const oldest=images.keys().next().value;images.get(oldest).then(URL.revokeObjectURL,()=>{});images.delete(oldest);}
        }
        const src=await images.get(key);if(!el.isConnected)return;
        const image=document.createElement('img');image.src=src;image.alt='';el.replaceChildren(image);
      }catch{}
    };
    if('IntersectionObserver' in window)emblems=new IntersectionObserver(entries=>entries.forEach(({target,isIntersecting})=>{if(isIntersecting){emblems.unobserve(target);load(target);}}));
    screen.querySelectorAll('[data-emblem]').forEach(el=>emblems?emblems.observe(el):load(el));
  }
  const roles={founder:'Основатель',officer:'Служитель',member:'Участник'};
  const labels={profile:'Культ',members:'Участники',shop:'Лавка',directory:'Набор',edit:'Настройки',create:'Создать культ'};
  const icons={profile:'✦',members:'◈',shop:'◇',directory:'☰',create:'+'};
  function paintWallpaper(c){
    const key=c?.wallpaper_version?`${c.id}:${c.wallpaper_version}`:'';
    if(!wallpaper||key===wallpaperKey)return;
    wallpaperKey=key;wallpaper.hidden=true;wallpaper.removeAttribute('src');
    if(wallpaperURL){URL.revokeObjectURL(wallpaperURL);wallpaperURL='';}
    if(!key)return;
    fetch(base+'/wallpaper/'+c.id,{headers}).then(r=>{if(!r.ok)throw Error();return r.blob();}).then(blob=>{
      if(wallpaperKey!==key)return;
      wallpaperURL=URL.createObjectURL(blob);wallpaper.src=wallpaperURL;wallpaper.hidden=false;
    }).catch(()=>{});
  }
  function fields(c){
    const input=(name,label,max,value)=>`<label>${label}<input name="${name}" maxlength="${max}" required value="${esc(value)}"></label>`;
    const area=(name,label,max,value)=>`<label>${label}<textarea name="${name}" maxlength="${max}">${esc(value)}</textarea></label>`;
    const select=(name,label,entries)=>`<label>${label}<select name="${name}" required><option value="">Выбрать…</option>${Object.entries(entries).map(([key,item])=>`<option value="${key}">${esc(item.name)}</option>`).join('')}</select></label>`;
    return `<div class="duo">${input('name','Название',42,c?.name)}${input('patron','Имя покровителя',48,c?.patron)}</div>${c?'':`<div class="duo">${select('side','Сторона',state.sides)}${select('direction','Направление',state.directions)}</div><p class="path-note muted" id="path-note">Сторона и направление задают бонусы вклада и ассортимент. После основания их нельзя сменить.</p>`}${area('description','Кто ваш покровитель?',350,c?.description)}${area('dogmas','Догматы культа',550,c?.dogmas)}`;
  }
  function directory(){return `<section class="stack"><div class="toolbar"><h2>Набор в чате</h2>${!state.mine?btn('Основать культ','tab','primary','create'):btn('Мой культ','mine')}</div>${state.directory.map(c=>`<article class="listing"><div class="profile">${emblem(c)}<div><b>${esc(c.name)}</b><small>${esc(c.patron)} · ур. ${c.level} · ${c.member_count}/${state.max_members}</small></div></div>${btn(c.invited?'Приглашение':'Открыть','show','',c.id)}</article>`).join('')||'<p class="muted">Сейчас нет открытого набора или личных приглашений.</p>'}</section>`;}
  function hero(c){
    if(!c)return '<section class="cult-identity"><span class="eyebrow">ОБЩИНЫ ЧАТА</span><h2>У каждого свой покровитель.</h2><p class="muted">Найди культ или собери собственный.</p></section>';
    const side=state.sides[c.side], dir=state.directions[c.direction];
    const cap=c.next_xp||c.xp||1;
    return `<section class="cult-identity"><div class="profile">${emblem(c)}<div><span class="eyebrow">${esc(side.name)} культ · ${esc(dir.name.toLowerCase())} направление</span><h2>${esc(c.name)}</h2><p class="muted">Покровитель: ${esc(c.patron)}</p></div></div><div class="identity-meta"><span class="level">УР. ${c.level}</span><small>${c.member_count}/${state.max_members} · ${c.next_xp?'Опыт '+fmt(c.xp)+' / '+fmt(c.next_xp):'Макс. уровень'}</small><div class="track"><span style="width:${Math.min(100,c.xp/cap*100)}%"></span></div></div></section>`;
  }
  function overview(c, mine){
    const side=state.sides[c.side], dir=state.directions[c.direction];
    const lore=`<section class="card stack">${c.description?`<div><h3>О покровителе</h3><p class="wrap muted">${esc(c.description)}</p></div>`:''}<div><h3>Догматы</h3><p class="wrap muted">${esc(c.dogmas||'Пока не записаны.')}</p></div><p class="path-note">${esc(side.motto)}</p></section>`;
    if(!mine)return lore+`<div class="row">${btn('К списку','tab','','directory')}${!state.mine&&(c.recruiting||c.invited)?btn('Вступить','join','primary'):''}${c.invited?btn('Отклонить','decline'):''}</div>`;
    const w=state.weekly, founder=state.mine.role==='founder', officer=state.mine.role==='officer';
    return lore+`<section class="card stack"><h3>Твой вклад · ${fmt(state.mine.balance)} знаков в лавке</h3><p class="muted">За неделю ${w.earned}/${w.limit}. За победу с сокультником — больше. ${esc(dir.note)} ${c.side==='light'?'Сторона поощряет гильдейские заказы.':'Сторона поощряет рейдовых боссов.'}</p><form class="toolbar" data-form="donate"><label>Обычные страницы · ${w.pages}/${w.page_limit} за неделю<input id="contribution-qty" name="quantity" type="number" min="1" max="${Math.max(1,w.page_limit-w.pages)}" value="1" required></label><button ${w.pages>=w.page_limit||w.earned>=w.limit?'disabled':''}>Внести</button></form></section>`+
      ((founder||officer)?`<section class="card stack"><h3>Приглашения</h3><p class="muted"><code class="command">/культ позвать</code> ответом игроку. Открытый набор виден только в мини‑аппе.</p><div class="row">${btn(c.recruiting?'Закрыть набор':'Открыть набор','recruit')}${founder?btn('Настроить культ','tab','','edit'):''}</div></section>`:'')+
      `<div class="row">${founder?(c.member_count===1?btn('Распустить культ','disband','danger'):'<small>Чтобы выйти, передай руководство во вкладке «Участники».</small>'):btn('Покинуть культ','leave','danger')}</div>`;
  }
  function roster(){return `<section class="card"><h2>Участники</h2>${state.members.map(m=>`<article class="member"><div><b>${esc(m.name)}</b> <small>· ${roles[m.role]}</small><p><small>${fmt(m.total)} вклада за всё время</small></p></div>${state.mine.role==='founder'&&m.actor!==state.actor?`<details><summary>Управление</summary><div class="row compact">${m.role==='officer'?btn('Снять','revoke','',m.actor):btn('Назначить','appoint','',m.actor)}${btn('Передать культ','transfer','',m.actor)}${btn('Исключить','kick','danger',m.actor)}</div></details>`:''}</article>`).join('')}</section>`;}
  function shop(){return `<section class="card"><div class="toolbar"><h2>Лавка</h2><span class="tag">${fmt(state.mine.balance)} знаков</span></div><p class="muted">Уровень культа открывает товары. Платишь только своим вкладом.</p>${state.shop.map(item=>`<article class="product"><div><b>${esc(item.name)}</b><p class="muted">${esc(item.description)}</p>${item.level>state.cult.level?`<small>Откроется на ${item.level} уровне</small>`:''}</div>${btn(item.owned?'Получено':`${item.price} знаков`,'buy','',item.id,item.owned||item.level>state.cult.level||state.mine.balance<item.price)}</article>`).join('')}</section>`;}
  function render(){
    const c=state.cult, mine=c&&state.mine?.cult===c.id;
    shell.dataset.side=c?.side||'';
    const keys=mine?['profile','members','shop','directory']:[...(c?['profile']:[]),'directory',...(!state.mine?['create']:[])];
    const tabs=`<nav class="cult-dock" aria-label="Разделы культа">${keys.map(key=>`<button data-op="tab" data-arg="${key}" aria-pressed="${tab===key||(tab==='edit'&&key==='profile')}"><span aria-hidden="true">${icons[key]}</span>${labels[key]}</button>`).join('')}</nav>`;
    let content='';
    if(tab==='create'&&!state.mine)content=`<form class="card stack" data-form="create"><h2>Основать культ</h2><p class="muted">Взнос: ${fmt(state.found_cost)} ₣ · в кошельке ${fmt(state.francs)} ₣. Герб можно загрузить сразу.</p>${fields()}<label>Герб (необязательно)<input name="emblem" type="file" accept="image/png,image/jpeg,image/webp"></label><div class="row"><button class="primary" ${state.francs<state.found_cost?'disabled':''}>Основать</button>${btn('Отмена','tab','','directory')}</div></form>`;
    else if(tab==='edit'&&mine&&state.mine.role==='founder')content=`<section class="card stack"><form class="stack" data-form="wallpaper"><h2>Обои культа</h2><p class="muted">Фон увидят участники и гости культа. На телефоне видна центральная часть картинки.</p><label>PNG, JPEG или WebP · до 2 МБ<input name="wallpaper" type="file" required accept="image/png,image/jpeg,image/webp"></label><div class="row"><button>Установить обои</button>${c.wallpaper_version?btn('Убрать обои','remove-wallpaper','danger'):''}</div></form></section><section class="card stack"><form class="stack" data-form="edit"><h2>Настройки культа</h2>${fields(c)}<div class="row"><button class="primary">Сохранить</button>${btn('Назад','tab','','profile')}</div></form><form class="stack" data-form="emblem"><label>Новый герб · до 512 КБ<input name="emblem" type="file" required accept="image/png,image/jpeg,image/webp"></label><div class="row"><button>Загрузить герб</button>${c.emblem_version?btn('Убрать герб','remove-emblem','danger'):''}</div></form></section>`;
    else if(tab==='directory')content=directory();
    else if(mine&&tab==='members')content=roster();
    else if(mine&&tab==='shop')content=shop();
    else if(tab==='profile'&&c)content=overview(c,mine);
    const scroll=screen.querySelector?.('.sheet-scroll'), saved=scroll?.dataset.tab===tab?scroll.scrollTop:0;
    screen.innerHTML=`${hero(c)}${content?`<div class="sheet-shade" data-op="dismiss"></div><section class="cult-sheet" role="region" aria-label="${labels[tab]}"><div class="sheet-head"><span class="sheet-grip" aria-hidden="true"></span>${btn('Свернуть','dismiss','sheet-close')}</div><div class="sheet-scroll stack" data-tab="${tab}">${content}</div></section>`:''}${tabs}`;
    if(saved)screen.querySelector('.sheet-scroll').scrollTop=saved;
    paintWallpaper(c);fillEmblems();
  }
  function validateFile(file,kind='emblem'){const wall=kind==='wallpaper';if(!file?.size||file.size>(wall?2*1024*1024:512*1024)||!['image/png','image/jpeg','image/webp'].includes(file.type))throw new Error(`Выбери PNG, JPEG или WebP размером до ${wall?'2 МБ':'512 КБ'}.`);}
  async function upload(file,kind='emblem'){validateFile(file,kind);state=await json(base+'/'+kind+'/'+state.mine.cult,{method:'PUT',headers:{'Content-Type':file.type},body:file});}
  async function load(id=''){state=await json(id?base+'?cult='+encodeURIComponent(id):base);tab=id?'profile':state.cult?'home':'directory';}
  async function act(data){
    const body={cult:state.cult?.id,...data};
    if(['buy','donate'].includes(body.op)){
      const key=JSON.stringify(body);
      if(pendingTrade?.key!==key)pendingTrade={key,nonce:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')};
      body.nonce=pendingTrade.nonce;
    }
    try{state=await json(base,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});pendingTrade=null;}
    catch(error){if(!error.network)pendingTrade=null;throw error;}
  }
  async function run(fn){if(busy)return;busy=true;alert();screen.setAttribute('aria-busy','true');try{const message=await fn();render();if(message)alert(message);}catch(error){alert(error.message,true);}finally{busy=false;screen.removeAttribute('aria-busy');}}
  screen.addEventListener('click',event=>{
    const button=event.target.closest('[data-op]');if(!button||busy)return;
    const {op,arg}=button.dataset;
    if(op==='tab'||op==='dismiss'){
      const previous=tab;tab=op==='dismiss'||tab===arg&&button.closest?.('.cult-dock')?'home':arg;alert();render();
      const focus=tab==='home'?`.cult-dock [data-arg="${previous==='edit'?'profile':previous}"]`:'.sheet-close';
      screen.querySelector?.(focus)?.focus({preventScroll:true});return;
    }
    if(op==='show'||op==='mine'){run(()=>load(arg));return;}
    const confirmText={leave:'Покинуть культ? Неиспользованные знаки вклада сгорят.',kick:'Исключить этого участника?',transfer:'Передать руководство? Ты станешь служителем.',disband:'Распустить культ навсегда? Взнос и прогресс не возвращаются.'}[op];
    if(confirmText&&!confirm(confirmText))return;
    run(async()=>{
      if(op==='remove-emblem'){state=await json(base+'/emblem/'+state.mine.cult,{method:'DELETE'});return 'Герб убран.';}
      if(op==='remove-wallpaper'){state=await json(base+'/wallpaper/'+state.mine.cult,{method:'DELETE'});return 'Обои убраны.';}
      if(op==='buy'){await act({op,item:arg});return 'Покупка получена.';}
      if(['appoint','revoke','transfer','kick'].includes(op)){await act({op,target:Number(arg)});return 'Состав обновлён.';}
      await act(op==='recruit'?{op,open:!state.cult.recruiting}:{op});
      if(['join','leave','disband'].includes(op))tab=state.cult?'home':'directory';
      return ({join:'Ты вступил в культ.',leave:'Ты покинул культ.',disband:'Культ распущен.',decline:'Приглашение отклонено.'})[op];
    });
  });
  screen.addEventListener('keydown',event=>{if(event.key==='Escape'&&tab!=='home'&&!busy){tab='home';render();screen.querySelector?.('.cult-dock button')?.focus();}});
  screen.addEventListener('change',event=>{
    const form=event.target.closest('form[data-form="create"]');if(!form||!['side','direction'].includes(event.target.name))return;
    const side=form.elements.side.value, dir=form.elements.direction.value;
    screen.querySelector('#path-note').textContent=[state.directions[dir]?.note,side==='light'?'Свет поощряет гильдейские заказы.':side==='dark'?'Тьма поощряет рейдовых боссов.':'Выбери сторону.','После основания выбор зафиксирован.'].filter(Boolean).join(' ');
  });
  screen.addEventListener('submit',event=>{
    const op=event.target.dataset.form;if(!op)return;event.preventDefault();const form=new FormData(event.target);
    run(async()=>{
      if(op==='donate'){await act({op,quantity:Number(form.get('quantity'))});return 'Страницы внесены.';}
      if(op==='emblem'||op==='wallpaper'){await upload(form.get(op),op);return op==='wallpaper'?'Обои установлены.':'Герб обновлён.';}
      if(op==='create'&&!confirm(`Основать культ за ${fmt(state.found_cost)} ₣?`))return;
      const file=form.get('emblem');if(file?.size)validateFile(file);form.delete('emblem');
      await act({op,...Object.fromEntries(form)});tab=op==='edit'?'profile':'home';
      if(file?.size){try{await upload(file);}catch(error){tab='edit';return 'Культ основан, но герб не загружен: '+error.message;}}
      return op==='create'?'Культ основан.':'Настройки сохранены.';
    });
  });
  load(entry[2]).then(render).catch(error=>{screen.textContent=error.message;});
})();
