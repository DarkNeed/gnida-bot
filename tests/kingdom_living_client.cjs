const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
let input='';process.stdin.on('data',s=>input+=s);process.stdin.on('end',async()=>{
 try{
 const view=JSON.parse(input),app={innerHTML:'',events:{},addEventListener(k,f){this.events[k]=f},querySelector(){return null}};
 const sandbox={window:{},console,AbortController,crypto:require('node:crypto').webcrypto,setInterval:()=>1,clearInterval(){},document:{hidden:false},fetch:async path=>({ok:true,json:async()=>path==='/api/kingdom/chats'?{chats:[{chat_id:-100,title:'Мир'}]}:structuredClone(view)})};vm.createContext(sandbox);
 for(const file of ['kingdom-map','kingdom-army','kingdom-diplomacy','kingdom-budget','kingdom'])vm.runInContext(fs.readFileSync('webapp/'+file+'.js','utf8'),sandbox);
 await sandbox.window.KingdomApp.open({app,chat:-100,initData:'test'});
 const atlas=sandbox.window.KingdomAtlas;
 assert.equal((app.innerHTML.match(/data-k-tile="/g)||[]).length,view.tiles.length);
 assert.match(app.innerHTML,/<rect width="964" height="652" fill="url\(#k-earth\)"/);
 assert.equal((app.innerHTML.match(/class="k-land-surface"/g)||[]).length,1);
 assert.match(app.innerHTML,/clip-path="url\(#k-land-outline\)"/);
 assert.doesNotMatch(app.innerHTML,/data-map-paint=/);
 assert.match(app.innerHTML,/class="k-brushed-routes"/);
 assert.match(app.innerHTML,/data-k-biome-art="snow"/);
 assert.match(app.innerHTML,/data-k-biome-art="swamp"/);
 assert.match(app.innerHTML,/atlas-land-v3\.webp/);
 assert.match(app.innerHTML,/atlas-routes-v3\.webp/);
 for(const name of ['lanterns','garden','statue','cemetery','road','atlas-banner','atlas-crown','atlas-compass','event-moon','event-star','event-sun','event-cart','special-watchtower','special-temple','special-wonder','special-academy']){
  assert.ok(fs.statSync('webapp/assets/kingdom-paint/'+name+'-v3.webp').size>0);
  assert.ok(app.innerHTML.includes('/'+name+'-v3.webp'));
 }
 assert.match(atlas.marker({icon:'cart',claimed:true}),/k-timed-marker claimed.*#k-event-cart/);
 assert.match(atlas.flag('#a1b2c3',0,0,'moon'),/#k-atlas-banner.*#a1b2c3.*☾/);
 assert.doesNotMatch(atlas.flag('#a1b2c3',0,0,'moon'),/<circle/);
 assert.match(atlas.decor('cemetery'),/#k-cemetery/);
 assert.equal(atlas.decor('none'),'');
 assert.doesNotMatch(app.innerHTML,/feGaussianBlur|feTurbulence|mix-blend-mode/);
 const rerouted=atlas.background({...view,tiles:view.tiles.map(t=>t.terrain==='river'?{...t,terrain:'plain'}:t)});
 assert.doesNotMatch(rerouted,/atlas-routes-v3\.webp|feTurbulence/);
 assert.match(rerouted,/class="k-brushed-routes"/);
 assert.equal(atlas.biomeAt({q:4,r:1}),'snow');
 assert.equal(atlas.biomeAt({q:12,r:2}),'swamp');
 assert.equal(atlas.biomeAt({q:1,r:8}),'temperate');
 assert.match(atlas.art({q:0,r:0,terrain:'forest'},[]),/<use href="#k-(grove|oak|pines|coppice)"/);
 assert.match(atlas.art({q:0,r:0,terrain:'hills'},[]),/<use href="#k-(ridge|slate|crags|boulders)"/);
 assert.match(atlas.art({q:4,r:1,terrain:'forest'},[]),/<use href="#k-(snow-firs|snow-pine|frost-brush)"/);
 assert.match(atlas.art({q:12,r:2,terrain:'forest'},[]),/<use href="#k-(bog-tree|cypresses|reeds)"/);
 assert.equal(atlas.art({q:4,r:1,terrain:'river'},[]),'');
 assert.equal(atlas.art({q:4,r:1,terrain:'road'},[]),'');
 const terrainShapes=(terrain,biome)=>new Set(view.tiles.filter(t=>atlas.biomeAt(t)===biome).map(t=>atlas.art({q:t.q,r:t.r,terrain},[]))
  .map(mark=>mark.match(/href="#k-([^"]+)/)?.[1]).filter(Boolean));
 for(const biome of ['snow','swamp','temperate'])for(const terrain of ['forest','hills']){
  assert(terrainShapes(terrain,biome).size>=2,biome+' should have varied '+terrain);
 }
 for(const [kind,id] of [['guild','ruin'],['boss','rift'],['faction','keep'],['war','fort']]){
  assert(atlas.art({q:0,r:0,site:{kind}},[]).includes('href="#k-'+id+'"'));
 }
 const ground=atlas.cityGround(atlas.cityLayout(8));
 assert.equal((ground.match(/class="k-land-surface"/g)||[]).length,1);
 assert.match(ground,/clip-path="url\(#k-city-land-outline\)"/);
 assert.match(ground,/ground-v3\.webp/);
 assert.doesNotMatch(ground,/data-city-ground|data-city-art/);
 const owned=atlas.ownership([{q:0,r:0,town:'a'},{q:0,r:1,town:'a'}],new Map([['a',{own:true,estate:{color:'#786556'}}]]));
 const border=owned.match(/data-k-ownership-border="" d="([^"]+)"/)[1];
 assert.equal((border.match(/M/g)||[]).length,10,'the shared edge inside the estate is not drawn');
 for(const sprite of ['plaza','guild','vacant','house-wood','house-stone','house-blue']){
  const image=atlas.citySprite(sprite);
  assert(image.includes('data-city-art="'+sprite+'"'));
  assert(image.includes(atlas.asset(sprite)));
 }
 for(const sprite of ['grove','ridge','ruin','fort','keep','rift','camp','starter','ground','paper','atlas-land','atlas-routes','plaza','guild','vacant','house-wood','house-stone','house-blue',
  'oak','pines','coppice','slate','crags','boulders','bog-tree','cypresses','reeds','pool','puddles','moss-rock',
  'snow-firs','snow-pine','frost-brush','snow-crags','snow-rocks','snowdrift',
  ...['frontier','gothic','holy','grave','velvet','scrap'].flatMap(style=>['village-'+style,'city-'+style])]){
  assert(fs.existsSync(atlas.asset(sprite).replace(/^\/static\//,'webapp/')),sprite+' not installed');
 }
 assert.notEqual(atlas.citySprite('house-wood'),atlas.citySprite('house-blue'));
 assert.doesNotMatch(app.innerHTML,/<use href="#k-ground-/);
 assert.equal(atlas.townKind({stage:1,estate:{style:'gothic'}}),'village-gothic');
 assert.equal(atlas.townKind({stage:2,estate:{style:'gothic'}}),'city-gothic');
 assert.match(atlas.settlementSprite('starter'),/starter-v3\.webp/);
 const click=k=>app.events.click({target:{closest:s=>s==='[data-k]'?{dataset:{k},disabled:false}:null}});
 assert(app.innerHTML.includes('k-live-camp'));assert(app.innerHTML.includes('Живые лагеря'));
 const nav=()=>app.innerHTML.split('aria-label="Разделы королевства">')[1].split('</nav>')[0];
 assert.equal((nav().match(/data-k="section:/g)||[]).length,4);
 assert(!nav().includes('tab:'));assert(app.innerHTML.includes('class="k-map-label"'));
 const boxes=()=>[...app.innerHTML.matchAll(/data-label-rect="([\d.,-]+)"/g)].map(m=>m[1].split(',').map(Number));
 const checkLabels=()=>{const all=boxes();assert(all.length>5);for(let i=0;i<all.length;i++){const[x,y,w,h]=all[i];assert(x>=0&&y>=0&&x+w<=964&&y+h<=652);for(let j=i+1;j<all.length;j++){const[a,b,c,d]=all[j];assert(!(x<a+c&&x+w>a&&y<b+d&&y+h>b),'nameplates overlap')}}};
 checkLabels();assert(app.innerHTML.includes('data-k="layer:names" aria-pressed="true"'));
 for(const label of app.innerHTML.matchAll(/<g class="k-name-label[^]*?<\/g>/g))assert(!label[0].includes('<rect '),'name background returned');
 await click('layer:names');assert(!app.innerHTML.includes('class="k-map-label"'));assert(app.innerHTML.includes('data-k="layer:names" aria-pressed="false"'));
 await click('layer:names');checkLabels();
 assert(!app.innerHTML.includes('k-resources'));assert(app.innerHTML.includes('k-status-strip'));
 await click('section:town');assert(app.innerHTML.includes('Особые сооружения'));assert(app.innerHTML.includes('Казна и налоги'));
 await click('section:military');assert(app.innerHTML.includes('Отряды и строй'));assert(app.innerHTML.includes('Походы и отчёты'));
 await click('section:government');assert(app.innerHTML.includes('Политика и вера'));assert(app.innerHTML.includes('Летопись'));
 await click('section:map');await click('campfocus:'+view.camps[0].id);
 checkLabels();assert.equal((app.innerHTML.match(/k-selected-label/g)||[]).length,1);
 await click('layer:camps');assert(!app.innerHTML.includes('class="k-live-camp '));
 await click('layer:camps');assert(app.innerHTML.includes('class="k-live-camp '));
 await click('tab:camps');assert(app.innerHTML.includes('Прочность укреплений'));assert(app.innerHTML.includes('camp_march:'));assert(!app.innerHTML.includes('undefined'));
 await click('camp_march:'+view.camps[0].id);assert(app.innerHTML.includes('Погибшие отряды'));assert(app.innerHTML.includes('role="dialog"'));await click('cancel');
 await click('tab:lands');assert(app.innerHTML.includes('k-estate-color'));assert(app.innerHTML.includes('Имя и украшение'));
 const town=view.towns.find(t=>t.own);await click('decor:'+town.q+':'+town.r);assert(app.innerHTML.includes('k-land-decoration'));await click('cancel');
 await click('tab:specials');assert(app.innerHTML.includes('Военная академия'));assert(app.innerHTML.includes('Чудо государства'));assert(app.innerHTML.includes('special_build:academy'));assert(!app.innerHTML.includes('NaN'));
 await click('special_build:academy');assert(app.innerHTML.includes('120'));assert(app.innerHTML.includes('role="dialog"'));
 console.log('PASS: real living-world renderer and confirmation routes');
 }catch(e){console.error(e);process.exitCode=1}
});
