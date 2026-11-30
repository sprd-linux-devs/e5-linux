// Execute the real ucode policy with mocked file/command I/O; no hardware.
import { readfile } from 'fs';
let source = readfile(ARGV[0]);
source = substr(source, index(source, 'let action ='));
let policy = loadstring('return function(ARGV, readfile, system, exit, warn, cursor) { ' + source + ' };', {raw_mode:true})();
function check(ok, why) { if (!ok) die(why); }
function run(action, socket, result, enabled, profile, ready, brightness) {
    let calls = [], code = null;
    try {
        policy([action], path => path == '/etc/e5/device-profile' ? profile :
               path == '/sys/class/display/dispc0/device/output_power_ready' ? (ready ?? '1') : socket,
               (command, timeout) => { push(calls, {command, timeout}); return result; },
               value => die('EXIT:' + value), text => {},
               () => ({get: (config, section, key) => key == 'brightness' ? brightness : enabled}));
    } catch (e) { code = int(match(e.message, /EXIT:([0-9]+)/)?.[1]); }
    return {calls, code};
}
for (let action in ['on','off']) {
    for (let result in [0,3,1,-14,-1,127]) {
        let r = run(action, 'wayland-12\n', result, '1');
        check(r.code == (result == 0 || result == 3 ? 0 : 1), 'Incorrect command failure propagation');
        check(length(r.calls) == 1 && r.calls[0].timeout == 4000, 'Control must be a bounded one-shot');
        check(r.calls[0].command == 'XDG_RUNTIME_DIR=/tmp/run/e5-infoscreen WAYLAND_DISPLAY=wayland-12 /usr/libexec/e5-screen-output ' + action, 'Wrong session/action');
    }
}
for (let socket in [null, '', ' \n']) {
    let r = run('off', socket, 1, '1');
    check(r.code == 0 && !length(r.calls), 'Early boot/service-off must not call missing compositor');
}
for (let socket in ['../wayland-0','wayland-0;reboot','wayland-0\nreboot','/tmp/wayland-0']) {
    let r = run('on', socket, 0, '1');
    check(r.code == 1 && !length(r.calls), 'Invalid session reached command execution');
}
let r = run('on;reboot', 'wayland-0', 0, '1');
check(r.code == 2 && !length(r.calls), 'Invalid action executed');
for (let profile in ['e5', 't551m', 'm8', 't512n', 'yuanhang41s', 'k1', 'lym10k', 'changxing60', 'y60', null]) {
    for (let action in ['off', 'on']) {
        for (let enabled in [null, '0', '1']) {
            for (let ready in ['', '0', 'garbage', '1']) {
                let r = run(action, 'wayland-0', 0, enabled, profile, ready);
                let expected = enabled != '0' && ready == '1';
                check(r.code == 0 && length(r.calls) == (expected ? 1 : 0),
                      'Default output sleep, explicit opt-out or old-kernel compatibility differs by profile');
            }
        }
    }
}
for (let brightness in ['120', '55', '0', '999']) {
    let r = run('session', '', 0, null, 'yuanhang41s', '1', brightness);
    check(r.code == 0 && length(r.calls) == 1, 'New session did not restore saved brightness');
    check(r.calls[0].command == '/usr/libexec/t551m-screen-power set ' + min(255, int(brightness)),
          'Pre-exec handoff must only set backlight; no Wayland RPC');
}
for (let profile in ['e5','t551m','m8','t512n','yuanhang41s','k1','lym10k','changxing60','y60']) {
    for (let enabled in [null, '0', '1']) {
        for (let ready in ['', '0', '1']) {
            let r = run('session', '', 0, enabled, profile, ready, '55');
            check(r.code == 0 && length(r.calls) == 1 &&
                  r.calls[0].command == '/usr/libexec/t551m-screen-power set 55',
                  'Session brightness must survive old kernels/DRM opt-out on every panel');
        }
    }
}
let stale = run('session', 'wayland-0', 0, null, 'yuanhang41s', '1', '120');
check(stale.code == 1 && !length(stale.calls), 'Session restoration must precede socket publication');
let invalid = run('session', '', 0, null, 'yuanhang41s', '1', '120;reboot');
check(invalid.code == 2 && !length(invalid.calls), 'Invalid brightness reached execution');
print('PASS: ucode session selection, early boot, bounded RPC, failure/unsupported propagation and invalid input\n');
