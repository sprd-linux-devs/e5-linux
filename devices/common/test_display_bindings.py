#!/usr/bin/env python3
"""Exercise actual legacy/native reset resolution and DPU gate acquisition."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    kernel = parser.parse_args().kernel
    base = kernel/'drivers/unisoc_platform/sprd_disp/qogirn6pro'
    header = re.sub(r'^#include.*$', '', (base/'display-reset.h').read_text(), flags=re.M)
    source = (base/'global_dpu.c').read_text()
    begin = source.index('static int dpu_glb_parse_dt(')
    end = source.index('\nint dpu_r6p0_glb_enable(', begin)
    parse = source[begin:end]
    prelude = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#define GFP_KERNEL 0
#define EPROBE_DEFER 517
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define ERR_CAST(p) ((void *)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define pr_warn(...) ((void)0)
struct device { int n; };
struct device_node { int n; };
struct platform_device { struct device dev; } owner;
struct regmap { unsigned int value; } map;
struct reset_control { int asserted; } control;
struct clk { int n; } gate;
struct dpu_context { int n; };
static bool legacy=true,bad_mask;
static int supplier_error,native_error,clocks,native_gets;
static void *devm_kzalloc(struct device *d,size_t n,int flags) { (void)d;(void)flags;return calloc(1,n); }
static void *of_find_property(struct device_node *n,const char *p,void *size) { (void)n;(void)p;(void)size;return legacy ? &map : NULL; }
static struct regmap *syscon_regmap_lookup_by_phandle_args(struct device_node *np,const char *p,int n,unsigned int *args) {
 (void)np;assert(n==2);assert(!strcmp(p,"reset-syscon")||!strcmp(p,"vau_reset-syscon"));
 args[0]=4;args[1]=bad_mask ? 0 : (!strcmp(p,"reset-syscon") ? 1 : 0x40000);
 return supplier_error ? ERR_PTR(supplier_error) : &map;
}
static struct reset_control *devm_reset_control_get(struct device *d,const char *name) {
 assert(d==&owner.dev);assert(!strcmp(name,"dpu_ctx_rst")||!strcmp(name,"dpu_vau_rst"));native_gets++;
 return native_error ? ERR_PTR(native_error) : &control;
}
static int regmap_update_bits(struct regmap *m,unsigned int reg,unsigned int mask,unsigned int value) {
 assert(m==&map&&reg==4);m->value=(m->value&~mask)|(value&mask);return 0;
}
static int reset_control_assert(struct reset_control *r) { assert(r==&control);r->asserted++;return 0; }
static int reset_control_deassert(struct reset_control *r) { assert(r==&control);r->asserted--;return 0; }
static struct platform_device *of_find_device_by_node(struct device_node *n) { (void)n;return &owner; }
static struct clk *of_clk_get_by_name(struct device_node *n,const char *name) { (void)n;(void)name;clocks++;return &gate; }
static int dpu_output_power_group;
static int devm_device_add_group(struct device *d,void *group) { assert(d==&owner.dev&&group==&dpu_output_power_group&&clocks==3);return 0; }
'''
    globals = '''
static struct sprd_display_reset *ctx_reset,*vau_reset;
static struct clk *clk_dpuvsp_eb,*clk_dpuvsp_disp_eb,*clk_master_div6_eb;
'''
    tests = r'''
int main(void) {
 struct dpu_context ctx={0};struct device_node node={0};
 // The actual factory binding must reach all three clock acquisitions.
 assert(dpu_glb_parse_dt(&ctx,&node)==0&&clocks==3&&native_gets==0);
 assert(clk_dpuvsp_eb&&clk_dpuvsp_disp_eb&&clk_master_div6_eb);
 map.value=0xa5a50000;unsigned int original=map.value;
 assert(sprd_display_reset_assert(ctx_reset)==0&&map.value==(original|1));
 assert(sprd_display_reset_deassert(ctx_reset)==0&&map.value==(original&~1u));
 assert(sprd_display_reset_assert(vau_reset)==0&&map.value==((original&~1u)|0x40000));
 assert(sprd_display_reset_deassert(vau_reset)==0&&map.value==((original&~1u)&~0x40000u));
 // Preserve new named-reset bindings; do not force the legacy path.
 legacy=false;clocks=0;assert(dpu_glb_parse_dt(&ctx,&node)==0&&clocks==3&&native_gets==2);
 assert(sprd_display_reset_assert(ctx_reset)==0&&control.asserted==1);
 assert(sprd_display_reset_deassert(ctx_reset)==0&&control.asserted==0);
 // A deferred supplier or malformed binding must stop, not leave NULL gates.
 native_error=-EPROBE_DEFER;clocks=0;assert(dpu_glb_parse_dt(&ctx,&node)==-EPROBE_DEFER&&!clocks);
 legacy=true;supplier_error=-EPROBE_DEFER;assert(dpu_glb_parse_dt(&ctx,&node)==-EPROBE_DEFER&&!clocks);
 supplier_error=0;bad_mask=true;assert(dpu_glb_parse_dt(&ctx,&node)==-EINVAL&&!clocks);
 return 0;
}
'''
    with tempfile.TemporaryDirectory() as directory:
        c = Path(directory)/'bindings.c'
        exe = c.with_suffix('')
        c.write_text(prelude + header + globals + parse + tests)
        subprocess.run(['cc','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(c),'-o',str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
    print('Actual DPU parse/reset C: factory binding, three gates, native binding, deferral and malformed binding passed')


if __name__ == '__main__':
    main()
