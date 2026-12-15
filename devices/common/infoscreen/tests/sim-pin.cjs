'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert/strict'),path=require('path');
let current,blank=false,page=7,requests=[],responses=[],html='',renderCount=0;
const ctx=vm.createContext({lang:'zh',P:{settings:7},get page(){return page},get blank(){return blank},
 last:{modem:{sim_card:1}},document:{querySelectorAll:()=>[]},esc:s=>String(s).replace(/</g,'&lt;'),
 stTop:()=>current,stRender:()=>{html=vm.runInContext('stPINRender(stTop())',ctx);renderCount++},
 fetch:async(url,o)=>{requests.push([url,JSON.parse(o.body)]);const r=responses.shift();if(r instanceof Error)throw r;return {json:async()=>r}}});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../sim-pin.js'),'utf8'),ctx);
const run=s=>vm.runInContext(s,ctx),click=k=>run(`stPINClick(stTop(),${JSON.stringify('pin:'+k)})`);
const ready={ok:1,state:'READY',enabled:true,retries:{pin:{remaining:3,total:3},puk:{remaining:10,total:10}}};
async function digits(s){for(const n of s)await click('digit:'+n)}
(async()=>{
 current={};responses.push(ready);await run('stPINLoad(stTop())');assert.equal(current.slot,'1');assert.equal(requests.length,1);assert.match(html.replace(/<[^>]*>/g,''),/3 \/ 3/);
 await click('edit:change');await digits('1234');await click('field:new_pin');await digits('5678');await click('field:repeat');await digits('5679');await click('submit');assert.equal(requests.length,1);assert.match(current.error,/一致/);
 await click('digit:back');await digits('8');await click('submit');assert.equal(requests.length,1);responses.push({ok:1});await click('submit');assert.equal(requests[1][1].action,'change');assert.equal(requests[1][1].new_pin,'5678');assert.equal(current.edit,null);assert.equal(current.pin,null);assert.match(current.notice,/已提交/);
 responses.push({...ready,state:'SIM PUK',retries:{pin:{remaining:0},puk:{remaining:10,total:10}}});await click('refresh');await click('edit:unlock');await digits('12345678');await click('field:new_pin');await digits('1234');await click('field:repeat');await digits('1234');await click('submit');responses.push(new Error('lost'));await click('submit');assert.equal(requests.at(-1)[1].kind,'SIM PUK');assert.equal(current.pin,null);assert.match(current.error,/不要重复/);const count=requests.length;await click('submit');assert.equal(requests.length,count);
 responses.push(ready);await click('refresh');await click('edit:set');await digits('1234');await click('submit');responses.push({ok:1});await click('submit');assert.equal(requests.at(-1)[1].enabled,false);
 responses.push(ready);await click('refresh');await click('edit:change');await digits('1234');run('stPINClear()');assert.equal(current.edit,null);assert.deepEqual(Object.keys(current.fields),[]);
 responses.push({...ready,retries:{pin:{remaining:0}}});await click('slot:0');await click('edit:change');assert.equal(current.edit,null);assert.equal(current.slot,'0');
 // Lost or late replies never resurrect the departed page or its credentials.
 ctx.fetch=async()=>{current={view:'other'};return {json:async()=>ready}};const old=current;const before=renderCount;await run('stPINRequest(stTop(),"get")');assert.equal(renderCount,before+1);assert.notEqual(current,old);
 for(let i=0;i<1000;i++){current={slot:'0',pin:ready};const s=run('stPINRender(stTop())');assert.match(s,/修改 PIN/)}
 assert(!fs.readFileSync(path.join(__dirname,'../sim-pin.js'),'utf8').includes('localStorage'));
 console.log('PASS screen PIN: selection, counters, numeric input, confirmation, PUK, switches, lost/late responses, clearing, zero attempts and 1000 renders');
})().catch(e=>{console.error(e);process.exitCode=1});
