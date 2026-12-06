(() => {
  'use strict';
  const doc=document.documentElement, settings=document.currentScript.dataset, cosmetic=settings.cosmetic;
  doc.classList.add('winter-live');
  if(cosmetic)doc.dataset.winterCosmetic=cosmetic;
  if(settings.frame)doc.dataset.winterFrame=settings.frame;
  let enabled=true;
  try{enabled=localStorage.getItem('gnida.winter.motion')!=='off';}catch{}
  const snow=document.createElement('div');snow.className='winter-snow';snow.setAttribute('aria-hidden','true');document.body.prepend(snow);
  window.paintWinterSnow?.(snow);
  const nav=document.createElement('nav');nav.className='winter-return';nav.innerHTML='<a href="/winter-review">❄ Ёлочная площадь</a><button type="button" aria-label="Переключить снег и гирлянды">Снег</button>';
  document.body.prepend(nav);
  const show=()=>{doc.classList.toggle('winter-quiet',!enabled);nav.querySelector('button').setAttribute('aria-pressed',String(enabled));};
  show();nav.querySelector('button').onclick=()=>{enabled=!enabled;show();try{localStorage.setItem('gnida.winter.motion',enabled?'on':'off');}catch{}};
  const app=document.getElementById('app');
  if(!app)return;
  if(!location.search.includes('tgWebAppStartParam=r_')){
    if(settings.wardrobe){
      const openWardrobe=()=>{
        const control=app.querySelector('[data-do="tab:wardrobe"]');
        if(control){ observer.disconnect();control.click(); }
      };
      const observer=new MutationObserver(openWardrobe);
      observer.observe(app,{childList:true,subtree:true});
      openWardrobe();
    }
    return;
  }
  doc.classList.add('winter-fight');
  let continuing=false;
  app.addEventListener('click',async (event)=>{
    const button=event.target.closest('[data-winter-continue]');
    if(!button||continuing)return;
    continuing=true;button.disabled=true;
    try{
      const r=await fetch('/winter/api/action',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({op:'continue',previous:button.dataset.winterContinue})});
      const response=await r.json();
      if(!r.ok||!response.url)throw new Error(response.error||'Не получилось продолжить охоту.');
      location.assign(response.url);
    }catch(error){
      let note=button.parentElement.querySelector('.winter-continue-error');
      if(!note){note=document.createElement('p');note.className='winter-continue-error';note.setAttribute('role','alert');button.after(note);}
      note.textContent=error.message;
      continuing=false;button.disabled=false;
    }
  });
  new MutationObserver(()=>{
    const title=app.querySelector('.raid-screen h1');
    if(title&&title.textContent==='РП-встреча'){title.textContent='Мандариновое нашествие';}
    const tag=app.querySelector('.raid-screen .top .eyebrow');
    if(tag?.textContent.startsWith('ГНИДА ·'))tag.textContent='ЁЛОЧНАЯ ПЛОЩАДЬ · ТЕСТОВЫЙ БОЙ';
    const caption=app.querySelector('.raid-intent small');
    if(caption?.textContent.startsWith('Мастер:'))caption.textContent='Победные дольки появятся в праздничной лавке.';
    const bottom=app.querySelector('[data-raid="rp"]');
    if(bottom){const link=document.createElement('a');link.href='/winter-review';link.className='event-quiet';link.textContent='На Ёлочную площадь';bottom.replaceWith(link);}
  }).observe(app,{childList:true,subtree:true});
})();
