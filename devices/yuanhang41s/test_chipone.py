#!/usr/bin/env python3
"""Run real Chipone lifecycle callbacks and shared panel/PM state in native C."""
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    source = (HERE / 'chipone/cts_driver.c').read_text()
    functions = source[source.index('static int cts_restore('):source.index('static int cts_driver_probe(')]
    header = (HERE.parent / 'common/sprd-touch-display.h').read_text()
    header = '\n'.join(line for line in header.splitlines() if not line.startswith('#include'))
    selector = (HERE / 'touch-panel.h').read_text().replace('#include <linux/string.h>', '')
    harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
struct mutex { pthread_mutex_t value; };
static void mutex_init(struct mutex *m) { assert(!pthread_mutex_init(&m->value,NULL)); }
static void mutex_lock(struct mutex *m) { assert(!pthread_mutex_lock(&m->value)); }
static void mutex_unlock(struct mutex *m) { assert(!pthread_mutex_unlock(&m->value)); }
struct notifier_block { int (*notifier_call)(struct notifier_block *,unsigned long,void *); };
static bool panel=true;
static int notifier_from_errno(int ret) { return ret; }
static int sprd_touch_panel_register(struct notifier_block *nb) { (void)nb;return 0; }
static void sprd_touch_panel_unregister(struct notifier_block *nb) { (void)nb; }
static bool sprd_touch_panel_active(void) { return panel; }
static char *strnstr(const char *s,const char *needle,size_t length) {
 size_t n=strlen(needle); for(size_t i=0;i+n<=length;i++)
  if(!memcmp(s+i,needle,n))return (char *)s+i;
 return NULL;
}
struct cts_device;
struct cts_platform_data { struct cts_device *cts_dev; };
struct cts_device { struct { bool suspended; } rtdata; bool enabled; struct mutex lock; };
struct chipone_ts_data { struct cts_device cts_dev; };
struct cts_firmware { int valid; };
struct input_dev { struct cts_platform_data *data; };
static void *input_get_drvdata(struct input_dev *input) { return input->data; }
static int downloads, error, ram;
static void cts_lock_device(struct cts_device *dev) { mutex_lock(&dev->lock); }
static void cts_unlock_device(struct cts_device *dev) { mutex_unlock(&dev->lock); }
static int cts_update_firmware(struct cts_device *dev,const struct cts_firmware *fw,bool flash) {
 assert(!flash&&!dev->enabled&&fw&&fw->valid); downloads++;
 if(error==1)return -EIO;
 ram=1;return 0;
}
static int cts_start_device(struct cts_device *dev) {
 assert(ram);if(error==2)return -EIO;dev->enabled=true;return 0;
}
static int cts_stop_device(struct cts_device *dev) { dev->enabled=false;return 0; }
static int cts_suspend_device(struct cts_device *dev) {
 assert(!dev->enabled);dev->rtdata.suspended=true;return 0;
}
'''
    body = r'''
