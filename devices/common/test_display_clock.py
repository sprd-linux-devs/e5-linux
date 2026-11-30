#!/usr/bin/env python3
"""Offline stock four-bit display clocks, using prepared descriptors/native C."""
import argparse
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
CLOCK = Path('drivers/clk/sprd/ums9620-clk.c')


def descriptor(source):
    return re.search(r'static SPRD_COMP_CLK_DATA_OFFSET(?:_RESTORE)?\(dispc0_dpi,.*?\);',
                     source, re.S).group().replace('OFFSET_RESTORE(', 'OFFSET(')


def check(kernel, profile):
    source = (kernel / CLOCK).read_text()
    apply = runpy.run_path(str(HERE / 'display-clock.py'))['apply']
    mux_width = 4 if profile == 'y60' else 3
    with tempfile.TemporaryDirectory(prefix='k1-display-clock-') as tmp:
        root = Path(tmp)
        target = root / CLOCK
        target.parent.mkdir(parents=True)
        imported = (HERE.parent / 'm8/port' / CLOCK).read_text()
        translate = runpy.run_path(str(HERE.parent / 'common/clock-offsets.py'))['translate_legacy_offsets']
        original = translate(imported)
        target.write_text(original)
        apply(root, mux_width=mux_width, div_width=4)
        fixed = target.read_text()
        assert original.replace(descriptor(original), descriptor(fixed), 1) == fixed
        assert descriptor(fixed) == descriptor(source)
        apply(root, mux_width=mux_width, div_width=4)
        assert target.read_text() == fixed
        # Reject a changed layout rather than modifying a different field.
        target.write_text(fixed.replace('0, 4, 0);', '0, 5, 0);'))
        try:
            apply(root, mux_width=mux_width, div_width=4)
        except ValueError:
            pass
        else:
            raise AssertionError('Unexpected divider layout accepted')

        native = (kernel / 'drivers/clk/sprd/div.c').read_text()
        functions = []
        for name in ('recalc_rate', 'set_rate'):
            match = re.search(r'(?:unsigned long|int) sprd_div_helper_' + name +
                              r'\(.*?^\}', native, re.S | re.M)
            functions.append(match.group())
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
typedef uint8_t u8;
struct clk_hw { int unused; };
struct regmap { unsigned int value; } registers;
struct sprd_clk_common { struct regmap *regmap; unsigned int reg; struct clk_hw hw; };
struct sprd_div_internal { int offset; u8 shift, width; };
struct sprd_comp { struct sprd_clk_common common; struct sprd_div_internal div; int mux_width; };
#define GENMASK(h,l) (((~0U) << (l)) & ((~0U) >> (31-(h))))
#define SPRD_COMP_CLK_DATA_OFFSET(id,n,p,r,ms,mw,o,s,w,f) \
 struct sprd_comp id = {.common={.regmap=&registers,.reg=r},.div={o,s,w},.mux_width=mw}
static int regmap_read(struct regmap *m, unsigned int reg, unsigned int *v) {
 assert(m==&registers && reg==0x78); *v=m->value; return 0;
}
static int regmap_write(struct regmap *m, unsigned int reg, unsigned int v) {
 assert(m==&registers && reg==0x78); m->value=v; return 0;
}
static unsigned long divider_recalc_rate(struct clk_hw *hw, unsigned long parent,
 unsigned int value, void *table, unsigned int flags, unsigned int width) {
 (void)hw; (void)table; (void)flags; (void)width;
 return (parent+value)/(value+1);
}
static unsigned int divider_get_val(unsigned long rate, unsigned long parent,
 void *table, unsigned int width, unsigned int flags) {
 (void)table; (void)flags; assert(parent%rate==0);
 unsigned int div=parent/rate; assert(div && div<=(1U<<width)); return div-1;
}
''' + descriptor(source) + '\n' + '\n'.join(functions) + r'''
int main(void) {
 struct sprd_comp *clock=&dispc0_dpi;
 assert(clock->mux_width==EXPECTED_MUX);
 assert(clock->div.offset==-4 && clock->div.shift==0 && clock->div.width==4);
 /* LK leaves divide-by-16. The old three-bit reader reports 32 MHz. */
 registers.value=0xa5a5000f;
 struct sprd_div_internal old=clock->div; old.width=3;
 assert(sprd_div_helper_recalc_rate(&clock->common,&old,256000000)==32000000);
 assert(sprd_div_helper_recalc_rate(&clock->common,&clock->div,256000000)==16000000);
 /* Exercise suspend/resume reprogramming without retaining a stale high bit. */
 for (unsigned int round=0; round<100; round++) {
  for (unsigned int div=1; div<=16; div*=2) {
   assert(sprd_div_helper_set_rate(&clock->common,&clock->div,256000000/div,256000000)==0);
   assert((registers.value&0xfffffff0)==0xa5a50000);
   assert((registers.value&15)==div-1);
   assert(sprd_div_helper_recalc_rate(&clock->common,&clock->div,256000000)==256000000/div);
  }
 }
 return 0;
}
'''
        harness = harness.replace('EXPECTED_MUX', str(mux_width))
        c = root / 'clock.c'
        c.write_text(harness)
        binary = root / 'clock'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        str(c), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
    print('PASS:', profile, 'native DPI divider/mux, LK readback, 100 reprogramming rounds, adjacent bits and profile isolation')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--profile', choices=('m8', 'k1', 'changxing60', 'y60'), required=True)
    args = parser.parse_args()
    check(args.kernel, args.profile)
