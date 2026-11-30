"""Apply the display mux/divider widths from this board's stock clock module.

The imported UMS9620 source uses three bits for both fields. M8, K1 and
CX60 stock drivers use a four-bit divider; Y60 also has a four-bit mux.
41S and the UMS9621 boards retain their different native definitions.
"""
from pathlib import Path
import re


def apply(kernel, *, mux_width, div_width):
    path = Path(kernel) / 'drivers/clk/sprd/ums9620-clk.c'
    source = path.read_text()
    pattern = (r'(SPRD_COMP_CLK_DATA_OFFSET(?:_RESTORE)?\(dispc0_dpi,\s*"dispc0-dpi",\s*'
               r'dispc0_dpi_parents,\s*0x7c,\s*0,\s*)[34]'
               r'(,\s*-0x4,\s*0,\s*)[34](,\s*0\);)')
    source, count = re.subn(pattern,
                           lambda m: m[1] + str(mux_width) + m[2] + str(div_width) + m[3],
                           source)
    if count != 1:
        raise ValueError('Unexpected DISPC0 DPI clock definition')
    path.write_text(source)
