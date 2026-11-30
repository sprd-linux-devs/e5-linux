#!/usr/bin/env python3
"""Run current DRM panel wrappers through the vendor's boot handoff and cycles."""
import argparse
from pathlib import Path
import subprocess
import tempfile


def function(source, name):
    start = source.index('void ' + name + '(')
    brace = source.index('{', start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    kernel = parser.parse_args().kernel
    source = (kernel/'drivers/gpu/drm/drm_panel.c').read_text()
    panel = (kernel/'drivers/unisoc_platform/sprd_disp/sprd_dsi_panel.c').read_text()
    start = panel.index('\t/* Linux DRM tracks the same live LK handoff')
    end = panel.index('\tpanel->enabled = true;', start)
    handoff = panel[start:end]
    wrappers = '\n'.join(function(source, 'drm_panel_' + name)
                         for name in ('prepare', 'enable', 'disable', 'unprepare'))
    prelude = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
struct drm_panel;
struct funcs { int (*prepare)(struct drm_panel *), (*enable)(struct drm_panel *),
 (*disable)(struct drm_panel *), (*unprepare)(struct drm_panel *); };
struct follower_funcs { int (*panel_prepared)(void *), (*panel_enabled)(void *),
 (*panel_disabling)(void *), (*panel_unpreparing)(void *); };
struct drm_panel_follower { struct follower_funcs *funcs; };
struct drm_panel { bool prepared,enabled; int follower_lock,followers; void *dev,*backlight; struct funcs *funcs; };
static int warnings, prepares, enables, disables, unprepares, refs, supply_error;
static bool esd=true, supply=true, lit=true;
static int regulator_enable(void *p) { (void)p;if(supply_error)return supply_error;refs++;supply=true;return 0; }
static int regulator_disable(void *p) { (void)p;assert(refs==1);refs--;supply=false;return 0; }
#define dev_warn(...) (warnings++)
#define dev_info(...) ((void)0)
#define DRM_DEV_INFO(...) ((void)0)
#define mutex_lock(p) ((void)(p))
#define mutex_unlock(p) ((void)(p))
#define list_for_each_entry(pos,head,member) for(pos=NULL;pos;)
static int backlight_enable(void *p) { (void)p;return 0; }
static int backlight_disable(void *p) { (void)p;return 0; }
static int prepare(struct drm_panel *p) { assert(!supply);regulator_enable(p);prepares++;return 0; }
static int enable(struct drm_panel *p) { (void)p;assert(supply&&!lit);lit=esd=true;enables++;return 0; }
static int disable(struct drm_panel *p) { (void)p;assert(supply&&lit&&esd);lit=esd=false;disables++;return 0; }
static int unprepare(struct drm_panel *p) { assert(!esd&&!lit&&supply);regulator_disable(p);unprepares++;return 0; }
'''
    body = r'''
struct vendor_panel { struct drm_panel base; void *supply; };
static int adopt(struct vendor_panel *panel) {
 int ret;
 HANDOFF
 return 0;
}
int main(void) {
 struct funcs callbacks={prepare,enable,disable,unprepare};
 struct vendor_panel vendor={.base={.funcs=&callbacks}};
 struct vendor_panel *panel=&vendor;
 // Bootloader already prepared/lit the panel; adopting it must not toggle it.
 supply_error=-5;assert(adopt(panel)==-5);
 assert(!refs&&!panel->base.prepared&&!panel->base.enabled);
 supply_error=0;assert(adopt(panel)==0);assert(refs==1);
 assert(panel->base.prepared && panel->base.enabled);
 assert(!prepares&&!enables&&!disables&&!unprepares);
 for(int i=0;i<100;i++) {
  drm_panel_disable(&panel->base);drm_panel_unprepare(&panel->base);
  assert(!esd&&!supply&&!lit&&!panel->base.enabled&&!panel->base.prepared);
  drm_panel_prepare(&panel->base);drm_panel_enable(&panel->base);
  assert(esd&&supply&&lit&&panel->base.enabled&&panel->base.prepared);
 }
 assert(!warnings&&prepares==100&&enables==100&&disables==100&&unprepares==100);
 // Ordinary cold initialization still takes the real prepare/enable path.
 drm_panel_disable(&panel->base);drm_panel_unprepare(&panel->base);
 drm_panel_prepare(&panel->base);drm_panel_enable(&panel->base);
 assert(!warnings&&prepares==101&&enables==101);
 return 0;
}
'''.replace('HANDOFF', handoff)
    with tempfile.TemporaryDirectory() as directory:
        c = Path(directory)/'handoff.c'
        exe = c.with_suffix('')
        c.write_text(prelude + wrappers + body)
        subprocess.run(['cc','-Wall','-Wextra','-Werror',str(c),'-o',str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
    print('Actual DRM panel wrappers: boot handoff, ESD shutdown, 100 resume cycles and cold initialization passed')


if __name__ == '__main__':
    main()
