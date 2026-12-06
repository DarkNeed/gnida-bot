(() => {
  'use strict';
  function paintWinterSnow(host){
    if(!host||host.children.length)return;
    const fragment=document.createDocumentFragment();
    for(let i=0;i<24;i++){
      const flake=document.createElement('i');
      flake.className='winter-flake';
      flake.dataset.variant=String(i%6+1);
      flake.style.setProperty('--left',((i*61+7)%101)+'%');
      flake.style.setProperty('--size',(7+(i*7)%11)+'px');
      flake.style.setProperty('--time',(14+(i*11)%17)+'s');
      flake.style.setProperty('--delay',(-((i*13)%27)-1)+'s');
      flake.style.setProperty('--rest',((i*37+11)%98)+'dvh');
      flake.style.setProperty('--drift',((i*49)%130-65)+'px');
      flake.style.setProperty('--alpha',(0.25+(i*11)%45/100).toFixed(2));
      fragment.append(flake);
    }
    host.append(fragment);
  }
  const root=document.documentElement;
  if(root.dataset.winterTheme==='1'){
    try{
      root.classList.toggle('winter-quiet',localStorage.getItem('gnida.winter.motion')==='off');
    }catch{}
    const snow=document.createElement('div');
    snow.className='arena-winter-snow';
    snow.setAttribute('aria-hidden','true');
    paintWinterSnow(snow);
    document.body.prepend(snow);
  }else{
    paintWinterSnow(document.querySelector('.winter-home .winter-snow'));
  }
})();
