const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, '..', 'webapp', 'cult.js'), 'utf8');

async function render(side) {
  const events = {};
  const screen = {addEventListener:(name, listener)=>events[name]=listener, querySelectorAll:()=>[]};
  const shell = {dataset:{}};
  const notice = {classList:{toggle(){}}};
  const arena = {};
  const elements = {'#cult-app':shell, '#cult-screen':screen, '#notice':notice, '#arena':arena};
  const state = {actor:10, cult:{id:'0123456789abcdef', name:'Культ <тайны>', patron:'Тун Тун Сахур', description:'', dogmas:'<img src=x>',
    side, direction:'secret', level:1, xp:90, next_xp:100, member_count:1}, mine:{cult:'0123456789abcdef', balance:15, role:'founder'},
    weekly:{earned:15, limit:60, pages:0, page_limit:10}, max_members:60, directory:[], members:[],
    sides:{light:{name:'Светлый', mark:'✦', motto:'Свет'}, dark:{name:'Тёмный', mark:'☾', motto:'Тьма'}},
    directions:{secret:{name:'Тайное', note:'Открывает секреты'}},
    shop:[{id:'scout', name:'Карта разведчика', price:12, level:3, description:'Открывает комнаты'}]};
  let fetched;
  vm.runInNewContext(source, {window:{Telegram:{WebApp:{initData:'signed'}}}, location:{search:'?entry=cult_-100',hash:''}, URLSearchParams,
    document:{querySelector:name=>elements[name]}, fetch:async(path, options)=>{fetched=[path, options.headers['X-Telegram-Init-Data']];return {ok:true,json:async()=>state};}});
  await new Promise(setImmediate);
  assert.deepEqual(fetched, ['/api/cult/-100','signed']);
  assert.equal(shell.dataset.side, side);
  assert.match(screen.innerHTML, /Тун Тун Сахур/);
  assert.doesNotMatch(screen.innerHTML, /sheet-scroll/);
  events.click({target:{closest:()=>({dataset:{op:'tab',arg:'profile'}})}});
  assert.match(screen.innerHTML, /&lt;img src=x&gt;/);
  assert.doesNotMatch(screen.innerHTML, /<img src=x>/);
  events.click({target:{closest:()=>({dataset:{op:'dismiss'}})}});
  assert.doesNotMatch(screen.innerHTML, /sheet-scroll/);
  events.click({target:{closest:()=>({dataset:{op:'tab',arg:'shop'}})}});
  assert.match(screen.innerHTML, /Откроется на 3 уровне/);
  assert.match(screen.innerHTML, /data-op="buy" data-arg="scout" disabled/);
  assert.equal(arena.href, '/?tgWebAppStartParam=menu_-100');
}

Promise.all(['light','dark'].map(render)).catch(error=>{console.error(error);process.exitCode=1;});