static struct cts_runtime runtime;
static struct cts_platform_data pdata={.cts_dev=&runtime.ts.cts_dev};
static struct input_dev input={.data=&pdata};
static void *panel_thread(void *unused) {
 (void)unused;for(int i=0;i<1000;i++) {
  assert(!sprd_touch_display_change(&runtime.display,false,false));
  assert(!sprd_touch_display_change(&runtime.display,false,true));
 }return NULL;
}
static void *pm_thread(void *unused) {
 (void)unused;for(int i=0;i<1000;i++) {
  assert(!sprd_touch_display_change(&runtime.display,true,true));
  assert(!sprd_touch_display_change(&runtime.display,true,false));
 }return NULL;
}
int main(void) {
 const struct cts_firmware firmware={.valid=1};runtime.firmware=&firmware;
 mutex_init(&runtime.ts.cts_dev.lock);
 assert(!sprd_touch_display_register(&runtime.display,&runtime,cts_set_active));
 // Round 1: same DT compatibles, actual LK label; no cross-vendor fallback.
 assert(yh41s_touch_panel(NULL)==YH41S_UNKNOWN);
 assert(yh41s_touch_panel("lcd_name=lcd_huaying_sitronix_st7123_mipi_hdplus")==YH41S_SITRONIX);
 assert(yh41s_touch_panel("x=1 lcd_name=lcd_chipone_icnl9911c2_tongxingda_mipi_hdplus y=2")==YH41S_TONGXINGDA);
 assert(yh41s_touch_panel("lcd_name=lcd_chipone_icnl9911c2_easyquick_mipi_hdplus")==YH41S_EASYQUICK);
 assert(yh41s_touch_panel("lcd_name=unknown other=chipone_easyquick")==YH41S_UNKNOWN);
 assert(yh41s_touch_panel("lcd_name=lcd_chipone_unknown")==YH41S_OTHER_CHIPONE);
 // Round 2: open after panel power-up must synchronously restore SRAM.
 assert(!cts_input_open(&input)&&runtime.ts.cts_dev.enabled&&downloads==1);
 for(int i=0;i<100;i++) {
  assert(!sprd_touch_display_change(&runtime.display,false,false));ram=0;
  assert(!runtime.ts.cts_dev.enabled);
  assert(!sprd_touch_display_change(&runtime.display,false,true));
  assert(runtime.ts.cts_dev.enabled&&ram);
 }
 // Round 3: independent system/display owners, either resume order.
 assert(!sprd_touch_display_change(&runtime.display,true,true));
 assert(!sprd_touch_display_change(&runtime.display,false,false));
 int before=downloads;
 assert(!sprd_touch_display_change(&runtime.display,true,false)&&downloads==before);
 assert(!sprd_touch_display_change(&runtime.display,false,true)&&downloads==before+1);
 // Round 4: firmware/start failures keep input off; next request retries.
 for(error=1;error<=2;error++) {
  assert(!sprd_touch_display_change(&runtime.display,false,false));
  assert(sprd_touch_display_change(&runtime.display,false,true)==-EIO);
  assert(!runtime.ts.cts_dev.enabled&&!runtime.display.active);
  int saved=error;error=0;
  assert(!sprd_touch_display_change(&runtime.display,false,true));error=saved;
 }error=0;
 cts_input_close(&input);error=1;
 assert(cts_input_open(&input)==-EIO&&!runtime.opened&&!runtime.ts.cts_dev.enabled);
 error=0;assert(!cts_input_open(&input));
 // Round 5: user-disabled input stays disabled across panel and system PM.
 cts_input_close(&input);before=downloads;
 assert(!sprd_touch_display_change(&runtime.display,false,false));
 assert(!sprd_touch_display_change(&runtime.display,true,true));
 assert(!sprd_touch_display_change(&runtime.display,false,true));
 assert(!sprd_touch_display_change(&runtime.display,true,false));
 assert(downloads==before&&!runtime.ts.cts_dev.enabled);
 assert(!cts_input_open(&input));
 // Round 6: concurrent native events serialize; no IRQ with absent RAM.
 pthread_t a,b;assert(!pthread_create(&a,NULL,panel_thread,NULL));
 assert(!pthread_create(&b,NULL,pm_thread,NULL));
 assert(!pthread_join(a,NULL)&&!pthread_join(b,NULL));
 assert(runtime.ts.cts_dev.enabled);
 cts_input_close(&input);sprd_touch_display_unregister(&runtime.display);
 assert(!runtime.ts.cts_dev.enabled&&!runtime.opened);
 puts("Chipone: six native regression rounds passed (100 RAM cycles; 2000 concurrent PM/panel cycles)");
}
'''
    struct = source[source.index('struct cts_runtime {'):source.index('static int cts_restore(')]
    with tempfile.TemporaryDirectory() as directory:
        c = Path(directory) / 'chipone.c'
        exe = c.with_suffix('')
        c.write_text(harness + header + selector + struct + functions + body)
        subprocess.run(['cc', '-pthread', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', str(c), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main()
