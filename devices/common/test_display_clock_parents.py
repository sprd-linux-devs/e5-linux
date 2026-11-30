#!/usr/bin/env python3
"""Execute the UMS9621 mux with the eight encodings found in four stock modules."""
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def check(kernel):
    base = Path(kernel)/'drivers/clk/sprd'
    source = (base/'ums9621-clk.c').read_text()
    table = re.search(r'static const struct clk_parent_data dispc0_dpi_parents\[\] = \{.*?\n\};',
                      source, re.S).group()
    native = (base/'mux.c').read_text()
    helpers = '\n'.join(re.search(r'(?:u8|int) '+name+r'\(.*?^\}', native, re.M|re.S).group()
                        for name in ('sprd_mux_helper_get_parent', 'sprd_mux_helper_set_parent'))
    with tempfile.TemporaryDirectory(prefix='display-clock-parents-') as tmp:
        root = Path(tmp)
        target = root/'drivers/clk/sprd/ums9621-clk.c'
        target.parent.mkdir(parents=True)
        fixed = source
        imported = source.replace('\t{ .hw = &pixelpll_200m.hw },\n', '', 1)
        assert imported != fixed
        target.write_text(imported)
        apply = runpy.run_path(str(HERE/'display-clock-parents.py'))['apply']
        apply(root)
        assert target.read_text() == fixed, 'Only DPI parent slot zero should change'
        apply(root)
        assert target.read_text() == fixed
        broken = fixed.replace('dispc0_dpi_parents[] = {\n\t{ .hw = &pixelpll_200m.hw },',
                               'dispc0_dpi_parents[] = {\n\t{ .hw = &pixelpll_400m.hw },', 1)
        target.write_text(broken)
        try:
            apply(root)
        except ValueError:
            assert target.read_text() == broken
        else:
            raise AssertionError('Unexpected mux encoding silently changed')
        harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
struct clk_hw { const char *name; };
struct clock {struct clk_hw hw;};
struct clk_parent_data {struct clk_hw *hw;const char *fw_name;};
struct clock pixelpll_200m={{"pixelpll/16"}},tgpll_256m={{"tgpll/6"}},
 tgpll_307m2={{"tgpll/5"}},tgpll_384m={{"tgpll/4"}},
 pixelpll_400m={{"pixelpll/8"}},pixelpll_420m={{"pixelpll/4"}};
struct regmap {unsigned int value;} reg;
struct sprd_clk_common {struct regmap *regmap;unsigned int reg;struct clk_hw hw;};
struct sprd_mux_ssel {const u8 *table;u8 shift,width;};
#define GENMASK(h,l) (((~0U)<<(l)) & ((~0U)>>(31-(h))))
static int regmap_read(struct regmap *m,unsigned int addr,unsigned int *value) {
 assert(m==&reg && addr==0x3c);*value=m->value;return 0;
}
static int regmap_write(struct regmap *m,unsigned int addr,unsigned int value) {
 assert(m==&reg && addr==0x3c);m->value=value;return 0;
}
static int clk_hw_get_num_parents(const struct clk_hw *hw) {(void)hw;return 8;}
''' + table + '\n' + helpers + r'''
int main(void) {
 const char *stock[]={"pixelpll/16","tgpll/6","tgpll/5","dphy-312m5",
  "tgpll/4","pixelpll/8","dphy-416m7","pixelpll/4"};
 assert(sizeof(dispc0_dpi_parents)/sizeof(dispc0_dpi_parents[0])==8);
 struct sprd_clk_common common={.regmap=&reg,.reg=0x3c};
 struct sprd_mux_ssel mux={.width=3};
 for (unsigned int round=0;round<1000;round++) for (unsigned int i=0;i<8;i++) {
  const struct clk_parent_data *parent=&dispc0_dpi_parents[i];
  const char *name=parent->hw?parent->hw->name:parent->fw_name;
  assert(!strcmp(name,stock[i]));
  reg.value=0xa5a50000;
  assert(!sprd_mux_helper_set_parent(&common,&mux,i));
  assert(reg.value==(0xa5a50000|i));
  assert(sprd_mux_helper_get_parent(&common,&mux)==i);
 }
 return 0;
}
'''
        c = root/'parents.c'
        binary = root/'parents'
        c.write_text(harness)
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(c),'-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)
    print('PASS: stock UMS9621 DPI parent slots 0..7, actual C mux roundtrip x1000, adjacent bits, repeat preparation and unknown-source rejection')


if __name__ == '__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kernel',type=Path,required=True)
    check(p.parse_args().kernel)
