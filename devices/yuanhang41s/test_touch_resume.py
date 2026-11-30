#!/usr/bin/env python3
"""Execute the real ST7123 input/PM callbacks with failing SPI and lost RAM."""
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    source = (HERE / 'st7123.c').read_text()
    callbacks = source[source.index('static int st_open('):source.index('static void st_release_firmware(')]
    callbacks += source[source.index('static int st_suspend('):source.index('static DEFINE_SIMPLE_DEV_PM_OPS')]
    harness = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <errno.h>
typedef unsigned char u8;
#define BIT(n) (1u << (n))
#define dev_err(...) ((void)0)
struct st7123;
struct device { struct st7123 *data; };
struct input_dev { struct st7123 *data; };
struct spi_device { struct device dev; int irq; };
struct st7123 {
 struct spi_device *spi; struct input_dev *input;
 int lock; bool running, resume_running;
};
static bool ram, irq_enabled;
static int downloads, error_stage, operations;
static u8 control;
static void mutex_lock(int *lock) { assert(!*lock); *lock=1; }
static void mutex_unlock(int *lock) { assert(*lock); *lock=0; }
static struct st7123 *input_get_drvdata(struct input_dev *i) { return i->data; }
static struct st7123 *dev_get_drvdata(struct device *d) { return d->data; }
static void enable_irq(int irq) { assert(irq==59&&!irq_enabled&&ram&&!(control&2)); irq_enabled=true; }
static void disable_irq(int irq) { assert(irq==59&&irq_enabled); irq_enabled=false; }
static int st_download(struct st7123 *ts) {
 assert(ts->lock&&!irq_enabled); downloads++; operations=1;
 if (error_stage==1) return -EIO;
 ram=true; control=0xa2; return 0;
}
static int st_reg(struct st7123 *ts,int reg,u8 *data,int len,bool read) {
 assert(ts->lock&&reg==2&&len==1);
 if (read) {
  if (!ts->running) assert(operations==1&&ram);
  operations=2;
  if (error_stage==2) return -EIO;
  *data=control;
 } else {
  assert(operations==2); operations=3;
  if (error_stage==3) return -EIO;
  assert((*data&~2)==(control&~2)); control=*data;
 }
 return 0;
}
'''
    tests = r'''
int main(void) {
 struct spi_device spi={.irq=59}; struct input_dev input;
 struct st7123 ts={.spi=&spi,.input=&input}; input.data=&ts; spi.dev.data=&ts;
 // Round 1: first consumer opens after panel prepare destroyed probe RAM.
 assert(st_open(&input)==0&&ts.running&&irq_enabled&&downloads==1);
 // Round 2: display inhibit/rail-off/prepare/uninhibit, without system PM.
 for(int i=0;i<100;i++) {
  st_close(&input); assert(!ts.running&&!irq_enabled&&(control&2));
  ram=false; assert(st_open(&input)==0&&ram&&irq_enabled);
 }
 // Round 3: failed firmware restore must leave IRQ off, then allow retry.
 st_close(&input); ram=false; error_stage=1;
 assert(st_open(&input)==-EIO&&!ts.running&&!irq_enabled);
 error_stage=0; assert(st_open(&input)==0);
 // Round 4: control read/write failures must never expose half-awake input.
 for(int i=2;i<=3;i++) {
  st_close(&input); error_stage=i;
  assert(st_open(&input)==-EIO&&!ts.running&&!irq_enabled);
  error_stage=0; assert(st_open(&input)==0);
 }
 // Round 5: native suspend/resume restores only once and balances the IRQ.
 int before=downloads;
 assert(st_suspend(&spi.dev)==0&&!ts.running&&!irq_enabled);
 ram=false; assert(st_resume(&spi.dev)==0&&ts.running&&downloads==before+1);
 // Round 6: user-disabled input stays off across PM; reopen restores RAM.
 st_close(&input); before=downloads;
 assert(st_suspend(&spi.dev)==0); ram=false;
 assert(st_resume(&spi.dev)==0&&!ts.running&&!irq_enabled&&downloads==before);
 st_close(&input); assert(!irq_enabled); assert(st_open(&input)==0);
 st_close(&input); assert(!ts.lock);
 puts("ST7123: six callback regression rounds passed (100 display cycles)");
}
'''
    with tempfile.TemporaryDirectory() as directory:
        c = Path(directory) / 'touch.c'
        exe = c.with_suffix('')
        c.write_text(harness + callbacks + tests)
        subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', str(c), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main()
