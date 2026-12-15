/* Screen-only PIN entry. No credentials in storage, URLs, toasts or logs. */
// Hoisted: the generated app performs its initial showPage before this tail.
var stPINActive=null;
function stPINText(zh,en){return lang=='zh'?zh:en;}
function stPINClear(){
    if(stPINActive){stPINActive.fields={};stPINActive.edit=null;stPINActive.confirm=false;}
    document.querySelectorAll('.sim-pin-secret').forEach(n=>n.textContent='');
}
function stPINButton(key,label,disabled=false,extra=''){
    const style=key.startsWith('digit:')?'pin-key':key=='submit'||key=='edit:unlock'?'pin-primary':'';
    return `<button type="button" class="pin-button ${style} ${extra}" data-st="pin:${esc(key)}"${disabled?' disabled':''}>${esc(label)}</button>`;
}
function stPINRender(v){
    if(stPINActive!==v){stPINClear();stPINActive=v;}
    const s=v.pin, busy=!!v.saving, words=stPINText;
    const names={'READY':words('已就绪','Ready'),'SIM PIN':words('需要 PIN','PIN required'),'SIM PUK':words('需要 PUK','PUK required')};
    const locked=['SIM PIN','SIM PUK'].includes(s?.state);
    const shield='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 4 6v5c0 5 4 8 8 10 4-2 8-5 8-10V6z"/><path d="m8.5 12 2.3 2.3 4.7-5"/></svg>';
    let html='<div class="pin-page">';
    if(!v.edit){
        html+=`<div class="pin-heading"><h3>${words('SIM 安全','SIM security')}</h3>${stPINButton('refresh',words('刷新','Refresh'),busy,'pin-refresh')}</div>`;
        html+=`<div class="pin-tabs" aria-label="SIM">${['0','1'].map(n=>stPINButton('slot:'+n,'SIM '+(+n+1),busy,v.slot===n?'is-selected':'')).join('')}</div>`;
        html+=`<section class="pin-summary ${locked?'is-locked':''}"><div class="pin-summary-head"><span class="pin-shield">${shield}</span><div><strong>SIM ${+v.slot+1}</strong><span>${words('SIM 卡保护','SIM protection')}</span></div><b class="pin-badge">${esc(names[s?.state]||s?.state||words('状态未知','Unknown'))}</b></div><div class="pin-counters">`;
        for(const kind of ['pin','puk']){
            const r=s?.retries?.[kind];
            html+=`<div><span>${kind.toUpperCase()} ${words('剩余次数','attempts left')}</span><b>${r?.remaining==null?'—':r.remaining}${r?.total==null?'':`<small> / ${r.total}</small>`}</b></div>`;
        }
        html+='</div></section>';
    }
    if(v.error)html+=`<p class="pin-message is-error" role="alert">${esc(v.error)}</p>`;
    if(v.notice)html+=`<p class="pin-message" role="status">${esc(v.notice)}</p>`;
    if(busy)return html+`<p class="pin-message">${words('正在处理，请稍候…','Working…')}</p></div>`;
    if(v.edit){
        const f=v.fields||{}, needNew=v.edit=='change'||s?.state=='SIM PUK';
        const title=v.edit=='change'?words('修改 PIN','Change PIN'):v.edit=='set'?words('验证当前 PIN','Verify PIN'):words('解锁 SIM','Unlock SIM');
        html+=`<div class="pin-entry-heading"><strong>${title}</strong><span>SIM ${+v.slot+1}</span></div>`;
        const fields=[['pin',s?.state=='SIM PUK'?'PUK':words('当前 PIN','Current PIN')],...(needNew?[['new_pin',words('新 PIN','New PIN')],['repeat',words('确认新 PIN','Repeat new PIN')]]:[])];
        html+=`<div class="pin-fields">`+fields.map(([key,label])=>`<button type="button" class="pin-field ${(v.field||'pin')==key?'is-selected':''}" data-st="pin:field:${key}"><span>${esc(label)}</span><span class="sim-pin-secret${f[key]?'':' is-empty'}">${'●'.repeat((f[key]||'').length)}</span></button>`).join('')+'</div>';
        html+=`<div class="pin-pad">${['1','2','3','4','5','6','7','8','9','clear','0','back'].map(n=>stPINButton('digit:'+n,n=='clear'?words('清空','Clear'):n=='back'?'⌫':n,false,n=='clear'||n=='back'?'pin-key-utility':'')).join('')}</div>`;
        html+=`<p class="pin-entry-note">${words('请谨慎输入，输错将扣减次数','Incorrect codes use remaining attempts')}</p><div class="pin-actions">`+stPINButton('cancel',words('取消','Cancel'))+stPINButton('submit',v.confirm?words('确认提交','Confirm'):words('继续','Continue'))+'</div>';
    }else if(s?.ok){
        if(locked){
            html+=`<p class="pin-entry-note">${words('解锁后即可使用这张 SIM 卡','Unlock to use this SIM')}</p>`+stPINButton('edit:unlock',words('解锁 SIM','Unlock SIM'),s.retries?.[s.state=='SIM PUK'?'puk':'pin']?.remaining===0,'pin-wide');
        }
        if(s.state=='READY'){
            html+=`<div class="pin-setting"><span>${words('PIN 验证','PIN verification')}</span><b>${s.enabled==null?words('未知','Unknown'):s.enabled?words('已开启','On'):words('已关闭','Off')}</b></div><div class="pin-actions">`;
            if(s.enabled!=null)html+=stPINButton('edit:set',s.enabled?words('关闭验证','Disable PIN'):words('开启验证','Enable PIN'),s.retries?.pin?.remaining===0);
            html+=stPINButton('edit:change',words('修改 PIN','Change PIN'),s.retries?.pin?.remaining===0)+'</div>';
        }
    }
    return html+'</div>';
}
async function stPINRequest(v,action,args={}){
    if(v.saving)return;
    const slot=v.slot;v.saving=true;v.error=null;stRender();
    let r;
    try{r=await fetch('/api/sim-pin',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,slot,...args})}).then(r=>r.json());}
    catch(_){r={ok:0,error:stPINText('响应未完成，请刷新核对；不要重复提交密码','Response lost. Refresh before trying again.')};}
    finally{v.saving=false;}
    if(stTop()!==v||page!==P.settings||blank||v.slot!==slot)return;
    if(action=='get')v.pin=r?.ok?r:null;
    else {stPINClear();v.pin=null;}
    if(!r?.ok)v.error=r?.error||stPINText('操作失败，请刷新状态','Failed. Refresh status.');
    else if(action!='get')v.notice=stPINText('操作已提交，请刷新核对状态','Submitted. Refresh to verify.');
    stRender();return r;
}
async function stPINLoad(v){v.slot=String(v.slot??last?.modem?.sim_card??0);if(!['0','1'].includes(v.slot))v.slot='0';return stPINRequest(v,'get');}
async function stPINClick(v,key){
    if(v.saving)return;
    const [,action,arg]=key.split(':');
    if(action=='slot'&&['0','1'].includes(arg)){stPINClear();v.slot=arg;v.pin=null;v.notice=null;await stPINLoad(v);return;}
    if(action=='refresh'){stPINClear();v.notice=null;await stPINLoad(v);return;}
    if(action=='cancel'){stPINClear();stRender();return;}
    if(action=='edit'&&v.pin?.ok){
        const s=v.pin;
        if(arg=='unlock'&&!['SIM PIN','SIM PUK'].includes(s.state)||['set','change'].includes(arg)&&s.state!='READY'||arg=='set'&&s.enabled==null)return;
        if(!['unlock','set','change'].includes(arg))return;
        if(s.retries?.[s.state=='SIM PUK'?'puk':'pin']?.remaining===0)return;
        v.edit=arg;v.fields={};v.field='pin';v.confirm=false;stRender();return;
    }
    if(!v.edit)return;
    if(action=='field'&&['pin','new_pin','repeat'].includes(arg)){v.field=arg;v.confirm=false;}
    if(action=='digit'){
        const f=v.fields||(v.fields={}), k=v.field||'pin', value=f[k]||'';
        if(arg=='back')f[k]=value.slice(0,-1);else if(arg=='clear')f[k]='';else if(/^[0-9]$/.test(arg)&&value.length<8)f[k]=value+arg;
        v.confirm=false;
    }
    if(action=='submit'){
        const f=v.fields||{}, puk=v.pin?.state=='SIM PUK', needNew=puk||v.edit=='change';
        if(!(puk?/^[0-9]{8}$/:/^[0-9]{4,8}$/).test(f.pin||'')||needNew&&(!/^[0-9]{4,8}$/.test(f.new_pin||'')||f.new_pin!==f.repeat)){
            v.error=stPINText('请检查位数，新 PIN 两次输入须一致','Check code length and matching new PINs');v.confirm=false;stRender();return;
        }
        if(!v.confirm){v.confirm=true;v.error=null;stRender();return;}
        const args={pin:f.pin};if(needNew)args.new_pin=f.new_pin;
        if(v.edit=='unlock')args.kind=v.pin.state;if(v.edit=='set')args.enabled=!v.pin.enabled;
        const action=v.edit;stPINClear();await stPINRequest(v,action,args);return;
    }
    stRender();
}

