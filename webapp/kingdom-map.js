/* Painted artwork is separate from atlas geometry, rules, and click targets. */
(()=>{
 'use strict';
 const hex=Array.from({length:6},(_,i)=>{const a=(i*60-30)*Math.PI/180;return (Math.cos(a)*34).toFixed(2)+','+(Math.sin(a)*34).toFixed(2);}).join(' ');
 const styles=['frontier','gothic','holy','grave','velvet','scrap'];
 const settlements=styles.flatMap(style=>['village','city'].map(tier=>tier+'-'+style));
 const cities=new Set(['house-wood','house-stone','house-blue','plaza','guild','vacant']);
 const asset=kind=>'/static/assets/kingdom-paint/'+kind+'-v3.webp';
 const townKind=town=>(town.stage>1?'city':'village')+'-'+(styles.includes(town.estate?.style)?town.estate.style:'frontier');
 const settlementFor=(tile,town)=>tile.starter?'starter':town&&town.q===tile.q&&town.r===tile.r?townKind(town):null;
 const atlasImage=(kind,width,height,bottom,attrs='')=>'<image '+attrs+' href="'+asset(kind)+(Object.hasOwn(decorations,kind)||Object.hasOwn(accents,kind)?'?v=ink':'')+'" x="'+(-width/2)+'" y="'+(bottom-height)+'" width="'+width+'" height="'+height+'" preserveAspectRatio="xMidYMax meet" aria-hidden="true" pointer-events="none"/>';
 const settlementSprite=(kind,stage)=>kind&&(kind==='starter'||settlements.includes(kind))?
  atlasImage(kind,stage===3?67:stage===1?49:57,stage===3?59:stage===1?45:51,19,'class="k-settlement-sprite"'):'';
 const definitions={grove:[54,48,15],ridge:[59,44,13],ruin:[45,43,16],fort:[53,46,17],keep:[39,44,17],rift:[47,46,16],camp:[51,39,18],
  oak:[51,45,14],pines:[45,49,15],coppice:[47,37,14],slate:[55,29,12],crags:[58,44,13],boulders:[38,25,11],
  'bog-tree':[49,50,16],cypresses:[52,49,15],reeds:[37,28,12],pool:[61,30,15],puddles:[53,29,15],'moss-rock':[47,30,14],
  'snow-firs':[51,49,15],'snow-pine':[41,49,15],'frost-brush':[34,24,12],'snow-crags':[58,46,15],'snow-rocks':[50,31,13],snowdrift:[55,28,13]};
 const decorations={lanterns:[56,40,17],garden:[54,34,21],statue:[41,43,20],cemetery:[58,39,20],road:[62,43,21]};
 const accents={'atlas-banner':[23,31,8],'atlas-crown':[21,17,8],'atlas-compass':[85,85,42.5],
  'event-moon':[36,36,18],'event-star':[36,36,18],'event-sun':[36,36,18],'event-cart':[36,36,18],
  'special-watchtower':[19,22,10],'special-temple':[20,20,10],'special-wonder':[19,19,9],'special-academy':[16,16,8]};
 const painted=(kind,attrs='')=>'<use href="#k-'+kind+'" '+attrs+' aria-hidden="true" pointer-events="none"/>';
 const inkPattern=(id,kind,size)=>'<pattern id="'+id+'" width="'+size+'" height="'+size+'" patternUnits="userSpaceOnUse"><image href="'+asset(kind)+'" width="'+size+'" height="'+size+'" preserveAspectRatio="xMidYMid slice"/></pattern>';
 const defs=`<defs>
 <radialGradient id="k-earth" cx=".35" cy=".58" r=".8"><stop stop-color="#2c2d2b"/><stop offset="1" stop-color="#202122"/></radialGradient>
 ${inkPattern('k-atlas-paper','paper',514)}
 ${Object.entries({...definitions,...decorations,...accents}).map(([kind,[w,h,b]])=>atlasImage(kind,w,h,b,'id="k-'+kind+'"')).join('')}
 </defs>`;
 const center=t=>[45+t.q*60+(t.r%2)*30,46+t.r*52];
 const rounded=n=>Math.round(n*10)/10;
 // Presentation only. Adding a biome means adding a palette, props and one or more zones;
 // territory, contracts and resource yields still use the server's original terrain.
 const biomes={
  temperate:{forest:['grove','oak','pines','coppice','grove','oak'],hills:['ridge','slate','crags','ridge','boulders'],plain:['','','','','boulders','coppice']},
  snow:{name:'Снежное нагорье',color:'#b2bdbe',opacity:.87,accent:'#d1d6ce',forest:['snow-firs','snow-pine','snow-firs','snow-pine','frost-brush'],hills:['snow-crags','snow-rocks','snow-crags'],plain:['snowdrift','frost-brush','','snow-pine','snow-rocks','snowdrift']},
  swamp:{name:'Болота',color:'#35483e',opacity:.89,accent:'#66613d',forest:['bog-tree','cypresses','bog-tree','cypresses','reeds'],hills:['moss-rock','moss-rock','reeds'],plain:['pool','puddles','reeds','pool','bog-tree','']}
 };
 const biomeZones=[
  {id:'snow',edge:[[105,0],[228,-12],[370,6],[496,-8],[572,48],[556,102],[489,148],[427,141],[352,195],[270,187],[172,144],[128,88]],
   accents:[[[185,48],[253,28],[319,52],[299,103],[213,110]],[[374,34],[465,12],[518,65],[461,111],[400,89]]]},
  {id:'swamp',edge:[[671,91],[714,56],[781,63],[832,88],[887,67],[935,130],[946,198],[910,251],[854,266],[807,243],[741,277],[682,238],[653,166]],
   accents:[[[658,127],[738,90],[784,125],[753,156],[689,177]],[[806,197],[862,163],[909,208],[875,249],[823,234]]],
   details:[['pool',745,194,1.05],['puddles',885,106,-1.05],['puddles',898,229,.93]]}
 ];
 function inside([x,y],edge){
  let found=false;
  for(let i=0,j=edge.length-1;i<edge.length;j=i++){
   const [ax,ay]=edge[j],[bx,by]=edge[i];
   if((ay>y)!==(by>y)&&x<(bx-ax)*(y-ay)/(by-ay)+ax)found=!found;
  }
  return found;
 }
 const biomeAt=tile=>biomeZones.find(zone=>inside(center(tile),zone.edge))?.id||'temperate';
 const biomeName=tile=>biomes[biomeAt(tile)].name||'';
 // Smooth the silhouette further with a rounded contour, then feather only its edge.
 function softContour(points){
  const middle=(a,b)=>a.map((value,i)=>rounded((value+b[i])/2));
  return 'M'+middle(points.at(-1),points[0])+points.map((point,i)=>'Q'+point+' '+middle(point,points[(i+1)%points.length])).join('')+'Z';
 }
 function biomePaint(){
  return '<defs><filter id="k-biome-feather" x="-38%" y="-72%" width="176%" height="244%" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="17"/></filter></defs>'
   +biomeZones.map(({id,edge,accents})=>{const {color,opacity,accent}=biomes[id];
    return '<g data-k-biome="'+id+'" filter="url(#k-biome-feather)"><path d="'+softContour(edge)+'" fill="'+color+'" opacity="'+opacity+'"/>'
     +accents.map(points=>'<path d="'+softContour(points)+'" fill="'+accent+'" opacity=".55"/>').join('')+'</g>';
   }).join('');
 }
 function biomeDetails(){
  return '<g class="k-biome-details" clip-path="url(#k-land-outline)" opacity=".8" pointer-events="none" aria-hidden="true">'
   +biomeZones.flatMap(({details=[]})=>details.map(([kind,x,y,scale])=>'<use href="#k-'+kind+'" transform="translate('+x+' '+y+') scale('+scale+' '+Math.abs(scale)+')"/>')).join('')+'</g>';
 }
 // Work in thirds of a map unit so adjoining edges share exact coordinates.
 const cellCorners=[[0,-104],[90,-52],[90,52],[0,104],[-90,52],[-90,-52]];
 const pointsPath=points=>'M'+points.join('L')+'Z';
 function groundSurface(centers,id,width,height,opacity,paint=''){
  // One painted surface and an overlapping clip, not one painted patch per cell.
  const outline=centers.map(([x,y])=>pointsPath(cellCorners.map(([a,b])=>[rounded(x+a*.347),rounded(y+b*.347)]))).join(' ');
  const size='width="'+width+'" height="'+height+'"';
  return '<defs><clipPath id="'+id+'"><path d="'+outline+'"/></clipPath></defs>'
   +'<g class="k-land-surface" clip-path="url(#'+id+')" pointer-events="none" aria-hidden="true">'
   +(paint||'<rect '+size+' fill="#505248"/><image href="'+asset('ground')+'" '+size+' preserveAspectRatio="xMidYMid slice" opacity="'+opacity+'"/>')+'</g>';
 }
 function ownership(tiles,towns){
  const estates=new Map(),project=([x,y])=>[rounded(x/3),rounded(y/3)];
  for(const tile of tiles){
   const town=towns.get(tile.town);
   if(!town)continue;
   if(!estates.has(tile.town))estates.set(tile.town,{town,cells:[],edges:new Map()});
   const {cells,edges}=estates.get(tile.town),[x,y]=center(tile);
   const points=cellCorners.map(([a,b])=>[x*3+a,y*3+b]);
   cells.push(pointsPath(points.map(project)));
   points.forEach((start,i)=>{
    const end=points[(i+1)%6],key=[start.join(','),end.join(',')].sort().join(':');
    if(edges.has(key))edges.delete(key);
    else edges.set(key,'M'+project(start)+'L'+project(end));
   });
  }
  return '<g class="k-realm-outlines" pointer-events="none" aria-hidden="true">'+Array.from(estates.values(),({town,cells,edges})=>{
   const color=/^#[0-9a-f]{6}$/i.test(town.estate?.color||'')?town.estate.color:town.own?'#d5b67b':'#91b9bc';
   return '<path d="'+cells.join(' ')+'" fill="'+color+'" opacity=".10"/><path data-k-ownership-border="" d="'+Array.from(edges.values()).join(' ')+'" fill="none" stroke="'+color+'" stroke-opacity=".72" stroke-width="1.55"/>';
  }).join('')+'</g>';
 }
 function tracedRoute(points){
  if(points.length<2)return '';
  return 'M'+points[0]+points.slice(1).map((b,i)=>{
   const a=points[i],left=points[Math.max(0,i-1)],right=points[Math.min(points.length-1,i+2)];
   const u=a.map((n,j)=>rounded(n+(b[j]-left[j])*.15)),v=b.map((n,j)=>rounded(n-(right[j]-a[j])*.15));
   return ' C'+u+' '+v+' '+b;
  }).join('');
 }
 // The current world shares a river across chats. Nonstandard geography still draws live paths.
 const defaultRiver=[[3,0],[3,1],[3,2],[4,3],[4,4],[4,5],[5,6],[5,7],[5,8],[6,9],[6,10]].map(([q,r])=>center({q,r}));
 const boardImage=kind=>'<image href="'+asset(kind)+'" width="964" height="652"/>';
 function routePaint(river,brush=false){
  const path=river.length?tracedRoute([[river[0][0]-8,-18],...river,[river[river.length-1][0]+21,666]]):'';
  const road=tracedRoute([[-15,304],[98,308],[151,312],[205,305],[287,308],[338,304],[399,306],[465,302],[535,306],[600,311],[659,304],[732,306],[801,301],[858,306],[928,310],[981,306]]);
  return `<g fill="none" stroke-linecap="round" stroke-linejoin="round"${brush?' filter="url(#k-path-brush)"':''}>
    <path d="${path}" stroke="#24342e" stroke-width="27" opacity=".8"/>
    <path d="${path}" stroke="#35746a" stroke-width="22"/>
    <path d="${path}" transform="translate(-3 1)" stroke="#449386" stroke-width="12" opacity=".85"/>
    <path d="${path}" transform="translate(2 -1)" stroke="#88a396" stroke-width="2.1" stroke-dasharray="18 10 5 30 35 12 3 6" opacity=".64"/>
    <path d="${path}" transform="translate(-4 3)" stroke="#b0b99a" stroke-width="1.2" stroke-dasharray="3 12 34 31 16 6" opacity=".43"/>
    <path d="${road}" stroke="#41392d" stroke-width="8" opacity=".74"/>
    <path d="${road}" stroke="#a18b71" stroke-width="5.6" opacity=".92"/>
    <path d="${road}" transform="translate(0 1.6)" stroke="#c2ab8b" stroke-width="1.35" stroke-dasharray="10 9 4 24 31 9" opacity=".56"/>
   </g>`;
 }
 function background(view){
  const river=view.tiles.filter(t=>t.terrain==='river').sort((a,b)=>a.r-b.r||a.q-b.q).map(center);
  const standard=river.length===defaultRiver.length&&river.every(([x,y],i)=>x===defaultRiver[i][0]&&y===defaultRiver[i][1]);
  const provinces=(view.regions||[]).map((region,i)=>{
   const [x,y]=center(region);const colors=['#b99966','#86b398','#aa9bca','#d18f74'];
   return '<ellipse cx="'+x+'" cy="'+y+'" rx="'+(i===3?112:91)+'" ry="'+(i===3?87:69)+'" fill="'+colors[i]+'" fill-opacity=".045" stroke="'+colors[i]+'" stroke-opacity=".25" stroke-dasharray="2 7"/>';
  }).join('');
  return defs+`<rect width="964" height="652" fill="url(#k-earth)"/>
   <rect width="964" height="652" fill="url(#k-atlas-paper)" pointer-events="none" aria-hidden="true"/>
   ${groundSurface(view.tiles.map(center),'k-land-outline',964,652,.58,boardImage('atlas-land'))}
   ${biomeDetails()}
   ${provinces}
   <g class="k-brushed-routes" pointer-events="none" clip-path="url(#k-land-outline)">${standard?boardImage('atlas-routes'):routePaint(river)}</g>`;
 }
 // Source SVG for tools/pack_kingdom_background.cjs, never mounted in the Mini App.
 function paintSources(){
  const wrap=body=>'<svg xmlns="http://www.w3.org/2000/svg" width="964" height="652" viewBox="0 0 964 652">'+body+'</svg>';
  return {'atlas-land':wrap('<rect width="964" height="652" fill="#505248"/>'+biomePaint()
   +'<image href="'+asset('ground')+'" width="964" height="652" preserveAspectRatio="xMidYMid slice" opacity=".58" style="mix-blend-mode:soft-light"/>'),
   'atlas-routes':wrap('<defs><filter id="k-path-brush" x="-4%" y="-8%" width="108%" height="116%" color-interpolation-filters="sRGB"><feTurbulence type="fractalNoise" baseFrequency=".24 .27" numOctaves="2" seed="41" result="bristles"/><feDisplacementMap in="SourceGraphic" in2="bristles" scale="4.8" xChannelSelector="R" yChannelSelector="G"/></filter></defs>'+routePaint(defaultRiver,true))};
 }

 const emblems={crown:'♛',moon:'☾',sun:'☀',skull:'☠',rose:'✿',tower:'♜'};
 const flag=(color,x,y,emblem)=>'<g class="k-painted-flag" transform="translate('+x+' '+y+')" pointer-events="none">'+
  painted('atlas-banner')+'<path d="M-5.8-14l2 .1 .1 10.1-2.2 .4z" fill="'+(/^#[a-f\d]{6}$/i.test(color)?color:'#b8a38a')+'" opacity=".42"/>'+
  (emblem?'<text x=".3" y="-7.6" text-anchor="middle" font-size="6.8" fill="#362e24">'+(Object.hasOwn(emblems,emblem)?emblems[emblem]:emblems.crown)+'</text>':'')+'</g>';
 function art(tile,towns){
  const owner=towns.find(t=>t.id===tile.town),e=owner?.estate,land=e?.tiles?.[tile.q+':'+tile.r];
  if(tile.camp){
   const c=tile.camp,ruin=c.status==='ruins';
   return '<g class="k-live-camp '+(ruin?'ruin':'')+'"><use href="#k-'+(ruin?'ruin':'camp')+'"/>'+(ruin?'':flag(c.color,9,-24))+'<rect x="-20" y="23" width="40" height="3" rx="1.5" fill="#222b2b"/><rect x="-20" y="23" width="'+(40*c.hp/c.max_hp)+'" height="3" rx="1.5" fill="'+c.color+'"/>'+(c.busy?'<circle cx="23" cy="-15" r="3.5" fill="#e7b56a"/>':'')+'</g>';
  }
  if(land?.decoration&&land.decoration!=='none'&&!towns.some(t=>t.q===tile.q&&t.r===tile.r))return decor(land.decoration);
  if(tile.site?.kind==='war')return '<g class="k-mini-war"><use href="#k-fort"/>'+flag('#c48a78',1,-25)+'</g>';
  const capital=towns.find(t=>t.q===tile.q&&t.r===tile.r);
  if(capital)return '<g class="k-mini-town '+(capital.own?'own':'')+'">'+flag(e?.color||'#91b9bc',25,-14,e?.emblem||'crown')+'</g>'+
   (capital.stage===3?painted('atlas-crown','transform="translate(0 -23)"'):'')+townAccents(e);
  if(tile.site){
   const s=tile.site,kind=s.kind==='faction'?'keep':s.kind==='boss'?'rift':'ruin';
   return '<g class="k-mini-site"><use href="#k-'+kind+'"/>'+(kind==='keep'?flag(({velvet:'#c388b4',heating:'#ba8c58',light:'#d2ca91',grave:'#7caa9c'}[s.target]||'#b8a3cf'),9,-24):'')+'</g>';
  }
  const biome=biomeAt(tile),choices=biomes[biome][tile.terrain];
  if(!choices)return '';
  // Independent bits keep the silhouettes, size and offset stable across renders without grid stripes.
  let roll=Math.imul(tile.q+11,0x632be5ab)^Math.imul(tile.r+29,0x85157af5);
  roll=Math.imul(roll^(roll>>>16),0x7feb352d);roll=(roll^(roll>>>15))>>>0;
  const kind=choices[roll%choices.length];
  if(!kind)return '';
  const scale=.77+((roll>>>11)&15)*.018,dx=((roll>>>18)&15)-7,dy=((roll>>>23)&7)-3;
  return '<g class="k-terrain-art" data-k-biome-art="'+biome+'" transform="translate('+dx+' '+dy+') scale('+((roll&128)?-scale:scale)+' '+scale+')"><use href="#k-'+kind+'"/></g>';
 }
 function decor(kind){
  return Object.hasOwn(decorations,kind)?'<g class="k-land-decoration">'+painted(kind)+'</g>':'';
 }
 const specials={academy:'special-academy',caravan:'event-cart',watchtower:'special-watchtower',temple:'special-temple',siegeworks:'fort',wonder:'special-wonder'};
 const special=(kind,x)=>Object.hasOwn(specials,kind)?painted(specials[kind],'transform="translate('+x+' 23) scale('+(kind==='caravan'?.44:kind==='siegeworks'?.34:.9)+')"'):'';
 function townAccents(e){
  return (e?.specials?.includes('wonder')?painted('special-wonder','transform="translate(-23 -26) scale(.8)"'):'')+
   (e?.specials?.includes('temple')?painted('special-temple','transform="translate(-24 4)"'):'');
 }
 const foreground=`<g class="k-atlas-ink"><text x="125" y="74" transform="rotate(-8 125 74)">ШЕПЧУЩИЙ ЛЕС</text><text x="685" y="584" transform="rotate(-4 685 584)">ПУСТОШИ ПЕПЛА</text><text x="320" y="446" transform="rotate(66 320 446)">ТИХАЯ</text></g><g class="k-compass" transform="translate(908 590)">${painted('atlas-compass')}<text y="-48">С</text></g><rect x="10" y="10" width="944" height="632" rx="7" fill="none" stroke="#c4b98b" stroke-opacity=".28" pointer-events="none"/>`;
 function marker(e){
  const kind='event-'+e.icon;
  return '<g class="k-timed-marker '+(e.claimed?'claimed':'')+'" transform="translate(18 -22)" pointer-events="none">'+painted(Object.hasOwn(accents,kind)?kind:'event-star')+'</g>';
 }
 function lights(view){return view.towns.map(t=>{const[x,y]=center(t);return '<g class="k-night-lights" pointer-events="none"><circle cx="'+x+'" cy="'+(y+3)+'" r="13" fill="#f8c76f" opacity=".14"/><circle cx="'+x+'" cy="'+(y+3)+'" r="2" fill="#ffe2a0"/></g>';}).join('');}
 function cityLayout(count){
  // Keep the original numbered plots anchored; new plots extend the outer streets.
  const positions=[[0,0],[1,-1],[-1,0],[0,-1],[1,0],[-1,1],[0,1],[0,-2],[1,-2],[2,-2],[-1,-1],[2,-1],[-2,0],[2,0],[-2,1],[1,1],[-2,2],[-1,2],[0,2]];
  const ring=[[1,0],[1,-1],[0,-1],[-1,0],[-1,1],[0,1]];
  for(let n=3;positions.length<count;n++)for(let offset=0;offset<n;offset++)for(const [i,[q,r]] of ring.entries()){
   const [q2,r2]=ring[(i+1)%6];positions.push([q*(n-offset)+q2*offset,r*(n-offset)+r2*offset]);
  }
  const raw=positions.slice(0,count).map(([q,r])=>[q*60+r*30,r*52]);
  const width=88+2*Math.max(...raw.map(([x])=>Math.abs(x))),height=90+2*Math.max(...raw.map(([,y])=>Math.abs(y)));
  return {width,height,centers:raw.map(([x,y])=>[x+width/2,y+height/2])};
 }
 function cityGround({width,height,centers}){
  return '<svg class="k-city-ground" viewBox="0 0 '+width+' '+height+'" aria-hidden="true">'
   +groundSurface(centers,'k-city-land-outline',width,height,.44)+'</svg>';
 }
 function citySprite(kind){
  return cities.has(kind)?'<img data-city-art="'+kind+'" src="'+asset(kind)+'" alt="" draggable="false">':'';
 }
 window.KingdomAtlas={background,ownership,art,foreground,marker,lights,decor,flag,special,hex,center,asset,townKind,settlementFor,settlementSprite,cityLayout,cityGround,citySprite,biomeAt,biomeName,paintSources};
})();
