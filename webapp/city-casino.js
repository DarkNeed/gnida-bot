(() => {
 'use strict';
 const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fmt = value => new Intl.NumberFormat('ru-RU').format(value ?? 0);
 const wheel = [0,32,15,19,4,21,2,25,17,34,6,27,13,36,11,30,8,23,10,5,24,16,33,1,20,14,31,9,22,18,29,7,28,12,35,3,26];
 const red = new Set([1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36]);
 const step = 360/wheel.length;
 const mods = {roulette:['◉','Рулетка'],dice:['⚄','Кости'],blackjack:['♠','Блэкджек'],fight:['⚔','Экран арены']};
 const colorName = {red:'красное',black:'чёрное',green:'зеро'};
 const timerText = sec => {sec=Math.max(0,sec);return [Math.floor(sec/3600),Math.floor(sec/60)%60,sec%60].map(n=>String(n).padStart(2,'0')).join(':');};
 const wheelMarkup = `<div class="cc-wheel" aria-hidden="true"><div class="cc-rotor" style="--sectors:conic-gradient(from ${-step/2}deg,${wheel.map((n,i)=>`${n===0?'#277f5a':red.has(n)?'#b02f42':'#1c2028'} ${i*step}deg ${(i+1)*step}deg`).join(',')})">${wheel.map((n,i)=>`<b data-pocket="${n}" style="--a:${i*step}deg"><span>${n}</span></b>`).join('')}<span class="cc-wheel-hub"><i>✦</i></span></div><div class="cc-ball-orbit"><i></i></div></div>`;
 const pipFaces = [[],[5],[1,9],[1,5,9],[1,3,7,9],[1,3,5,7,9],[1,3,4,6,7,9]];
 const die = n => `<i class="cc-die" role="img" aria-label="${n}">${pipFaces[n].map(p=>`<b style="grid-area:${Math.ceil(p/3)}/${(p-1)%3+1}"></b>`).join('')}</i>`;
 const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
 const btn = (key,label,cls='') => `<button type="button" data-casino="${key}" class="${cls}">${label}</button>`;
 const card = c => c===null?'<i class="cc-card back">◆</i>':`<i class="cc-card ${c%4===1||c%4===2?'red':''}">${['A','2','3','4','5','6','7','8','9','10','J','Q','K'][Math.floor(c/4)]}${['♠','♥','♦','♣'][c%4]}</i>`;
 const resultText = r => r.paid===0?'Ставка проиграла':r.paid===r.stake?`Возврат ${fmt(r.paid)} ₣`:`Выплата ${fmt(r.paid)} ₣`;

 function open({app,chat,town,name,api,onExit,signal,demoAdvance}) {
  const life = new AbortController(), endpoint = '/api/kingdom/casino/'+encodeURIComponent(town);
  let data, mode='', error='', busy=false, stake=100, personal={}, skew=0, retry=null, polling=false;
  let replay=null, replayIndex=0, replayRate=1, replayTimer, poll, ticks, roundSeen, lastSpot, epoch=0, screenRound;
  let rotor=0, orbit=0, animating=false;
  const active = () => !life.signal.aborted;
  const now = () => Math.floor(Date.now()/1000+skew);
  const remain = () => timerText(data?.round.closes-now() || 0);
  const clock = () => `<time class="cc-time">${remain()}</time>`;
  const read = () => api(endpoint+'?chat='+encodeURIComponent(chat));
  const apply = value => {data=value;skew=value.now-Date.now()/1000;};
  const shell = document.createElement('section');shell.className='city-casino';
  app.replaceChildren(shell);
  shell.innerHTML=`<header class="cc-head">${btn('exit','← В поселение','cc-back')}<div><span>ИГОРНЫЙ ДОМ</span><h1>${esc(name||'Игорный дом')}</h1></div><strong class="cc-wallet">— ₣</strong></header><div class="cc-room" aria-label="Зал игорного дома">${Object.entries(mods).map(([id,[glyph,label]])=>btn(id,`<span class="cc-glyph" aria-hidden="true">${glyph}</span><span class="cc-pin-label">${label}</span>${id==='fight'?'<span class="cc-marquee"></span>':''}`,`cc-spot cc-spot-${id}`)).join('')}</div><p class="cc-caption">Выбери стол или экран. Ставки только игровыми франками.</p><p class="cc-load" role="status"></p><dialog class="cc-dialog"><div class="cc-pane"></div></dialog>`;
  const dialog = shell.querySelector('dialog'), pane = shell.querySelector('.cc-pane');
  signal?.addEventListener('abort',()=>life.abort(),{once:true});
  life.signal.addEventListener('abort',()=>{clearInterval(poll);clearInterval(ticks);clearTimeout(replayTimer);},{once:true});
  function status() {
   shell.querySelector('.cc-wallet').textContent=data?`${fmt(data.balance)} ₣`:'— ₣';
   if(screenRound!==data?.round.id||!data){
    screenRound=data?.round.id;
    const screen=shell.querySelector('.cc-marquee');
    screen.innerHTML=data?`<span class="cc-marquee-art" aria-hidden="true">${data.round.fighters.map(f=>`<img src="${esc(f.art)}" alt="">`).join('<i>VS</i>')}</span><span>${data.round.fighters.map(f=>esc(f.name)).join(' · ')}</span>`:'Афиша загружается';
   }
   shell.querySelector('.cc-load').textContent=mode?'':error;
  }
  function wager() {
   return `<label class="cc-stake">Ставка, ₣ <input id="cc-stake" type="number" inputmode="numeric" step="1" min="10" max="${data?.limit||1000}" value="${Number(stake)||''}" ${busy?'disabled':''}></label>`;
  }
  function face(f,hp) {
   return `<div class="cc-fighter"><img src="${esc(f.art)}" alt=""><strong>${esc(f.name)}</strong><small>${esc(f.rank)} · ур. ${f.level}</small>${hp===undefined?'':`<progress max="${f.hp}" value="${hp}" aria-label="Здоровье"></progress><small>${hp} / ${f.hp} HP</small>`}</div>`;
  }
  function battle(playingStrike=false) {
   if (!data) return '<p>Загружаем афишу…</p>';
   const r=data.round, b=r.mine;
   const stakes=r.bets.map(x=>`<li>${esc(x.name)} <span>${esc(r.fighters[x.side].name)}</span><b>${fmt(x.stake)} ₣</b></li>`).join('');
   const draws=data.latest?.result;
   if(replay) {
    const events=replay.result.events, current=events[replayIndex-(playingStrike?2:1)], hp=current?.hp;
    const winner=replay.result.winner;
    const lines=events.slice(Math.max(0,replayIndex-4),replayIndex).map(e=>`<li>${esc(replay.fighters[e.side].name)} · ${esc(e.move)} — ${e.damage?`${e.critical?'крит · ':''}−${e.damage} HP`:'промах'}</li>`).join('');
    return `<div class="cc-screen-stage cc-replay-stage">${replay.fighters.map((f,i)=>face(f,hp?hp[i]:f.hp)).join('')}</div><p class="cc-readout">${replayIndex===events.length?(winner===null?'Ничья':`Победа: ${esc(replay.fighters[winner].name)}`):'Повтор · '+replayIndex+' / '+events.length}</p><ol class="cc-feed">${lines}</ol><div class="cc-row">${btn('schedule','К афише')}${btn('speed',replayRate===1?'Ускорить ×2':'Скорость ×1')}${btn('skip','К итогу')}${replayIndex===events.length?btn('replay','Смотреть ещё раз'):''}</div>`;
   }
   return `<p class="cc-readout">Ставки до ${clock()} · общий бой для всех городов чата</p><div class="cc-screen-stage">${r.fighters.map(f=>face(f)).join('')}</div><div class="cc-row cc-pools">${r.totals.map((n,i)=>`<span>${esc(r.fighters[i].name)} <b>${fmt(n)} ₣</b></span>`).join('')}</div>${b?`<p>Твоя ставка: ${fmt(b.stake)} ₣ на «${esc(r.fighters[b.side].name)}».</p>`:wager()+`<div class="cc-row">${r.fighters.map((f,i)=>btn('bet:'+i,'На «'+esc(f.name)+'»')).join('')}</div>`}<details ${stakes?'':'hidden'}><summary>Кто на кого поставил</summary><ul class="cc-stakes">${stakes}</ul></details><small>Выигравшие делят ставки проигравшей стороны за вычетом комиссии до ${data.commission}%. При ничьей или ставках только на одного бойца — возврат.</small>${draws?`<section class="cc-replay"><h3>Последний бой</h3><p>${data.latest.fighters.map(f=>esc(f.name)).join(' против ')}${data.latest.mine?` · ${draws.refunded?'возврат':'выплата'} ${fmt(draws.payout)} ₣`:''}</p>${btn('replay','▶ Смотреть бой','cc-gold')}</section>`:''}${demoAdvance?btn('advance','Демо: завершить приём ставок'):''}`;
  }
  function roulette() {
   const r=personal.roulette;
   return `${wheelMarkup}<p class="cc-readout" role="status">${busy?'Крупье запускает шарик…':r?`Выпало ${r.pocket} · ${colorName[r.color]} · ${resultText(r)}`:'Выигрыш на цвете — ×2. Если выпал 0, обе ставки на цвет проигрывают.'}</p>${wager()}<div class="cc-row">${btn('red','Красное','cc-red')}${btn('black','Чёрное','cc-black')}</div>`;
  }
  function dice() {
   const r=personal.dice;
   const pair = v => `<div class="cc-dice-pair">${(v||[5,2]).map(die).join('')}</div>`;
   return `<div class="cc-dice-tray"><div><small>Ты</small>${pair(r?.player)}</div><div><small>Дом</small>${pair(r?.dealer)}</div></div><p class="cc-readout" role="status">${busy?'Кости летят…':r?`${r.player.join(' + ')} против ${r.dealer.join(' + ')} · ${resultText(r)}`:'У кого выше сумма — тот выиграл. Ничья возвращает ставку. Победа: ×1,95 до округления.'}</p>${wager()}${btn('throw','Бросить кости','cc-gold')}`;
  }
  function blackjack() {
   const hand=data?.hand||personal.blackjack?.hand;
   return `<div class="cc-cards"><div><small>Дилер ${hand?.dealer_total??''}</small><div>${(hand?.dealer||[null,null]).map(card).join('')}</div></div><div><small>Ты ${hand?.total??''}</small><div>${(hand?.player||[null,null]).map(card).join('')}</div></div></div><p class="cc-readout" role="status">${hand&&!hand.playing?resultText(hand):'Набери ближе к 21, не перебирая. Дилер останавливается на 17. Ничья возвращает ставку.'}</p>${hand?.playing?`<div class="cc-row">${btn('hit','Ещё карту','cc-gold')}${btn('stand','Хватит')}</div><small>Через пять минут раздача автоматически завершится как «Хватит».</small>`:wager()+btn('deal','Раздать карты','cc-gold')}`;
  }
  function render(playingStrike=false) {
   if(!active())return;
   status();if(!mode)return;
   const openDetails=pane.querySelector('details')?.open;
   const focused=document.activeElement?.dataset?.casino;
   if(animating)return;
   pane.innerHTML=`<div class="cc-pane-head"><div><span>${mods[mode][0]} · ИГОРНЫЙ ДОМ</span><h2>${mods[mode][1]}</h2></div>${btn('close','Закрыть ×','cc-back')}</div>${({fight:()=>battle(playingStrike),roulette,dice,blackjack})[mode]()}<p class="cc-error" role="alert">${esc(error)}</p>`;
   if(openDetails&&pane.querySelector('details'))pane.querySelector('details').open=true;
   if(!data||busy) pane.querySelectorAll(busy?'button':'button:not([data-casino=close])').forEach(e=>{e.disabled=true;});
   if(mode==='roulette')setWheel();
   if(focused)Array.from(pane.querySelectorAll('[data-casino]')).find(e=>e.dataset.casino===focused)?.focus({preventScroll:true});
  }
  function setWheel(){
   if(!personal.roulette)return;
   pane.querySelector('.cc-rotor').style.transform=`rotate(${rotor}deg)`;
   const ball=pane.querySelector('.cc-ball-orbit');ball.style.transform=`rotate(${orbit}deg)`;ball.classList.add('landed');
   if(!busy)pane.querySelector(`[data-pocket="${personal.roulette.pocket}"]`)?.classList.add('winning');
  }
  async function spin(r){
   const a=pane.querySelector('.cc-rotor'),b=pane.querySelector('.cc-ball-orbit');
   const startRotor=rotor%360,startOrbit=orbit%360;
   const gentle=reduced(),duration=gentle?650:3200;
   rotor=startRotor+(gentle?0:360*2)+138;
   const target=(rotor+step*wheel.indexOf(r.pocket))%360;
   orbit=startOrbit-(gentle?0:360*4)-((startOrbit-target+720)%360);
   if(!a?.animate||!b)return;
   animating=true;
   pane.querySelector('.cc-readout').textContent='Шарик на колесе…';
   const ball=b.querySelector('i');
   const animations=[a.animate([{transform:`rotate(${startRotor}deg)`},{transform:`rotate(${rotor}deg)`}],{duration,easing:'cubic-bezier(.17,.72,.21,1)',fill:'forwards'}),
    b.animate([{transform:`rotate(${startOrbit}deg)`},{transform:`rotate(${orbit}deg)`}],{duration,easing:'cubic-bezier(.12,.57,.24,1)',fill:'forwards'}),
    ball.animate([{top:'3%'},{top:'2%',offset:.56},{top:'15%',offset:.86},{top:'12%',offset:.92},{top:'11%'}],{duration,fill:'forwards'})];
   await Promise.allSettled(animations.map(x=>x.finished));animating=false;
  }
  async function rollDice(r){
   const cubes=[...pane.querySelectorAll('.cc-die')];
   if(!cubes[0]?.animate)return;
   animating=true;
   const end=[...r.player,...r.dealer],gentle=reduced();
   const animations=cubes.map((cube,i)=>{
    const side=i%2?1:-1, z=side*(210+17*i);
    const replace=n=>{cube.innerHTML=pipFaces[n].map(p=>`<b style="grid-area:${Math.ceil(p/3)}/${(p-1)%3+1}"></b>`).join('');};
    const animation=cube.animate(gentle?[{opacity:.45},{opacity:1}]:[
     {transform:`translate(${side*15}px,-12px) rotate(${side*45}deg)`},
     {transform:`translate(${side*25}px,-36px) rotate(${z}deg) scale(1.12)`,offset:.35},
     {transform:`translate(${side*5}px,5px) rotate(${side*343}deg)`,offset:.66},
     {transform:`translate(0,-8px) rotate(${side*367}deg)`,offset:.82},
     {transform:`translate(0,0) rotate(${side*360}deg)`}
    ],{duration:gentle?350:800+i*45,delay:gentle?0:i*35,easing:'ease-out'});
    const cosmetic=setInterval(()=>{if(active())replace(1+Math.floor(Math.random()*6));},105);
    return animation.finished.catch(()=>{}).finally(()=>{clearInterval(cosmetic);replace(end[i]);});
   });
   await Promise.all(animations);animating=false;
  }
  function animateStrike(e){
   const stage=pane.querySelector('.cc-replay-stage');
   if(!stage||!e||!stage.animate)return;
   const fighters=stage.querySelectorAll('.cc-fighter'), a=fighters[e.side], t=fighters[1-e.side];
   const attacker=a.querySelector('img'), target=t.querySelector('img');
   const direction=e.side===0?1:-1, flip=e.side===0?-1:1, magical=e.kind==='magic';
   const gentle=reduced(), duration=560/replayRate, reach=Math.min(125,stage.clientWidth*.235);
   const pose=(distance=0,y=0,tilt=0)=>`translate(${distance}px,${y}px) rotate(${tilt}deg) scaleX(${flip})`;
   if(!gentle)attacker.animate([{transform:pose()},{transform:pose(-direction*10,0,-direction*5),offset:.16},
    {transform:pose(direction*(magical?14:reach),magical?-9:-4,direction*6),offset:.48},{transform:pose()}],{duration,easing:'ease-in-out'});
   const marker=document.createElement('span');marker.className=`cc-hit-num ${e.critical?'crit':''} ${e.damage?'':'miss'}`;
   marker.textContent=e.damage?`−${e.damage}`:'Промах'; t.append(marker);
   setTimeout(()=>{
    if(!active()||!stage.isConnected)return;
    const hp=e.hp[1-e.side],bar=t.querySelector('progress');
    bar.value=hp;bar.nextElementSibling.textContent=`${hp} / ${bar.max} HP`;
    if(hp===0) t.classList.add('cc-defeated');
   },duration*.43);
   marker.animate([{opacity:0,transform:'translate(-50%, 8px)'},{opacity:1,offset:.3},{opacity:1,offset:.74},{opacity:0,transform:'translate(-50%, -17px)'}],{duration:duration*.63,delay:duration*.37,fill:'both'});
   if(!gentle)target.animate([{translate:'0'},{translate:`${direction*(e.damage?17:26)}px ${e.damage?1:-6}px`,filter:e.damage?'brightness(1.65) drop-shadow(0 0 7px #ff916b)':'opacity(.52)',offset:.35},{translate:'0'}],{duration:duration*.55,delay:duration*.41,easing:'ease-out'});
   if(!gentle){
    const flare=document.createElement('i');flare.className=`cc-strike-fx ${magical?'magic':''}`;
    flare.style.setProperty('--dir',direction);flare.setAttribute('aria-hidden','true');stage.append(flare);
    if(magical)flare.animate([{left:e.side?'74%':'26%',scale:'.4',opacity:0},{opacity:1,offset:.18},{left:e.side?'26%':'74%',scale:'1.35',opacity:0}],{duration:duration*.53,delay:duration*.19,fill:'both'});
    else {flare.style.left=e.side?'36%':'64%';flare.animate([{opacity:0,scale:'.5'},{opacity:1,scale:'1.2',offset:.3},{opacity:0,scale:'1.7'}],{duration:duration*.37,delay:duration*.36,fill:'both'});}
   }
  }
  function close() {
   clearTimeout(replayTimer);replay=null;mode='';error='';dialog.close();status();lastSpot?.focus({preventScroll:true});
  }
  dialog.addEventListener('cancel',e=>{e.preventDefault();if(!busy)close();},{signal:life.signal});
  pane.addEventListener('input',e=>{if(e.target.id==='cc-stake')stake=e.target.value;},{signal:life.signal});
  function replayTick(){
   clearTimeout(replayTimer);
   if(replay&&replayIndex<replay.result.events.length)replayTimer=setTimeout(()=>{const event=replay.result.events[replayIndex++];render(true);animateStrike(event);replayTick();},720/replayRate);
  }
  function updateRound() {
   if(!data||busy||polling||document.hidden||!active())return;
   const requested=epoch;
   polling=true;
   read().then(value=>{if(!active()||busy||epoch!==requested)return;apply(value);status();if(mode==='fight'&&!replay&&document.activeElement?.id!=='cc-stake')render();}).catch(()=>{}).finally(()=>{polling=false;});
  }
  shell.addEventListener('click',async e=>{
   const button=e.target.closest('[data-casino]');if(!button||!active())return;
   const cmd=button.dataset.casino;
   if(cmd==='exit'){life.abort();onExit?.();return;}
   if(busy)return;
   if(Object.hasOwn(mods,cmd)){lastSpot=button;error='';mode=cmd;render();dialog.showModal();return;}
   if(cmd==='close'){close();return;}
   if(cmd==='schedule'){clearTimeout(replayTimer);replay=null;render();return;}
   if(cmd==='speed'){replayRate=3-replayRate;replayTick();render();return;}
   if(cmd==='skip'){replayIndex=replay.result.events.length;replayTick();render();return;}
   if(cmd==='replay'){replay=replay||data.latest;replayIndex=0;replayRate=1;render();replayTick();return;}
   if(!data)return;
   let body=null;
   if(cmd==='red'||cmd==='black')body={game:'roulette',color:cmd};
   else if(cmd==='throw')body={game:'dice'};
   else if(cmd==='deal')body={game:'blackjack'};
   else if(cmd==='hit'||cmd==='stand')body={game:cmd,hand:data.hand?.id};
   else if(cmd.startsWith('bet:'))body={game:'bet',round:data.round.id,side:Number(cmd.slice(4))};
   else if(cmd!=='advance'||!demoAdvance)return;
   if(body) {
    if(!body.hand)body.stake=Number(stake);
    const signature=JSON.stringify(body);
    const nonce=retry?.signature===signature?retry.nonce:crypto.randomUUID();
    retry={signature,nonce};body={...body,nonce,chat};
   }
   epoch++;busy=true;error='';render();
   try {
    const value=body?await api(endpoint,body):await demoAdvance();
    if(!active())return;
    retry=null;
    const r=value.game_result;
    if(r?.game==='roulette')await spin(r);
    if(r?.game==='dice')await rollDice(r);
    if(!active())return;
    if(r)personal[r.game]=r;
    apply(value);
   }catch(err){error=err.message;if(err.status>=400&&err.status<500)retry=null;}
   finally{busy=false;render();}
  },{signal:life.signal});
  status();
  read().then(v=>{if(active()){apply(v);render();}}).catch(err=>{error=err.message;render();});
  ticks=setInterval(()=>{
   if(!data||document.hidden)return;
   shell.querySelectorAll('.cc-time').forEach(el=>el.textContent=remain());
   if(now()>=data.round.closes&&roundSeen!==data.round.id&&!busy&&!polling){roundSeen=data.round.id;updateRound();}
  },500);
  poll=setInterval(updateRound,12000);
 }
 window.CityCasino={open};
})();
