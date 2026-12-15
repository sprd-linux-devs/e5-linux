import * as fs from 'fs';
let src=fs.readfile('/repo/devices/common/infoscreen/sim-pin.uc');
let bridge=loadstring(src+'\nreturn screen_pin;',{raw_mode:true})();
let calls=[];
function dispatch(method,a){push(calls,{method,a});return {ok:1};}
function check(b,ok){let before=length(calls),r=bridge(b,dispatch);if(!!r.ok!=ok || (length(calls)>before)!=ok)die('dispatch mismatch\n');}
for(let slot in ['0','1']){
 check({slot,action:'get'},true);
 check({slot,action:'unlock',kind:'SIM PIN',pin:'1234'},true);
 check({slot,action:'unlock',kind:'SIM PUK',pin:'12345678',new_pin:'4321'},true);
 check({slot,action:'set',pin:'1234',enabled:false},true);
 check({slot,action:'change',pin:'1234',new_pin:'4321'},true);
 for(let pin in ['',null,'１２３４','123\n','1234;AT','123456789'])check({slot,action:'set',pin,enabled:true},false);
 check({slot,action:'unlock',pin:'1234',kind:'SIM PUK',new_pin:'4321'},false);
 check({slot,action:'set',pin:'1234',enabled:'false'},false);
}
check({slot:'2',action:'get'},false);check({slot:'0',action:'at'},false);
let n=0,r=bridge({slot:'0',action:'change',pin:'1234',new_pin:'4321'},()=>{n++;return null;});
if(n!=1||r.ok)die('write replayed\n');
print('PASS screen bridge: fixed methods, both slots, validation, no replay\n');
