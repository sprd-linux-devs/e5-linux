#!/usr/bin/env python3
"""Execute the shipped native touch arbiter, including real threaded dispatch."""
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
HEADER = '\n'.join(line for line in (HERE / 'sprd-touch-display.h').read_text().splitlines()
                   if not line.startswith('#include'))
PRELUDE = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <pthread.h>
#include <stdatomic.h>
#include <time.h>
struct mutex { pthread_mutex_t native; };
#define mutex_init(m) assert(!pthread_mutex_init(&(m)->native, NULL))
#define mutex_lock(m) assert(!pthread_mutex_lock(&(m)->native))
#define mutex_unlock(m) assert(!pthread_mutex_unlock(&(m)->native))
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-offsetof(type,member)))
struct notifier_block { int (*notifier_call)(struct notifier_block *, unsigned long, void *); };
static struct notifier_block *registered;
static pthread_rwlock_t chain = PTHREAD_RWLOCK_INITIALIZER;
static bool panel_on=true;
static int register_error;
static int notifier_from_errno(int error) { return error; }
static int sprd_touch_panel_register(struct notifier_block *nb) {
 if(register_error)return register_error;
 pthread_rwlock_wrlock(&chain);assert(!registered);registered=nb;pthread_rwlock_unlock(&chain);return 0;
}
static void sprd_touch_panel_unregister(struct notifier_block *nb) {
 pthread_rwlock_wrlock(&chain);assert(registered==nb);registered=NULL;pthread_rwlock_unlock(&chain);
}
static bool sprd_touch_panel_active(void) { return panel_on; }
static int dispatch(bool on) {
 int ret=0;pthread_rwlock_rdlock(&chain);
 if(registered)ret=registered->notifier_call(registered,on,NULL);
 pthread_rwlock_unlock(&chain);return ret;
}
'''
TESTS = r'''
struct chip { bool awake, inhibited; int on,off,error; };
static int set_active(void *data, bool on) {
 struct chip *chip=data;
 assert(chip->awake!=on);
 if(chip->error)return chip->error;
 chip->awake=on;
 if(on)chip->on++;else chip->off++;
 return 0;
}
static void dispose(struct sprd_touch_display *p) {
 sprd_touch_display_unregister(p);assert(!registered);
 assert(!pthread_mutex_destroy(&p->lock.native));
}
struct task { struct sprd_touch_display *p; bool system; };
static void *worker(void *data) {
 struct task *task=data;
 for(int i=0;i<2000;i++) {
  if(task->system)assert(!sprd_touch_display_change(task->p,true,i%2));
  else assert(!dispatch(i%2));
 }
 return NULL;
}
int main(void) {
 struct chip chip={.awake=true};struct sprd_touch_display p={0};
 assert(!sprd_touch_display_register(&p,&chip,set_active));
 assert(!chip.on&&!chip.off);
 // Round 1: duplicate real panel notifications, and preserve user inhibit.
 chip.inhibited=true;
 for(int i=0;i<100;i++) {
  assert(!dispatch(false));assert(!dispatch(false));assert(!chip.awake);
  assert(!dispatch(true));assert(!dispatch(true));assert(chip.awake&&chip.inhibited);
 }
 assert(chip.on==100&&chip.off==100);
 puts("Round 1: 100 native notifier cycles, duplicate suppression and user touch preference");
 // Round 2: neither owner may resume while the other still requests sleep.
 for(int i=0;i<100;i++) {
  assert(!dispatch(false));assert(!sprd_touch_display_change(&p,true,true));
  assert(!dispatch(true));assert(!chip.awake);
  assert(!sprd_touch_display_change(&p,true,false));assert(chip.awake);
  assert(!sprd_touch_display_change(&p,true,true));assert(!dispatch(false));
  assert(!sprd_touch_display_change(&p,true,false));assert(!chip.awake);
  assert(!dispatch(true));assert(chip.awake);
 }
 assert(chip.on==300&&chip.off==300);
 puts("Round 2: both system/display PM nesting orders, IRQ/supply transition balance");
 // Round 3: chip failures do not advance the hardware state; next event retries.
 chip.error=-EIO;assert(dispatch(false)==-EIO&&chip.awake&&p.active);
 chip.error=0;assert(!dispatch(false)&&!chip.awake&&!p.active);
 chip.error=-ETIMEDOUT;assert(dispatch(true)==-ETIMEDOUT&&!chip.awake&&!p.active);
 chip.error=0;assert(!dispatch(true)&&chip.awake&&p.active);
 puts("Round 3: failed sleep/wake, error propagation and retry without a timer");
 // Round 4: competing panel/system events execute transitions serially.
 pthread_t threads[6];struct task tasks[6];
 for(int i=0;i<6;i++) { tasks[i]=(struct task){&p,!!(i%2)};
  assert(!pthread_create(&threads[i],NULL,worker,&tasks[i])); }
 for(int i=0;i<6;i++)assert(!pthread_join(threads[i],NULL));
 assert(!sprd_touch_display_change(&p,true,false));assert(!dispatch(true));
 assert(chip.awake&&chip.on==chip.off&&chip.inhibited);
 assert(!dispatch(false));dispose(&p);
 assert(chip.awake&&chip.on==chip.off); // native devm teardown gets probe-time balance
 puts("Round 4: 12000 concurrent events, balanced removal while display is off");
 // Round 5: late probe under an off panel, registration fault, no stale notifier.
 panel_on=false;chip=(struct chip){.awake=true};p=(struct sprd_touch_display){0};
 assert(!sprd_touch_display_register(&p,&chip,set_active));assert(!chip.awake&&chip.off==1);
 dispose(&p);assert(chip.awake&&chip.on==1);
 register_error=-ENOMEM;p=(struct sprd_touch_display){0};
 assert(sprd_touch_display_register(&p,&chip,set_active)==-ENOMEM&&!registered);
 assert(!pthread_mutex_destroy(&p.lock.native));
 register_error=0;chip.error=-EIO;p=(struct sprd_touch_display){0};
 assert(sprd_touch_display_register(&p,&chip,set_active)==-EIO&&!registered);
 assert(chip.awake);assert(!pthread_mutex_destroy(&p.lock.native));
 puts("Round 5: off-panel probe, failed registration/initial sleep and teardown restoration");
 // Round 6: sustained event execution remains synchronous and balanced.
 panel_on=true;chip=(struct chip){.awake=true};p=(struct sprd_touch_display){0};
 assert(!sprd_touch_display_register(&p,&chip,set_active));
 for(int i=0;i<100000;i++) { assert(!dispatch(false));assert(!dispatch(true)); }
 dispose(&p);assert(chip.on==100000&&chip.off==100000&&chip.awake);
 puts("Round 6: 100000 complete sleep/wake cycles, no independent worker or polling");
 return 0;
}
'''


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='touch-display-') as directory:
        source = Path(directory) / 'test.c'
        binary = source.with_suffix('')
        source.write_text(PRELUDE + HEADER + TESTS)
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-pthread', str(source), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True, timeout=60)
