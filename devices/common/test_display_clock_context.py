#!/usr/bin/env python3
"""Execute the native clock restore path against retained CCF/lost registers."""
import argparse
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def function(source, name):
    result = re.search(r'(?:static )?(?:unsigned long|int|u8) ' + name +
                       r'\(.*?^\}', source, re.S | re.M)
    assert result, name
    return result.group()


def check(kernel, *, clock_file='ums9620-clk.c'):
    clocks = Path(kernel) / 'drivers/clk/sprd'
    comp = (clocks / 'composite.c').read_text()
    div = (clocks / 'div.c').read_text()
    mux = (clocks / 'mux.c').read_text()
    definition = re.search(r'SPRD_COMP_CLK_DATA_OFFSET_RESTORE\((dispc0_dpi,.*?)\);',
                           (clocks / clock_file).read_text(), re.S)
    assert definition, clock_file
    fields = [item.strip() for item in definition[1].split(',')]
    assert len(fields) == 10
    register, mux_width, offset, width = (int(fields[i], 0) for i in (3, 5, 6, 8))
    assert offset == -4 and fields[4] == fields[7] == '0'
    assert width in (3, 4) and mux_width in (3, 4)
    lite = clock_file == 'ums9621-clk.c'
    if lite:
        runpy.run_path(str(HERE/'test_display_clock_parents.py'))['check'](kernel)
    body = '\n'.join((
        function(mux, 'sprd_mux_helper_set_parent'),
        function(div, 'sprd_div_helper_set_rate'),
        function(div, 'sprd_div_helper_recalc_rate'),
        function(comp, 'sprd_comp_set_parent'),
        function(comp, 'sprd_comp_set_rate'),
        function(comp, 'sprd_comp_restore_prepare'),
    ))
    with tempfile.TemporaryDirectory(prefix='display-clock-context-') as tmp:
        root = Path(tmp)
        # Preparation is repeatable and changes no other clock descriptor.
        fixture = root / 'drivers/clk/sprd'
        fixture.mkdir(parents=True)
        for name in ('composite.c', 'composite.h', clock_file):
            (fixture / name).write_bytes((clocks / name).read_bytes())
        apply = runpy.run_path(str(HERE / 'display-clock-context.py'))['apply']
        before = {p.name: p.read_bytes() for p in fixture.iterdir()}
        apply(root, clock_file=clock_file)
        apply(root, clock_file=clock_file)
        assert before == {p.name: p.read_bytes() for p in fixture.iterdir()}
        assert (clocks / clock_file).read_text().count('OFFSET_RESTORE(') == 1
        target = fixture/clock_file
        fixed = target.read_text()
        target.write_text(fixed.replace('OFFSET_RESTORE(', 'OFFSET('))
        apply(root, clock_file=clock_file)
        assert target.read_text() == fixed

        harness = r'''
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
typedef uint8_t u8;
struct clk_hw { struct clk_hw *parent; unsigned long rate; int parent_index; };
struct regmap { unsigned int mux, div, writes; int powered; } registers;
struct sprd_clk_common { struct regmap *regmap; unsigned int reg; struct clk_hw hw; };
struct sprd_div_internal { int offset; u8 shift, width; };
struct sprd_mux_ssel { const u8 *table; u8 shift, width; };
struct sprd_comp { struct sprd_mux_ssel mux; struct sprd_div_internal div; struct sprd_clk_common common; };
#define GENMASK(h,l) (((~0U) << (l)) & ((~0U) >> (31-(h))))
static struct sprd_comp *hw_to_sprd_comp(struct clk_hw *hw) {
 return (void *)((char *)hw - offsetof(struct sprd_comp,common.hw));
}
static struct clk_hw *clk_hw_get_parent(struct clk_hw *hw) {return hw->parent;}
static unsigned long clk_hw_get_rate(struct clk_hw *hw) {return hw->rate;}
static int clk_hw_get_parent_index(struct clk_hw *hw) {return hw->parent_index;}
static int regmap_read(struct regmap *m, unsigned int reg, unsigned int *v) {
 assert(m->powered); assert(reg==MUX_REG-4 || reg==MUX_REG);
 *v=reg==MUX_REG-4?m->div:m->mux; return 0;
}
static int regmap_write(struct regmap *m, unsigned int reg, unsigned int v) {
 assert(m->powered); assert(reg==MUX_REG-4 || reg==MUX_REG);
 if (reg==MUX_REG-4) m->div=v; else m->mux=v; m->writes++; return 0;
}
static unsigned int divider_get_val(unsigned long rate, unsigned long parent,
 void *table, unsigned int width, unsigned int flags) {
 (void)table; (void)flags; assert(parent%rate==0);
 unsigned int div=parent/rate; assert(div && div<=(1U<<width)); return div-1;
}
static unsigned long divider_recalc_rate(struct clk_hw *hw, unsigned long parent,
 unsigned int value, void *table, unsigned int flags, unsigned int width) {
 (void)hw; (void)table; (void)flags; (void)width;
 return (parent+value)/(value+1);
}
''' + body + r'''
int main(void) {
 struct clk_hw parent={.rate=256000000};
 struct sprd_comp c={.mux={.width=MUX_BITS},.div={-4,0,DIV_BITS},
  .common={.regmap=&registers,.reg=MUX_REG,.hw={&parent,256000000/MAX_DIV,BASE_INDEX}}};
 struct clk_hw *hw=&c.common.hw;
 registers=(struct regmap){.mux=BASE_INDEX,.div=MAX_DIV-1,.powered=1};
 /* Round 1: the cold LK configuration remains unchanged. */
 assert(!sprd_comp_restore_prepare(hw)); assert(registers.div==MAX_DIV-1 && registers.mux==BASE_INDEX);
 puts("round 1: cold handoff retains the requested rate");
 /* Round 2: exactly the observed K1 fault, no CCF rate change after power loss. */
 registers.div=0;
 assert(hw->rate==256000000/MAX_DIV); /* Same-rate requests do no MMIO. */
 assert(sprd_div_helper_recalc_rate(&c.common,&c.div,parent.rate)==256000000);
 assert(!sprd_comp_restore_prepare(hw));
 assert(sprd_div_helper_recalc_rate(&c.common,&c.div,parent.rate)==256000000/MAX_DIV);
 puts("round 2: retained CCF state and reset /1 divider recover to the native divisor");
 /* Round 3: restore a lost mux, not just the low divider bits. */
 parent.rate=384000000;hw->rate=384000000/MAX_DIV;hw->parent_index=OTHER_INDEX;
 registers.mux=0xa5a50000;registers.div=0x5a5a0000;
 assert(!sprd_comp_restore_prepare(hw));
 assert(registers.mux==(0xa5a50000|OTHER_INDEX) && registers.div==(0x5a5a0000|(MAX_DIV-1)));
 puts("round 3: cached parent restored; unrelated register bits preserved");
 /* Round 4: cached queries are safe while off; prepare is only called powered. */
 registers.powered=0;unsigned int writes=registers.writes;
 assert(clk_hw_get_rate(hw)==384000000/MAX_DIV && clk_hw_get_parent(hw)==&parent);
 assert(registers.writes==writes);
 registers.powered=1;
 assert(!sprd_comp_restore_prepare(hw));
 puts("round 4: idle rate queries do not access the powered-off domain");
 /* Round 5: unavailable CCF configuration fails before touching any register. */
 writes=registers.writes;hw->parent=NULL;
 assert(sprd_comp_restore_prepare(hw)==-EINVAL);hw->parent=&parent;
 parent.rate=0;assert(sprd_comp_restore_prepare(hw)==-EINVAL);parent.rate=384000000;
 hw->rate=0;assert(sprd_comp_restore_prepare(hw)==-EINVAL);hw->rate=384000000/MAX_DIV;
 hw->parent_index=-EPROBE_TEST;assert(sprd_comp_restore_prepare(hw)==-EPROBE_TEST);
 assert(writes==registers.writes);
 puts("round 5: missing parent/rate and unresolved index fail without writes");
 /* Round 6: sustained domain cycles, multiple native parents and all divisors. */
 const unsigned long parents[]={PARENT_RATES};
 const unsigned int indices[]={PARENT_INDICES};
 for (int cycle=0;cycle<1000;cycle++) for (unsigned int p=0;p<sizeof(parents)/sizeof(parents[0]);p++) {
  parent.rate=parents[p];hw->parent_index=indices[p];
  for (int d=1;d<=MAX_DIV;d*=2) {
   hw->rate=parent.rate/d;
   registers.mux=0xa5a50000;registers.div=0x5a5a0000;
   assert(!sprd_comp_restore_prepare(hw));
   assert(registers.mux==(0xa5a50000|indices[p]));
   assert(registers.div==(0x5a5a0000|(unsigned int)(d-1)));
   assert(sprd_div_helper_recalc_rate(&c.common,&c.div,parent.rate)==hw->rate);
  }
 }
 puts("round 6: 1000 powered cycles across native parents/divisors; no stale context");
 return 0;
}
'''.replace('EPROBE_TEST', '517')
        harness = (f'#define MUX_REG {register}\n#define MUX_BITS {mux_width}\n'
                   f'#define DIV_BITS {width}\n#define MAX_DIV {1<<width}\n'
                   f'#define BASE_INDEX {1 if lite else 0}\n#define OTHER_INDEX {4 if lite else 3}\n') + harness
        rates = ('128000000,256000000,307200000,312500000,384000000,400000000,416700000,420000000'
                 if lite else '256000000,307200000,312500000,384000000,416700000')
        indices = '0,1,2,3,4,5,6,7' if lite else '0,1,2,3,4'
        harness = harness.replace('PARENT_RATES', rates).replace('PARENT_INDICES', indices)
        c = root / 'context.c'
        binary = root / 'context'
        c.write_text(harness)
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        str(c), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
    print('PASS:', clock_file, f'offset=0x{register:x}, mux/div={mux_width}/{width}',
          'actual native C helpers, repeatable preparation, only DISPC0 DPI selected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--clock-file', choices=('ums9620-clk.c', 'ums9621-clk.c'), default='ums9620-clk.c')
    args = parser.parse_args()
    check(args.kernel, clock_file=args.clock_file)