// Observe the existing SIM snapshot. No extra AT queries or polling timer.
var stPINNotices={};
function stPINNoticeSync(data){
    stPINNotices??={};
    const rows=data?.sims||[];
    for(const s of rows){
        if(![0,1].includes(s.slot)||s.stale||s.error)continue;
        if(s.present===false||(s.present===true&&s.registration!='locked'&&s.registration!='unknown'))delete stPINNotices[s.slot];
        else if(stPINNotices[s.slot]&&stPINNotices[s.slot]!==s.pin)delete stPINNotices[s.slot];
    }
    const target=rows.find(s=>[0,1].includes(s.slot)&&!s.stale&&!s.error&&s.registration=='locked'&&['SIM PIN','SIM PUK'].includes(s.pin)&&stPINNotices[s.slot]!==s.pin);
    let modal=document.getElementById('screen-pin-notice');
    if(!target||page!==P.overview||blank||T551M.isLocked()||appOpen){modal?.remove();return;}
    const key=target.slot+':'+target.pin;
    if(modal?.dataset.key===key)return;
    modal?.remove();modal=document.createElement('section');modal.id='screen-pin-notice';modal.dataset.key=key;
    modal.setAttribute('role','dialog');modal.setAttribute('aria-modal','true');modal.setAttribute('aria-labelledby','screen-pin-notice-title');
    const card=document.createElement('div');card.className='card';
    const title=document.createElement('h3');title.id='screen-pin-notice-title';title.textContent=stPINText('SIM 需要解锁','SIM locked');
    const detail=document.createElement('p');
    detail.textContent=stPINText(`SIM ${target.slot+1} 需要输入 ${target.pin=='SIM PUK'?'PUK':'PIN'}，解锁后才能使用。`,`SIM ${target.slot+1} requires ${target.pin=='SIM PUK'?'PUK':'PIN'} before it can be used.`);
    const actions=document.createElement('div');actions.className='pin-actions';
    for(const go of [true,false]){
        const button=document.createElement('button');button.className='btn';button.type='button';
        button.textContent=go?stPINText('去解锁','Unlock'):stPINText('关闭','Close');
        button.onclick=()=>{
            const current=last?.sims?.find(s=>s.slot===target.slot);
            modal.remove();
            if(!current||current.stale||current.error||current.registration!='locked'||current.pin!==target.pin){stPINNoticeSync(last);return;}
            stPINNotices[target.slot]=target.pin;
            if(!go)return;
            stPINClear();
            const v={view:'pin',slot:String(target.slot),cat:{id:'sim_pin',label:stPINText('SIM PIN 管理','SIM PIN management')}};
            st=[{view:'menu'},v];showPage(P.settings);stRender();stPINLoad(v);
        };
        actions.append(button);
    }
    card.append(title,detail,actions);modal.append(card);document.body.append(modal);
    actions.querySelector('button')?.focus();
}
