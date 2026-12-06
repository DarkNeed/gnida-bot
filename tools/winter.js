(() => {
  'use strict';
  const qs = s => document.querySelector(s);
  const panel=qs('#panel'), message=qs('#message');
  const live=document.body.dataset.liveEvent==='1',params=new URLSearchParams(location.search);
  const chat=params.get('chat'), tg=window.Telegram?.WebApp;
  const launchHash=live&&/^#tgWebApp/.test(location.hash)?location.hash:'';
  const arenaLink=(entry,wardrobe=false)=>live?'/?tgWebAppStartParam='+encodeURIComponent(entry)+(wardrobe?'&arenaTab=wardrobe':'')+launchHash:
    entry.startsWith('r_')?'/winter/arena?tgWebAppStartParam='+entry:'/winter/arena'+(wardrobe?'?view=wardrobe':'');
  let state, tab=(live?params.get('tab'):location.hash.slice(1))||'hunt', busy=false, group='gear';
  if(live){
    tg?.ready?.();tg?.expand?.();
    qs('.event-settings').hidden=true;
    qs('button[data-action="leave"]').hidden=true;
    const links=qs('.event-footer').querySelectorAll('a');
    links[0].href=arenaLink('menu_'+chat);
    links[1].href=arenaLink('menu_'+chat,true);
  }
  const art=(key,alt='')=>'<img src="/static/assets/winter-v2/'+key+'.webp" alt="'+alt+'">';
  const icon={mittens:'mittens',pom:'shop-pom',lights:'lights',olivier:'olivier',herring:'herring',trail:'slice',
    cap:'hat-fit-v2',frame:'frost',crown:'crown',crate:'shop-crate'};
  function note(txt){message.hidden=!txt;message.textContent=txt||'';}
  function setSnow(on){
    document.documentElement.classList.toggle('winter-quiet',!on);
    qs('#fx').setAttribute('aria-pressed',String(on));
    qs('#fx span').textContent=on?'Снег':'Без снега';
  }
  const read=k=>{try{return localStorage.getItem(k);}catch{return null;}};
  const save=(k,v)=>{try{localStorage.setItem(k,v);}catch{}};
  setSnow(read('gnida.winter.motion')!=='off');
  qs('#fx').onclick=()=>{const on=document.documentElement.classList.contains('winter-quiet');setSnow(on);save('gnida.winter.motion',on?'on':'off');};
  for(const id of ['defense','party','fast']){
    const el=qs('#'+id),value=read('gnida.winter.'+id);
    if(value!==null){if(el.type==='checkbox')el.checked=value==='1';else el.value=value;}
    el.addEventListener('change',()=>save('gnida.winter.'+id,el.type==='checkbox'?(el.checked?'1':'0'):el.value));
  }
  const primary=(action,label,extra='')=>'<button class="event-primary" data-action="'+action+'" '+extra+'>'+label+'</button>';
  function render(){
    if(!state)return;
    const w=state.wallet;
    for(const id of ['slices','stones','royal_stones','xp'])qs('#'+id).textContent=w[id];
    qs('#today').textContent=Math.min(w.today,3)+' / 3';
    qs('#resume').hidden=!w.active;
    qs('#resume-link').href=arenaLink('r_'+w.active);
    if(!['hunt','shop','boss'].includes(tab))tab='hunt';
    document.querySelectorAll('[data-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tab===tab)));
    if(tab==='hunt'){
      panel.innerHTML='<div class="event-section-top"><div><small>01 / СБОР УРОЖАЯ</small><h2>Ёлочная площадь</h2><p>Мандарины нападают отрядами по 2–3 и открывают бой совместной атакой. Первые три победы дня: +4 дольки.</p></div>'+primary('hunt','На охоту →')+'</div>'+
        '<div class="event-roster">'+[['dash','Шальной','Укатывается и мешает уйти от залпа.'],['seeds','С косточками','Долго целится, бьёт широким веером.'],['rot','Подгнивший','После гибели оставляет лужу на следующую атаку.']].map(([k,n,d])=>'<article>'+art(k)+'<b>'+n+'</b><p>'+d+'</p></article>').join('')+'</div>'+
        '<div class="event-side"><div><b>Заснеженная пустошь</b><p>Мандариновые следы встречаются не на каждой вылазке.</p></div><button class="event-quiet" data-action="wasteland">Искать следы →</button></div>'+
        (w.crate?'<div class="event-side event-crate">'+art('crate')+'<div><b>Ящик контрабанды</b><p>Шевелится. Накладная выписана на тебя.</p></div>'+primary('open','Открыть')+'</div>':'');
    } else if(tab==='boss'){
      panel.innerHTML='<div class="event-boss-layout"><div><small>03 / БОСС СОБЫТИЯ</small><h2>Ублюдок ебаный</h2><p>Три фазы. Чистая защита открывает окно первой фазы. В отряде опасности от помощников могут накладываться на атаки босса.</p>'+
        '<div class="event-phase-list"><span>01 / Злая цедра</span><span>02 / Голая мякоть</span><span>03 / Последняя долька</span></div>'+
        '<p class="event-prize">Победа: 32 дольки и особо крупная косточка. '+(w.boss_wins?'Титул получен: «Почистил ублюдка».':'Первая победа: титул «Почистил ублюдка».')+'</p>'+primary('boss',live?'Вызвать соло →':'Вызвать босса →')+
        (live?primary('boss','Собрать отряд','data-party="1"'):'')+
        '</div>'+art('boss','Мандариновый босс в шапке')+'</div>'+
        '<section class="event-side event-hard-boss"><div><small>СЛОЖНЫЙ РЕЖИМ · LV.25</small><h3>Усиленный вызов</h3><p>Босс призывает по двое приспешников, и они прикрывают его. '+(live?'Можно начать соло или собрать отряд до трёх игроков. Допуск — после победы над обычным боссом, без ограничения по уровню.':'В демо второй боец действует автоматически.')+'</p>'+
        (w.boss_wins?'<p class="event-prize">Победа: 64 дольки и 1 королевская косточка. Это единственная валюта для покупки короны.</p>':'<p>Откроется после победы над обычным боссом.</p>')+
        '</div>'+primary('hard_boss','Вызвать усиленного →',w.boss_wins?'':'disabled')+'</section>'+
        (live?'':'<div class="event-side"><div><b>Тренировка без наград</b><p>Можно проверить механику конкретной фазы.</p></div><div class="event-phase-buttons">'+[1,2,3].map(n=>'<button class="event-quiet" data-action="boss" data-phase="'+n+'">Фаза '+n+'</button>').join('')+'</div></div>');
    } else {
      panel.innerHTML='<div class="event-section-top"><div><small>02 / ОБМЕН ДОЛЕК</small><h2>Праздничная лавка</h2><p>Салаты можно съесть после покупки. Снаряжение и облик нужно надеть.</p></div></div>'+
        '<div class="event-filters">'+[['gear','Снаряжение'],['salads','Салаты'],['cosmetics','Косметика и трофеи']].map(([k,n])=>'<button class="event-quiet" data-group="'+k+'" aria-pressed="'+(group===k)+'">'+n+'</button>').join('')+'</div>'+
        '<div class="event-items">'+Object.entries(state[group]).map(([key,v])=>{
          const gear=group==='gear', salad=group==='salads',owned=w.pack[key]||0;
          const cost=gear?v[2]:v[1], limited=salad&&v[3]&&w.bought[key]>=v[3];
          const cosmeticId={frame:'winter_frost',cap:'winter_cap',crown:'winter_crown',crate:'winter_crate'}[key];
          const worn=gear?Object.values(w.equipped).includes(key):cosmeticId?
            state.wardrobe?.some(x=>x.id===cosmeticId&&x.equipped):w.cosmetic===key;
          const trophy=state.trophy_prices[key],royal=trophy==='royal_stones';
          const price=trophy?(royal?'1 королевская косточка':'1 косточка'):cost+' дол.';
          const desc=gear?v[3]:salad?'+'+v[2]+' боевого опыта.'+(v[3]?' До '+v[3]+' порций за сезон.':''):
            royal?'Только за королевскую косточку с усиленного босса.':trophy?'Трофей за косточку обычного босса.':'Облик для праздничного боя.';
          const attr='data-key="'+key+'" '+(w[trophy||'slices']<(trophy?1:cost)||limited?'disabled':'');
          return '<article class="event-item"><div class="event-icon" aria-hidden="true">'+art(icon[key])+'</div><div class="event-item-body"><small>'+(gear?v[1]:salad?'В СУМКЕ: '+owned:cost?'ОБЛИК':'БОССОВЫЙ ТРОФЕЙ')+'</small><b>'+v[0]+'</b><p>'+desc+'</p><div class="event-item-actions">'+
            ((!owned||salad)?primary('buy',limited?'Лимит исчерпан':price,attr):'')+
            (owned?'<button class="event-quiet" data-action="'+(salad?'eat':'equip')+'" data-key="'+key+'">'+(salad?'Съесть':worn?'Снять':'Надеть')+'</button>':'')+'</div></div></article>';
        }).join('')+'</div>';
    }
  }
  async function request(url, body){
    if(live){
      if(!/^-?\d{1,16}$/.test(chat||'')||!tg?.initData)throw new Error('Открой Ёлочную площадь из меню арены в Telegram.');
      const headers={'X-Telegram-Init-Data':tg.initData};
      if(body)headers['Content-Type']='application/json';
      const r=await fetch('/api/winter/'+encodeURIComponent(chat),{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined});
      const result=await r.json();if(!r.ok)throw new Error(result.error||'Не удалось открыть ивент.');
      return result;
    }
    const r=await fetch(url,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:undefined);
    const result=await r.json();if(!r.ok)throw new Error(result.error||'Действие не выполнено.');return result;
  }
  async function load(showResult=false){
    state=await request('/winter/api/state');render();
    const result=state.wallet.last;
    if(showResult&&result.won!==undefined)note(result.won?(result.practice?'Тренировочная фаза пройдена.':'+ '+result.slices+' долек'+(result.royal_stones?' и королевская косточка.':result.stones?' и косточка.':'.')):'Бой окончен. Покупки и дольки сохранены.');
  }
  document.addEventListener('click',async e=>{
    const btn=e.target.closest('button');
    if(!btn)return;
    if(btn.dataset.tab){
      tab=btn.dataset.tab;
      if(live){params.set('tab',tab);history.replaceState(null,'','?'+params+launchHash);}
      else history.replaceState(null,'','#'+tab);
      render();return;
    }
    if(btn.dataset.group){group=btn.dataset.group;render();return;}
    const op=btn.dataset.action;
    if(!op||busy)return;
    busy=true;btn.disabled=true;
    try{
      const out=await request('/winter/api/action',{op,key:btn.dataset.key||'',phase:Number(btn.dataset.phase||0),
        defense:qs('#defense').value,party:live?btn.dataset.party==='1':qs('#party').checked,fast:!live&&qs('#fast').checked});
      if(out.token){location.assign(arenaLink('r_'+out.token));return;}
      if(out.url){location.assign(out.url);return;}
      await load();note(out.notice);
    }catch(err){note(err.message);}
    finally{busy=false;btn.disabled=false;}
  });
  load(true).catch(e=>note(e.message));
})();
