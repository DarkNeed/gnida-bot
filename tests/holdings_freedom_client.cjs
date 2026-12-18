/* Render the real Holdings client from the same data the signed API returns. */
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const view={chat_id:-100,actor_id:20,balance:200,arena_enabled:true,server_time:Date.now()/1000,
 people:[],expeditions:[],sites:[],max_enterprises:3,guards:{escape:{
  guard:{name:'Авантюрин',level:23,personal:true},ransom:100,owner:10,acquired:1,next:0,
 }}};
const app={innerHTML:'',addEventListener(){},removeEventListener(){},querySelector(){return null;}};
const ctx={window:{scrollY:0,scrollTo(){}},setInterval:()=>1,clearInterval(){}};
vm.runInNewContext(fs.readFileSync('webapp/holdings-client','utf8'),ctx);
(async()=>{
 await ctx.window.HoldingsApp.open({app,chat:-100,api:async route=>route.endsWith('/chats')?
  {chats:[{chat_id:-100,title:'Чат'}]}:view});
 const [header]=app.innerHTML.split('<div id="holdings-screen">');
 assert.match(header,/Побег и выкуп.*Авантюрин/);
 assert.match(header,/aventurine-phase-1\.webp/);
 assert.match(header,/data-h="guard_escape" class="primary">Попытаться сбежать/);
 assert.match(header,/data-h="guard_pay_ransom">Выкупиться · 100 ₣/);
 view.guards.escape=null;
 view.trader={finance:{offers:[{worker:20,price:250}]}};
 await ctx.window.HoldingsApp.open({app,chat:-100,api:async route=>route.endsWith('/chats')?
  {chats:[{chat_id:-100,title:'Чат'}]}:view});
 assert.match(app.innerHTML,/data-h="finance-buy:20"[^>]* disabled>Выкупиться у NPC · 250 ₣/);
 assert.doesNotMatch(app.innerHTML,/data-h="guard_escape"/);
})().catch(err=>{console.error(err);process.exitCode=1;});
