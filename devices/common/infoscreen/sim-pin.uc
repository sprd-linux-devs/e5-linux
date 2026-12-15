// Local screen bridge. Reuse the credential-safe RPC; never replay a write.
function screen_pin(b, dispatch) {
    if (type(b)!='object' || !(b.slot in ['0','1']) ||
        !(b.action in ['get','unlock','set','change']))
        return {ok:0,error:'无效的 SIM 操作'};
    let a={slot:b.slot};
    if (b.action!='get') {
        if (type(b.pin)!='string' || length(b.pin)<4 || length(b.pin)>8 || match(b.pin,/[^0-9]/))
            return {ok:0,error:'请输入 4–8 位数字 PIN，或 8 位 PUK'};
        a.pin=b.pin;
        if (b.action=='unlock') {
            if (!(b.kind in ['SIM PIN','SIM PUK']) || (b.kind=='SIM PUK' && length(b.pin)!=8))
                return {ok:0,error:'SIM 解锁类型或 PUK 无效'};
            a.kind=b.kind;
        }
        if (b.action=='set') {
            if (type(b.enabled)!='bool') return {ok:0,error:'PIN 开关无效'};
            a.enabled=b.enabled;
        }
        if (b.action=='change' || b.kind=='SIM PUK') {
            if (type(b.new_pin)!='string' || length(b.new_pin)<4 || length(b.new_pin)>8 || match(b.new_pin,/[^0-9]/))
                return {ok:0,error:'新 PIN 应为 4–8 位数字'};
            a.new_pin=b.new_pin;
        }
    }
    // bus.call() failure is ambiguous for writes. No reconnect/retry wrapper.
    return dispatch('sim_pin_'+b.action,a) ?? {ok:0,error:'响应未完成，请刷新核对状态；不要重复提交密码'};
}
