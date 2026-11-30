"""Restore a display clock's lost context at its powered native prepare step.

K1 #27: the domain's divider resets to /1 while CCF still records /16.
clk_set_rate(16 MHz) then succeeds without writing anything. Select a prepare
callback only for the board's DISPC0 DPI clock; keep ordinary composite clocks
and off-domain rate queries unchanged.
"""
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
DECLARATION = r'''
/* The consumer powers this display domain before preparing its clock. */
extern const struct clk_ops sprd_comp_restore_ops;
#define SPRD_COMP_CLK_DATA_OFFSET_RESTORE(_id, _name, _parents, _reg, \
                                        _ms, _mw, _off, _ds, _dw, _flags) \
 struct sprd_comp _id = { \
  .mux = _SPRD_MUX_CLK(_ms, _mw, NULL), \
  .div = _SPRD_DIV_CLK(_off, _ds, _dw), \
  .common = { .reg = _reg, \
   .hw.init = CLK_HW_INIT_PARENTS_DATA(_name, _parents, \
                                     &sprd_comp_restore_ops, _flags) }, \
 }
'''


def apply(kernel, *, clock_file='ums9620-clk.c'):
    if clock_file == 'ums9621-clk.c':
        runpy.run_path(str(HERE/'display-clock-parents.py'))['apply'](kernel)
    base = Path(kernel) / 'drivers/clk/sprd'
    path = base / 'composite.c'
    source = path.read_text()
    addition = (HERE / 'display-clock-context.c').read_text()
    if addition not in source:
        if 'sprd_comp_restore_prepare' in source:
            raise ValueError('Unexpected display clock context implementation')
        path.write_text(source + '\n' + addition)
    path = base / 'composite.h'
    source = path.read_text()
    if DECLARATION not in source:
        if source.count('#endif /* _SPRD_COMPOSITE_H_ */') != 1:
            raise ValueError('Unexpected composite clock header')
        path.write_text(source.replace('#endif /* _SPRD_COMPOSITE_H_ */',
                        DECLARATION + '\n#endif /* _SPRD_COMPOSITE_H_ */', 1))
    path = base / clock_file
    source, count = re.subn(
        r'SPRD_COMP_CLK_DATA_OFFSET(?:_RESTORE)?\(dispc0_dpi,',
        'SPRD_COMP_CLK_DATA_OFFSET_RESTORE(dispc0_dpi,', path.read_text())
    if count != 1:
        raise ValueError('Unexpected DISPC0 DPI context selection')
    path.write_text(source)
