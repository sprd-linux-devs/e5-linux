#!/usr/bin/env python3
"""Exercise the prepared E5 native reset/clock readiness C, without MMIO."""
import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile


def function(source, name):
    start=source.index('static ',source.rfind('\n\n',0,source.index(name+'(')))
    brace=source.index('{',source.index(name+'(',start));end=brace+1;depth=1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[start:end]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel',type=Path,required=True)
    kernel=parser.parse_args().kernel
    base=kernel/'drivers/unisoc_platform/sprd_disp'
    source=(base/'qogirn6lite/global_dpu.c').read_text()
    assert 'devm_reset_control_get(&pdev->dev, "dpu_ctx_rst")' in source
    assert 'reset-syscon' not in source and 'sprd_display_reset' not in source
    assert 'if (!drm_state->crtc->state->active)' in (base/'sprd_plane.c').read_text()
    assert 'panel->base.prepared = true' in (base/'sprd_dsi_panel.c').read_text()
    for name,member in [('sprd_dpu.c','dpu'),('sprd_dsi.c','dsi')]:
        assert 'if (ret)\n\t\t\treturn ret;' in (base/name).read_text()
    real=function(source,'output_power_ready_show')+'\n'+function(source,'dpu_glb_parse_dt')
    prelude=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#define EPROBE_DEFER 517
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define IS_ERR_OR_NULL(p) (!(p)||IS_ERR(p))
#define pr_warn(...) ((void)0)
#define pr_err(...) ((void)0)
#define DRM_ERROR(...) ((void)0)
#define sysfs_emit sprintf
struct device { int n; }; struct device_attribute { int n; };
struct device_node { int n; }; struct dpu_context { int n; };
struct resource { unsigned long start; };
struct platform_device { struct device dev; } owner;
struct reset_control { int n; } resets[2]; struct clk { int n; } clock;
static struct reset_control *ctx_reset,*vau_reset;
static struct clk *clk_dpuvsp_eb,*clk_dpu_dsc0_eb,*clk_dpu_dsc1_eb,
 *clk_dpuvsp_disp_eb,*clk_master_div6_eb;
static int reset_error,groups;
static const char *missing;
static void *dpu_qos_base;
static int dpu_output_power_group;
static struct platform_device *of_find_device_by_node(struct device_node *n) { return &owner; }
static struct reset_control *devm_reset_control_get(struct device *d,const char *n) {
 assert(d==&owner.dev);assert(!strcmp(n,"dpu_ctx_rst")||!strcmp(n,"dpu_vau_rst"));
 return reset_error ? ERR_PTR(-EPROBE_DEFER) : &resets[!strcmp(n,"dpu_vau_rst")];
}
static struct clk *of_clk_get_by_name(struct device_node *n,const char *name) {
 return missing&&!strcmp(missing,name) ? ERR_PTR(-2) : &clock;
}
static int of_address_to_resource(struct device_node *n,int i,struct resource *r) { r->start=0;return 0; }
static unsigned long resource_size(struct resource *r) { return 16; }
static void *ioremap(unsigned long a,unsigned long b) { return &clock; }
static int devm_device_add_group(struct device *d,void *group) {
 assert(d==&owner.dev&&group==&dpu_output_power_group);groups++;return 0;
}
'''
    tests=r'''
int main(void) {
 struct dpu_context ctx={0};struct device_node node={0};char b[8];
 assert(dpu_glb_parse_dt(&ctx,&node)==0&&groups==1);
 assert(output_power_ready_show(NULL,NULL,b)==2&&!strcmp(b,"1\n"));
 const char *required[]={"clk_dpuvsp_eb","clk_dpuvsp_disp_eb","clk_master_div6_eb"};
 for(unsigned int i=0;i<3;i++) {
  missing=required[i];assert(dpu_glb_parse_dt(&ctx,&node)==0);
  assert(output_power_ready_show(NULL,NULL,b)==2&&!strcmp(b,"0\n"));
 }
 missing=NULL;reset_error=1;int before=groups;
 assert(dpu_glb_parse_dt(&ctx,&node)==-EPROBE_DEFER&&groups==before);
 assert(output_power_ready_show(NULL,NULL,b)==2&&!strcmp(b,"0\n"));
 reset_error=0;assert(dpu_glb_parse_dt(&ctx,&node)==0);
 assert(output_power_ready_show(NULL,NULL,b)==2&&!strcmp(b,"1\n"));
 puts("E5 native DPU: named resets, actual gate readiness, deferral and retry PASS");
}
'''
    with tempfile.TemporaryDirectory() as directory:
        c=Path(directory)/'e5-display.c';exe=c.with_suffix('')
        c.write_text(prelude+real+tests)
        subprocess.run(['cc','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(c),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    # Re-preparing a private source view must not grow or replace its binding.
    paths=[base/name for name in ('qogirn6lite/global_dpu.c','sprd_dpu.c','sprd_dsi.c','sprd_dsi_panel.c','sprd_plane.c')]
    before=[p.read_bytes() for p in paths]
    runpy.run_path(str(Path(__file__).with_name('display-power.py')))['apply'](kernel)
    assert before==[p.read_bytes() for p in paths]


if __name__=='__main__':main()
