(() => {
  'use strict';
  const tg = window.Telegram?.WebApp, query = new URLSearchParams(location.search);
  const entry = (query.get('entry') || query.get('tgWebAppStartParam') || tg?.initDataUnsafe?.start_param || '').match(/^pharm_(-[1-9]\d{0,15})$/);
  const panel = document.querySelector('#pharm-screen'), notice = document.querySelector('#pharm-notice');
  if (!entry || !tg?.initData) { panel.textContent = 'Открой /аптека внутри группы в Telegram.'; return; }
  tg.ready?.(); tg.expand?.();
  const base = '/api/pharmacy/' + entry[1], headers = {'X-Telegram-Init-Data': tg.initData};
  const esc = v => String(v??'').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const franc = n => Number(n).toLocaleString('ru-RU') + ' ₣';
  const img = (id, cls='') => /^[a-z]+$/.test(id) ? `<img class="sprite ${cls}" src="/static/assets/pharmacy/${id}-v2.webp" alt="" draggable="false">` : '';
  const button = (text, op, key='', cls='', disabled=false, attrs='') => `<button type="button" data-op="${op}" data-key="${esc(key)}" class="${cls}" ${disabled?'disabled':''} ${attrs}>${esc(text)}</button>`;
  const spriteProducts = new Set(['melatrakhin','necroglycine','depressants','zigacin','mephedrone','heroin','cocaine','amphetamine']);
  const productImg = id => spriteProducts.has(id) ? `<img class="sprite product-sprite" src="/static/assets/pharmacy/products/${id}-${['cocaine','amphetamine'].includes(id)?'v1':'v2'}.webp" alt="" draggable="false">` : '<span class="product-placeholder" aria-hidden="true">✚</span>';
  const newNonce = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
  let data, tab = location.pathname==='/pharmacy-preview' && query.get('tab')==='stock' ? 'stock' : 'table', machine, parts = [], picked, busy = false, lastReceipt, sim, raf, offset = 0, purchase, holder;
  let selectedProduct = null, revealFresh = false, repeatProduct = null;

  function tell(text='', error=false) {
    notice.textContent = text; notice.hidden = !text; notice.classList.toggle('error', error);
  }
  async function api(payload) {
    const reply = await fetch(base, {headers:payload?{...headers,'Content-Type':'application/json'}:headers,
      method:payload?'POST':'GET', body:payload?JSON.stringify(payload):undefined});
    const json = await reply.json();
    if (!reply.ok) { const error = new Error(json.error || 'Аптека не отвечает.'); error.rejected = true; throw error; }
    return json;
  }
  function memo(id, input) {
    try {
      const key = 'pharmacy-stage:' + id;
      if (input === null) sessionStorage.removeItem(key);
      else if (input) sessionStorage.setItem(key, JSON.stringify(input));
      else return JSON.parse(sessionStorage.getItem(key) || '[]');
    } catch {}
    return [];
  }
  function loadSim(stage) {
    const model = PharmacyLab.initial(stage), input = memo(stage.id);
    const past = Math.min(stage.limit, Math.max(0, Math.floor((performance.now()+offset-stage.started*1000)/stage.tick_ms)));
    const seen = new Map(Array.isArray(input) ? input.filter(x => Array.isArray(x) && x.length===2 && x[0]<=past) : []);
    let held = false;
    const restored = [];
    for (let tick=1; tick<=past && !model.done; tick++) {
      if (seen.has(tick)) { held=!!seen.get(tick); restored.push([tick,held]); }
      PharmacyLab.step(stage,model,held);
    }
    return {id:stage.id,model,input:restored,held:false,last:held,sent:false};
  }
  function receive(next) {
    offset = next.server_now*1000 - performance.now();
    const previous = data?.stage;
    data = next;
    if (data.stage) {
      tab = 'table'; machine = data.stage.mode;
      if (sim?.id !== data.stage.id) { sim = loadSim(data.stage); lastReceipt=null; }
    } else {
      if (previous) memo(previous.id,null);
      sim = null; holder = null;
      if (!data.machines[machine]?.owned) machine = Object.keys(data.machines).find(k=>data.machines[k].owned);
    }
    const r = data.result;
    if (r) {
      if (r.bought) tell(`${data.components[r.bought]?.name || data.machines[r.bought]?.name} · −${franc(r.cost)}`);
      else if (r.sold) tell(`${r.quantity>1?'Продано аптеке: '+r.quantity+' шт.':'Доза продана аптеке'} · +${franc(r.cost)}`);
      else if (r.cancelled) { parts=[]; repeatProduct=null; tell('Партия отправилась в мусор.'); }
      else { parts=[]; repeatProduct=null; lastReceipt=r; revealFresh=true; }
    }
    const showBatch = revealFresh;
    render();
    if(showBatch)panel.querySelector('.batch-reveal')?.scrollIntoView({block:'nearest'});
  }
  async function action(payload) {
    if (busy) return;
    busy=true; tell(); panel.setAttribute('aria-busy','true');
    try { receive(await api(payload)); if (payload?.nonce) purchase=null; }
    catch (e) { if (payload?.nonce && e.rejected) purchase=null; tell(e.message,true); }
    finally { busy=false; panel.removeAttribute('aria-busy'); }
  }
  const name = id => data.components[id]?.name || id;
  const available = id => data.stock[id] - parts.filter(p=>p===id).length;
  function sequence(list) { return list.map(id=>`<span>${img(id)}${esc(name(id))}</span>`).join('<i aria-hidden="true">→</i>'); }
  const productLots = id => data.lots.filter(l=>l.product===id);
  function weakestLot(lots) {
    return lots.reduce((worst,l)=>l.available>0 && (!worst || l.quality<worst.quality || l.quality===worst.quality&&l.id<worst.id) ? l : worst,null);
  }
  function duration(seconds) {
    const hours=Math.floor(seconds/3600), minutes=Math.floor(seconds/60)%60, rest=seconds%60;
    return [hours&&hours+' ч', minutes&&minutes+' мин', rest&&rest+' с'].filter(Boolean).join(' ');
  }
  function bonusRange(lots) {
    const bonuses=lots.map(l=>l.bonus).filter(Boolean);
    if(!bonuses.length)return '';
    const values=bonuses.map(b=>b.percent), min=Math.min(...values), max=Math.max(...values);
    return bonuses[0].label+' +'+(min===max?min:min+'–'+max)+'%';
  }
  function productDetails(id) {
    const p=data.products[id], lots=productLots(id), bonus=bonusRange(lots);
    const doses=lots.map(l=>`<div class="dose-lot"><div><strong>${l.quality}%</strong> <small>· ${l.count} шт. · #${l.id}${l.available<l.count?' · '+(l.count-l.available)+' в сделке':''}</small>
      ${l.bonus?`<small class="dose-bonus">${esc(l.bonus.label)} +${l.bonus.percent}% · ${duration(l.bonus.duration_seconds)}</small>`:''}</div><div class="row dose-actions">
      ${button('Команда /принять','copy',l.id,'compact',!l.available)}
      ${button('Продать 1 шт. · '+franc(l.buyback),'sell',l.id,'compact',!l.available)}
      ${l.available>1?button((l.available===l.count?'Продать всю партию':'Продать свободные')+' · '+franc(l.buyback*l.available),'sell-batch',l.id,'compact'):''}</div></div>`).join('');
    return `<div class="row product-breadcrumb">${button('← К препаратам','stockback','','compact')}<span class="count wallet">${franc(data.francs)}</span></div>
      <article class="card product-detail"><div class="product-info">${productImg(id)}<div><h2 id="product-heading" tabindex="-1">${esc(p.name)}</h2><p class="muted">${esc(p.note)}</p>${bonus?`<span class="product-bonus">${esc(bonus)}</span>`:''}</div></div>
      <h3>Все партии</h3>${doses||'<p class="muted">Препарат закончился.</p>'}
      ${doses?'<small>Для продажи игроку ответь ему: <code>/продать #номер цена</code></small>':''}</article>`;
  }
  function storage() {
    if(selectedProduct && data.products[selectedProduct])return productDetails(selectedProduct);
    const entries = Object.entries(data.products).filter(([id])=>data.lots.some(l=>l.product===id));
    const goods = entries.map(([id,p])=>{
      const lots=productLots(id), qty=lots.reduce((sum,l)=>sum+l.count,0), weakest=weakestLot(lots), bonus=bonusRange(lots);
      return `<article class="card product-card"><button type="button" data-op="product" data-key="${esc(id)}" class="product-open product-info" aria-label="${esc('Открыть '+p.name)}">${productImg(id)}
        <span class="product-text"><strong>${esc(p.name)}</strong>${bonus?`<small class="product-bonus">${esc(bonus)}</small>`:''}</span><span class="product-count"><span class="count">${qty} шт.</span><span aria-hidden="true">›</span></span></button>
        <div class="product-actions">${button(weakest?'Продать худший · '+franc(weakest.buyback)+'/шт.':'Нет свободных доз','sell-low',id,'compact',!weakest)}</div></article>`;
    }).join('');
    const journal = data.discoveries.map((d,i)=>`<article class="discovery"><b>${esc(data.products[d.product].name)}</b><small>${esc(data.machines[d.machine].name)} · ${d.quality}%</small><div class="sequence">${sequence(d.parts)}</div>${button('Повторить на столе','repeat',i,'compact',!data.machines[d.machine].owned)}</article>`).join('');
    return `<div class="split"><h2>Готовые препараты</h2><span class="count wallet">${franc(data.francs)}</span></div>${goods?`<div class="product-grid">${goods}</div>`:'<p class="muted">Пока пусто. Собери первую партию за столом.</p>'}<section class="card"><h2>Журнал</h2>${journal||'<p class="muted">Здесь появятся сочетания, которые ты уже проверил.</p>'}</section><section class="card"><h2>Сырьё на руках</h2><div class="sequence">${Object.keys(data.stock).filter(id=>data.stock[id]>0).map(id=>`<span>${img(id)}${esc(name(id))} · ${data.components[id].quality}% ×${data.stock[id]}</span>`).join('')||'<small>Нет сырья.</small>'}</div></section>`;
  }
  function market() {
    const equipment = Object.entries(data.machines).map(([id,m])=>`<article class="component-card"><div class="component-info">${img(id)}<div><h3>${esc(m.name)}</h3><small>${esc(m.desc)}</small></div></div>${button(m.owned?'Уже на столе':'Купить · '+franc(m.price),'buy',id,'',m.owned||data.francs<m.price)}</article>`).join('');
    const items = Object.entries(data.components).map(([id,c])=>{
      const count=data.stock[id], max=Math.max(0,Math.min(data.stock_limit-count,Math.floor(data.francs/c.price)));
      return `<article class="component-card" data-component="${id}"><div class="component-info">${img(id)}<div><h3>${esc(c.name)}</h3><small>${esc(c.desc)}</small></div></div><small>Качество: <b>${c.quality}%</b> · В запасе: <b>${count}</b></small><div class="purchase"><select aria-label="Количество: ${esc(c.name)}" data-quantity ${max?'':'disabled'}>${Array.from({length:Math.max(1,max)},(_,i)=>`<option value="${i+1}">${i+1} шт.</option>`).join('')}</select>${button(max?'Купить · '+franc(c.price):count>=data.stock_limit?'Склад полон':'Не хватает франков','buy',id,'',!max)}</div></article>`;
    }).join('');
    return `<div class="split"><h2>Магазин</h2><span class="count wallet">${franc(data.francs)}</span></div><h3>Машинки</h3><div class="shelf">${equipment}</div><h3>Компоненты</h3><div class="shelf">${items}</div>`;
  }
  function difficultyLabel(level) {
    return level>=1?'максимальная':level>=.6?'высокая':level>0?'повышенная':'обычная';
  }
  function draftSummary() {
    const config=data.workshop;
    if(parts.length<2 || !config)return '';
    const cost=parts.reduce((sum,id)=>sum+data.components[id].price,0);
    const best=Math.floor(parts.reduce((sum,id)=>sum+data.components[id].quality,0)/parts.length);
    const difficulty=Math.max(0,(cost-config.difficulty_start)/(config.difficulty_full-config.difficulty_start));
    return `<div class="workshop-quote"><span><b>${franc(cost)}</b> сырьё · до <b>${best}%</b> качества</span><small class="${difficulty>0?'workshop-risk':''}">Сложность ${difficultyLabel(difficulty)}. Выкуп отбивает сырьё при ${config.break_even}% точности.</small></div>`;
  }
  function board() {
    const owned=Object.entries(data.machines).filter(([,m])=>m.owned);
    const chooser=owned.map(([id,m])=>button(m.name,'machine',id,'',false,`aria-pressed="${machine===id}"`)).join('');
    const spriteList=Object.keys(data.components).filter(id=>available(id)>0);
    const loose=spriteList.map(id=>`<button class="loose" type="button" draggable="true" data-op="pick" data-key="${id}" aria-pressed="${picked===id}">${img(id)}<small>${esc(name(id))} <b>×${available(id)}</b></small></button>`).join('');
    const empty = owned.length?'Докупить оборудование':'Купить машинку';
    const estimate=draftSummary();
    const net=lastReceipt?.buyback-lastReceipt?.material_cost;
    const economics=Number.isFinite(net)?`<div class="batch-economics">Точность ${lastReceipt.precision.toLocaleString('ru-RU')}% · выкуп за ${lastReceipt.count} шт.: ${franc(lastReceipt.buyback)}
      <b class="${net>0?'positive':net<0?'negative':''}">${net>0?'+':net<0?'−':''}${franc(Math.abs(net))} к себестоимости</b></div>`:'';
    const sample = lastReceipt ? `<div class="batch-reveal${revealFresh?' batch-reveal--new':''}" role="status"><div class="batch-stamp">
      <span class="batch-caption">ПАРТИЯ ГОТОВА</span>${productImg(lastReceipt.product)}
      <strong>${esc(data.products[lastReceipt.product].name)}</strong><small>${lastReceipt.quality}% · +${lastReceipt.count} шт. в запасы</small>
      </div>${economics}</div>` : '';
    if (!machine) return `<section class="workbench bench-empty"><h2>Пустой стол</h2><p>Поставь первую машинку. Выбрать можно в магазине.</p>${button(empty,'tab','shop','primary')}</section>`;
    return `<div class="row" aria-label="Машинки на столе">${chooser}${owned.length<2?button(empty,'tab','shop','compact'):''}</div><section class="workbench free-table" aria-label="Рабочий стол">${sample}<div class="intake-area">${img(machine,'machine-sprite')}<button class="intake" type="button" data-op="feed" aria-label="Приёмник машинки" ${parts.length>=3?'disabled':''}>${parts.length}/3 · приёмник</button></div><div class="bench-feed"><div class="sequence">${parts.length?sequence(parts):'<small>Приёмник пуст</small>'}</div>${parts.length?button('Достать последний','undo','','compact'):''}</div><div class="bench-shelf">${loose||'<p class="muted">На столе не осталось сырья.</p>'}</div></section><div class="row bench-controls">${button(machine==='heat'?'Запустить варку':'Запустить пресс','start','','primary',parts.length<2)}${button('Журнал','tab','stock','compact')}</div>${estimate}<small>Перетащи 2–3 компонента прямо в приёмник. На телефоне — тап по предмету и по приёмнику. Порядок влияет на результат.</small>`;
  }
  function live() {
    const s=data.stage, heat=s.mode==='heat';
    return `<section class="workbench machine-game"><div class="split"><h2>${esc(data.machines[s.mode].name)}</h2><span class="stamp" id="machine-time"></span></div>${s.difficulty?`<small class="workshop-risk">Сложность ${difficultyLabel(s.difficulty)} · дорогая партия</small>`:''}<div class="game-prop">${img(s.mode,'machine-sprite')}<div class="sequence">${sequence(s.parts)}</div></div><div class="meter" aria-hidden="true"><span class="target"></span><span class="needle"></span></div>${heat?'<div class="progress-track" role="progressbar" aria-label="Готовность" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><span></span></div>':'<div class="cycles">'+[1,2,3].map(n=>`<span data-stroke="${n-1}">${n} · —</span>`).join('')+'</div>'}<p id="machine-hint" class="muted"></p><button type="button" data-hold class="primary hold-control">${heat?'Удерживать нагрев':'Зажать рычаг'}</button><small>${heat?'Зажал — греется, отпустил — остывает. Заполнение идёт только в рабочей зоне.':'Зажми и отпусти в зелёной зоне. Один дожим на каждую из трёх попыток.'} На клавиатуре — пробел.</small><div class="row">${button('Выбросить партию','cancel','','compact')}${button('Повторить отправку','retry','','compact',false,'hidden')}</div></section>`;
  }
  function render() {
    cancelAnimationFrame(raf);
    const labels = {stock:'Запасы', table:'Стол', shop:'Магазин'};
    panel.innerHTML=`<div class="stack"><nav class="tabs" aria-label="Аптека">${Object.keys(labels).map(id=>button(labels[id],'tab',id,'',!!data.stage&&id!=='table',`aria-pressed="${tab===id}"`)).join('')}</nav>${data.stage?live():tab==='stock'?storage():tab==='shop'?market():board()}</div>`;
    revealFresh=false;
    if (data.stage) raf=requestAnimationFrame(tick);
  }
  function submit() {
    if (!sim?.model.done || busy) return;
    sim.sent=true; void action({op:'finish',id:data.stage.id,proof:{ticks:sim.model.tick,input:sim.input}});
  }
  function tick() {
    if (!data.stage || !sim) return;
    const c=data.stage, model=sim.model;
    const end=Math.min(c.limit, Math.floor((performance.now()+offset-c.started*1000)/c.tick_ms));
    let changed=false;
    while (!model.done && model.tick<end) {
      if (model.tick+1>=c.prep && sim.held!==sim.last) {
        sim.last=sim.held;sim.input.push([model.tick+1,sim.held]);changed=true;
      }
      PharmacyLab.step(c,model,sim.held);
    }
    if(changed) memo(c.id,sim.input);
    const heat=c.mode==='heat', target=panel.querySelector('.target'), needle=panel.querySelector('.needle'), button=panel.querySelector('[data-hold]');
    const prep=model.tick<c.prep;
    target.hidden=prep; target.style.left=model.low/10+'%'; target.style.width=(model.high-model.low)/10+'%'; needle.style.left=model.value/10+'%';
    panel.querySelector('#machine-time').textContent=prep?'Готовься':`${Math.max(0,(c.limit-model.tick)*c.tick_ms/1000).toFixed(1)} с`;
    panel.querySelector('#machine-hint').textContent=model.done?'Цикл завершён.':prep?'Машинка дрожит перед стартом…':heat?
      (model.warning?'Перегрев. Отпусти!':model.value>=model.low&&model.value<=model.high?'Рабочая зона · шкала заполняется.':'Держи стрелку в зелёной зоне.'):
      (model.closed?'Следующий дожим — после смены цикла.':`Дожим ${model.cycle+1}/3 · отпусти рычаг внутри зоны.`);
    if (heat) {
      const p=panel.querySelector('.progress-track'), value=Math.min(100,Math.floor(model.progress*100/c.goal));
      p.setAttribute('aria-valuenow',String(value)); p.firstElementChild.style.width=value+'%';
    } else for(const [i,hit] of model.strokes.entries()) {
      const e=panel.querySelector(`[data-stroke="${i}"]`);e.className=hit?'ok':'miss';e.textContent=`${i+1} · ${hit?'✓':'×'}`;
    }
    button.disabled=model.done; button.classList.toggle('held',sim.held&&!model.done);
    panel.querySelector('[data-op=retry]').hidden=!model.done||!sim.sent||busy;
    if(model.done&&!sim.sent) submit();
    if(data.stage) raf=requestAnimationFrame(tick);
  }
  function add(id) {
    if(!data.machines[machine]?.owned||parts.length>=3||!(available(id)>0))return;
    parts.push(id);repeatProduct=null;picked=null;tell(data.components[id].reaction);render();panel.querySelector('[data-op=feed]')?.focus({preventScroll:true});
  }
  function release(from) { if(!from||holder===from){holder=null;if(sim)sim.held=false;} }
  function hold(from) { if(!busy&&sim&&!sim.model.done&&!holder){holder=from;sim.held=true;} }
  function sellLot(lot, quantity=1) {
    if(!lot?.available || quantity<1 || quantity>lot.available)return;
    const amount=franc(lot.buyback*quantity);
    if(!confirm(`Продать аптеке «${data.products[lot.product].name}» (${lot.quality}%) · ${quantity} шт. за ${amount}?`))return;
    const fingerprint='sell:'+lot.id+':'+quantity;
    if(purchase?.fingerprint!==fingerprint)purchase={fingerprint,nonce:newNonce()};
    void action({op:'sell',id:lot.id,quantity,nonce:purchase.nonce});
  }

  document.addEventListener('click', ()=>{
    if(!lastReceipt)return;
    lastReceipt=null;
    panel.querySelector('.batch-reveal')?.remove();
  }, {capture:true});

  panel.addEventListener('click', e=>{
    const el=e.target.closest('button[data-op]');if(!el||busy)return;
    const {op,key}=el.dataset;
    if(op==='tab'){tab=key;selectedProduct=null;render();panel.querySelector(`[data-op=tab][data-key="${key}"]`)?.focus();return;}
    if(op==='product'){selectedProduct=key;render();panel.querySelector('#product-heading')?.focus();return;}
    if(op==='stockback'){
      const id=selectedProduct;selectedProduct=null;render();
      (panel.querySelector(`[data-op=product][data-key="${id}"]`)||panel.querySelector('[data-op=tab][data-key=stock]'))?.focus();return;
    }
    if(op==='machine'){if(machine!==key){machine=key;parts=[];repeatProduct=null;picked=null;tell();render();}return;}
    if(op==='pick'){picked=picked===key?null:key;render();panel.querySelector(`[data-op=pick][data-key="${key}"]`)?.focus();return;}
    if(op==='feed'){if(picked)add(picked);else tell('Сначала выбери компонент на столе.');return;}
    if(op==='undo'){parts.pop();repeatProduct=null;picked=null;render();return;}
    if(op==='start')void action({op,machine,parts,repeat_product:repeatProduct});
    if(op==='cancel'&&confirm('Выбросить партию без возврата сырья?'))void action({op,id:data.stage.id});
    if(op==='retry')submit();
    if(op==='repeat'){
      const d=data.discoveries[Number(key)];if(!d)return;
      const counts={};if(d.parts.some(id=>(counts[id]=(counts[id]||0)+1)>data.stock[id])){tell('Не хватает сырья для этого сочетания.',true);return;}
      machine=d.machine;parts=d.parts.slice();repeatProduct=d.product;picked=null;tab='table';
      tell('Повтор из журнала: '+data.products[d.product].name);render();
    }
    if(op==='copy'){
      const command='/принять #'+key;
      if(navigator.clipboard)navigator.clipboard.writeText(command).then(()=>tell('Команда скопирована.')).catch(()=>tell(command));else tell(command);
    }
    if(op==='sell')sellLot(data.lots.find(x=>x.id===Number(key)));
    if(op==='sell-batch'){
      const lot=data.lots.find(x=>x.id===Number(key));
      if(lot)sellLot(lot,lot.available);
    }
    if(op==='sell-low')sellLot(weakestLot(productLots(key)));
    if(op==='buy'){
      const material=data.components[key], q=material?Number(el.closest('[data-component]').querySelector('select').value):1;
      const item=material||data.machines[key], cost=item.price*q;
      if((cost>=5000||!material)&&!confirm(`Купить «${item.name}» за ${franc(cost)}?`))return;
      const fingerprint=key+':'+q;
      if(purchase?.fingerprint!==fingerprint)purchase={fingerprint,nonce:newNonce()};
      void action({op,item:key,quantity:q,nonce:purchase.nonce});
    }
  });
  panel.addEventListener('change',e=>{if(!e.target.matches('[data-quantity]'))return;const card=e.target.closest('[data-component]');card.querySelector('[data-op=buy]').textContent='Купить · '+franc(data.components[card.dataset.component].price*Number(e.target.value));});
  panel.addEventListener('dragstart',e=>{const part=e.target.closest('[data-op=pick]');if(part)e.dataTransfer.setData('text/plain',part.dataset.key);});
  panel.addEventListener('dragover',e=>{if(e.target.closest('[data-op=feed]'))e.preventDefault();});
  panel.addEventListener('drop',e=>{if(e.target.closest('[data-op=feed]')&&!busy){e.preventDefault();add(e.dataTransfer.getData('text/plain'));}});
  panel.addEventListener('pointerdown',e=>{const el=e.target.closest('[data-hold]');if(el&&e.button===0){e.preventDefault();try{el.setPointerCapture(e.pointerId);}catch{}hold('pointer:'+e.pointerId);}});
  for (const type of ['pointerup','pointercancel','lostpointercapture'])panel.addEventListener(type,e=>release('pointer:'+e.pointerId));
  window.addEventListener('keydown',e=>{if(e.code==='Space'&&sim&&!sim.model.done){e.preventDefault();if(!e.repeat)hold('space');}});
  window.addEventListener('keyup',e=>{if(e.code==='Space')release('space');});
  window.addEventListener('blur',()=>release());document.addEventListener('visibilitychange',()=>{if(document.hidden)release();});
  if(location.pathname==='/pharmacy-preview')window.addEventListener('message',e=>{
    if(e.source===parent&&e.origin===location.origin&&e.data==='pharmacy-demo-stock-updated'&&!data?.stage)void action();
  });
  api().then(receive).catch(e=>{panel.textContent=e.message;});
})();
