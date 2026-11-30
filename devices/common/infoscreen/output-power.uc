#!/usr/bin/ucode
// Event-triggered policy; the native helper only transports the Wayland RPC.
import { readfile } from 'fs';
import { cursor } from 'uci';

let action = ARGV[0];
if (action != 'on' && action != 'off' && action != 'session') exit(2);
const runtime = '/tmp/run/e5-infoscreen';
if (action == 'session') {
    // Cage has acquired the output, but its primary client has not exec'd yet.
    // Restore the saved light level before publishing the control socket. The
    // nested backlight helper then cannot wait on a Wayland RPC before exec.
    if (trim(readfile(runtime + '/display') ?? '')) exit(1);
    let saved = cursor().get('e5-infoscreen', 'main', 'brightness') ?? '120';
    if (!match(saved, /^[0-9]+$/)) exit(2);
    let level = min(255, int(saved));
    exit(system(`/usr/libexec/t551m-screen-power set ${level}`, 4000) == 0 ? 0 : 1);
}
// Session brightness restoration applies to every panel, including backlight-
// only boards. Only the on/off DRM RPC requires this hardware capability.
let enabled = cursor().get('e5-infoscreen', 'main', 'drm_output_power');
if (enabled == '0') exit(0);
// Complete firmware enables output sleep by default on every screen profile.
// Keep explicit user opt-out and discover support from the running driver.
// A screen-only update can reach an older kernel. Ask the running driver for
// complete reset/clock readiness; never infer it from a firmware/ABI hash.
if (trim(readfile('/sys/class/display/dispc0/device/output_power_ready') ?? '') != '1') exit(0);
let display = trim(readfile(runtime + '/display') ?? '');
if (!display) exit(0); // no compositor session, including early boot
if (!match(display, /^wayland-[A-Za-z0-9_.-]+$/)) {
    warn('Invalid info-screen compositor socket\n');
    exit(1);
}
let result = system(`XDG_RUNTIME_DIR=${runtime} WAYLAND_DISPLAY=${display} /usr/libexec/e5-screen-output ${action}`, 4000);
// Older compositors/no internal output keep their existing backlight behavior.
if (result == 0 || result == 3) exit(0);
warn('Info-screen display output could not be ' + (action == 'on' ? 'enabled' : 'disabled') + '\n');
exit(1);
