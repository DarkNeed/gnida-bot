(() => {
 'use strict';
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const coins=v=>`${Number(v||0).toLocaleString('ru-RU')} ₣`;
 const btn=(cmd,label,style='',disabled=false)=>`<button type="button" data-service="${esc(cmd)}" class="${style}" ${disabled?'disabled':''}>${esc(label)}</button>`;
 const stations={inn:{title:'Таверна',tag:'ТРАКТИРЩИК · МАЙЗЕНБЕРГ',areas:{meals:['♨','У Майзенберга'],party:['⚑','Общий стол'],scout:['⌖','Карта разведчика']}},
                 forge:{title:'Кузня',tag:'КУЗНЕЦ · АНДРЕ ИЗ АСТОРЫ',areas:{reforge:['⚒','Наковальня Андре'],salvage:['◆','Верстак'],defense:['⛨','Оборонные заказы']}}};
 function open({app,chat,town,kind,name,api,signal,onExit,onGuild,onBattle,onEquipment}){
  const conf=stations[kind],root=document.createElement('section'),life=new AbortController();
  const path=`/api/kingdom/services/${encodeURIComponent(town)}/${kind}`;
  const get=()=>api(`${path}?chat=${encodeURIComponent(chat)}`);
  let state, mode='', error='', busy=false, epoch=0, lastSpot, itemId='', pending, retry, poll;
  root.className=`city-casino city-services cs-${kind}`;
  root.innerHTML=`<header class="cc-head">${btn('exit','← В поселение','cc-back')}<div><span>${conf.tag}</span><h1>${conf.title} · ${esc(name)}</h1></div><strong class="cc-wallet">— ₣</strong></header><div class="cc-room cs-room" aria-label="${conf.title}">${Object.entries(conf.areas).map(([key,[glyph,label]])=>`<button type="button" class="cc-spot cs-spot-${key}" data-service="open:${key}"><span class="cc-glyph" aria-hidden="true">${glyph}</span><span class="cc-pin-label">${label}</span></button>`).join('')}</div><p class="cc-caption">${kind==='inn'?'Ужин перед походом, сбор отряда и новости с границ.':'Перековка, материалы и подготовка к набегу.'}</p><p class="cc-load" role="status"></p><dialog class="cc-dialog"><div class="cc-pane"></div></dialog>`;
  app.replaceChildren(root);
  const dialog=root.querySelector('dialog'),pane=root.querySelector('.cc-pane');
  signal?.addEventListener('abort',()=>life.abort(),{once:true});
  life.signal.addEventListener('abort',()=>{clearInterval(poll);if(dialog.open)dialog.close();},{once:true});
  const alive=()=>!life.signal.aborted;
  function cards(entries, action, prefix=''){
   return Object.entries(entries).map(([k,[title,text,price]])=>`<article><div><h3>${esc(title)}</h3><p>${esc(text)}</p></div>${btn(`${action}:${k}`,`${prefix}${price?coins(price):'Бесплатно'}`,'cc-gold')}</article>`).join('');
  }
  function meals(){
   return `<p class="cs-voice">«Присаживайся. Голодный герой — это будущая работа для могильщика.»</p><p>${state.resident?'Ты резидент: один бесплатный ужин в сутки, остальное со скидкой 25%.':'Резиденты получают бесплатный ужин раз в сутки и скидку 25%.'}${state.feast?' Сегодня в городе пир после победы над захватчиками.':''}</p>${state.meal?`<p class="cs-notice">На следующий поход уже взят ужин «${esc(state.meals[state.meal][0])}».</p>`:`<div class="cs-list">${cards(state.meals,'meal')}</div>`}<small>Для походов гильдии, кроме квалификации. Ужин хранится сутки. Эффекты не складываются и не действуют в PvP.</small>`;
  }
  function party(){
   const p=state.party,i=state.invasion;
   return `<div class="cs-list"><article><div><h3>Походы гильдии</h3><p>Сборы видны здесь. Сообщения в общий чат не отправляются сами.</p></div>${state.board?btn('board','К доске гильдии','cc-gold'):''}</article>${state.lobbies.map(r=>`<article><div><h3>${esc(r.name)}</h3><p>${r.members}/3 участника</p></div>${btn(`guild:${r.id}`,'Открыть сбор')}</article>`).join('')}<article><div><h3>Защита поселения</h3><p>${i.state==='quiet'?'Угроз сейчас нет.':i.battle?'Отряд уже сражается.':p?esc(p.names.join(', '))+' · '+p.names.length+'/3':'Набег ранга '+esc(i.rank)+'. Можно собрать до трёх защитников.'}</p></div>${i.battle?btn('battle','К бою'):i.state==='quiet'?'':!p?btn('gather','Собрать отряд','cc-gold'):''}</article></div>${p&&!i.battle?`<div class="cc-row">${p.mine?btn('defend','Начать бой','cc-gold'):''}${p.joined?btn('leave',p.mine?'Отменить сбор':'Выйти из отряда'):btn('join','Вступить','cc-gold',p.names.length>=3)}</div>`:''}`;
  }
  function scout(){
   const s=state.scout;
   return s?`<p class="cs-voice">«Вот кто бродит в окрестностях. Не путай следы с дорогой домой.»</p><h3>${esc(s.region)}</h3><div class="cs-list">${s.mobs.map(m=>`<article><div><h3>${esc(m.name)} · ${esc(m.rank)}</h3><p>${esc(m.role)} · ${esc(m.skills.join(', '))}</p></div></article>`).join('')}</div><h3>Первая волна</h3>${s.wave.length?`<ul>${s.wave.map(f=>`<li>${esc(f.name)}</li>`).join('')}</ul>`:'<p>Набег пока не объявлен.</p>'}`:`<p>Разведчик покажет местных монстров, их навыки и состав первой волны, если городу грозит набег.</p>${btn('scout',`Купить сводку · ${coins(state.scout_price)}`,'cc-gold')}<p><small>Сводка доступна весь день, состояние набега обновляется.</small></p>`;
  }
  function gear(){
   const isForge=mode==='reforge', items=state.items.filter(i=>isForge?i.affixes.length&&!i.rerolled:!i.equipped&&!i.favorite);
   if(!items.length)return `<p>${isForge?'Нет вещей с доступным второстепенным свойством. Перековка доступна один раз на вещь.':'Нет вещей для разбора. Снимай экипировку и убирай её из избранного в инвентаре.'}</p>${btn('equipment','К снаряжению')}`;
   const item=items.find(i=>i.id===itemId)||items[0];itemId=item.id;
   const labels=state.stat_names;
   return `<p class="cs-voice">${isForge?'«Выбирай, что оставить. Одну черту я заменю, остальное не трону.»':'«Не всякое железо стоит продавать. Из плохой стали тоже выходит хорошая заклёпка.»'}</p><label class="cs-field">Предмет <select id="cs-item">${items.map(i=>`<option value="${esc(i.id)}" ${i.id===item.id?'selected':''}>${esc(i.name)} · ${esc(i.rank)} · ${esc(i.rarity_name)}</option>`).join('')}</select></label><p>${Object.entries(item.stats).map(([k,v])=>`${esc(labels[k])} +${v}`).join(' · ')}</p>${item.effect_text?`<p><small>${esc(item.effect_text)}</small></p>`:''}${isForge?`<div class="cs-form"><label class="cs-field">Заменить <select id="cs-from">${item.affixes.map((k,i)=>`<option value="${i}">${esc(labels[k])}</option>`).join('')}</select></label><label class="cs-field">На <select id="cs-to">${item.choices.map(k=>`<option value="${esc(k)}">${esc(labels[k])}</option>`).join('')}</select></label></div><p>Цена: ${coins(item.price)} и 4 материала ${esc(item.rank)}. В наличии: ${state.materials[item.rank]||0}.</p><p><label><input id="cs-temper" type="checkbox" ${state.temper_count?'':'disabled'}> Потратить «${esc(state.temper)}» вместо двух материалов (есть ${state.temper_count}).</label></p>${btn('reforge','Проверить перековку','cc-gold')}`:`<p>Разбор даст <strong>${item.return_material} материала ${esc(item.rank)}</strong>. Предмет исчезнет.</p>${btn('salvage','Подготовить к разбору','cc-gold')}`} ${btn('equipment','К снаряжению')}`;
  }
  function defense(){
   const i=state.invasion,k=state.active_kit;
   return `<p>Один комплект на набег. Срабатывает в первом бою за город.</p>${k?`<p class="cs-notice">${esc(state.kits[k.kind][0])} · ${k.used?'использован':'готов к обороне'}</p>`:i.state!=='warning'||i.battle?'<p>Заказы доступны после предупреждения о набеге и до начала боя.</p>':`<p>Ранг набега: ${esc(i.rank)} · вклад жителей: ${state.donors}/3.</p>${state.resident&&!state.contributed&&state.donors<3?btn('contribute',`Внести 1 материал ${i.rank} · скидка городу 100 ₣`):''}${state.owner?`<div class="cs-list">${cards(state.kits,'kit')}</div>`:'<p><small>Комплект заказывает правитель из городской казны.</small></p>'}`}`;
  }
  const sections={meals,party,scout,reforge:gear,salvage:gear,defense};
  function render(){
   if(!alive())return;
   root.querySelector('.cc-wallet').textContent=state?coins(state.balance):'— ₣';
   root.querySelector('.cc-load').textContent=mode?'':error;
   if(!mode)return;
   const focus=document.activeElement?.dataset?.service;
   pane.innerHTML=`<div class="cc-pane-head"><div><span>${conf.tag}</span><h2>${conf.areas[mode][1]}</h2></div>${btn('close','Закрыть ×','cc-back')}</div>${state?(pending?`<p class="cs-notice">${esc(pending.text)}</p><div class="cc-row">${btn('confirm','Подтвердить','cc-gold')}${btn('cancel','Отмена')}</div>`:sections[mode]()):'<p>Открываем зал…</p>'}<p class="cc-error" role="alert">${esc(error)}</p><p class="cs-result" role="status">${esc(state?.result?.notice)}</p>`;
   if(busy)pane.querySelectorAll('button,select').forEach(el=>el.disabled=true);
   if(focus)[...pane.querySelectorAll('[data-service]')].find(b=>b.dataset.service===focus)?.focus({preventScroll:true});
  }
  function close(){mode='';pending=null;error='';dialog.close();lastSpot?.focus({preventScroll:true});}
  dialog.addEventListener('cancel',e=>{e.preventDefault();if(!busy)close();},{signal:life.signal});
  pane.addEventListener('change',e=>{if(e.target.id==='cs-item'){itemId=e.target.value;render();}},{signal:life.signal});
  async function refresh(){
   const rev=epoch;
   try{const value=await get();if(alive()&&!busy&&epoch===rev){state=value;render();}}
   catch(e){if(alive()&&!state){error=e.message;render();}}
  }
  function route(fn){life.abort();return fn?.();}
  root.addEventListener('click',async e=>{
   const button=e.target.closest('[data-service]');if(!button||busy||!alive())return;
   const [cmd,arg]=button.dataset.service.split(':');
   if(cmd==='exit')return route(onExit);
   if(cmd==='open'){mode=arg;error='';lastSpot=button;itemId='';render();dialog.showModal();if(!state)refresh();return;}
   if(cmd==='close'){close();return;}
   if(!state)return;
   if(cmd==='guild'||cmd==='board')return route(()=>onGuild?.(arg||'',town));
   if(cmd==='equipment')return route(onEquipment);
   if(cmd==='battle')return route(()=>onBattle?.(state.invasion.battle));
   if(cmd==='cancel'){pending=null;render();return;}
   let body={action:cmd,...(arg?{choice:arg}:{})};
   if(['reforge','salvage','kit','contribute'].includes(cmd)){
    let label='';
    const item=state.items.find(i=>i.id===itemId);
    if(cmd==='reforge'){
     const index=Number(pane.querySelector('#cs-from').value),choice=pane.querySelector('#cs-to').value;
     const temper=pane.querySelector('#cs-temper').checked;
     body={...body,item:item.id,revision:state.revision,index,choice,temper};
     label=`${item.name}: ${state.stat_names[item.affixes[index]]} → ${state.stat_names[choice]}. Стоимость: ${coins(item.price)} и ${temper?2:4} материала ${item.rank}${temper?' + «'+state.temper+'»':''}.`;
    }else if(cmd==='salvage'){
     body={...body,item:item.id,revision:state.revision,confirm:true};label=`Разобрать «${item.name}»? Предмет исчезнет; ты получишь ${item.return_material} материала ${item.rank}.`;
    }else if(cmd==='kit')label=`${state.kits[arg][0]}: ${coins(state.kits[arg][2])} из городской казны.`;
    else label=`Передать один материал ${state.invasion.rank} на оборону города?`;
    pending={body,text:label};render();return;
   }
   if(cmd==='confirm'){body=pending.body;pending=null;}
   const signature=JSON.stringify(body),nonce=retry?.signature===signature?retry.nonce:crypto.randomUUID();
   retry={signature,nonce};epoch++;busy=true;error='';state.result={};render();
   try{
    state=await api(path,{...body,nonce,chat});retry=null;
    if(state.result?.battle&&alive())return route(()=>onBattle?.(state.result.battle));
   }catch(e){error=e.message;if(e.status>=400&&e.status<500){retry=null;if(e.message.includes('Инвентарь изменился')){busy=false;await refresh();}}}
   finally{busy=false;render();}
  },{signal:life.signal});
  refresh();poll=setInterval(()=>{if(mode==='party'&&!pending&&!busy&&!document.hidden)refresh();},7000);
 }
 window.CityServices={open};
})();
