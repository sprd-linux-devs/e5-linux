"""Keep UMS9621 DISPC0 DPI mux encodings consistent with each stock module.

The E5, T551M, T512N and LYM-10K stock ums9621-clk.ko modules all place
PIXELPLL/16 at index 0. The imported table omitted it, shifting all seven
remaining choices. Restore the hardware encoding, not a different panel rate.
"""
from pathlib import Path
import re

PARENTS = ('&pixelpll_200m.hw', '&tgpll_256m.hw', '&tgpll_307m2.hw',
           '"dphy-312m5"', '&tgpll_384m.hw', '&pixelpll_400m.hw',
           '"dphy-416m7"', '&pixelpll_420m.hw')


def apply(kernel):
    path = Path(kernel)/'drivers/clk/sprd/ums9621-clk.c'
    source = path.read_text()
    match = re.search(r'(static const struct clk_parent_data dispc0_dpi_parents\[\] = \{\n)'
                      r'(.*?)(\n\};)', source, re.S)
    if not match:
        raise ValueError('Missing UMS9621 DISPC0 DPI parent table')
    parents = tuple(re.findall(r'\{\s*\.(?:hw|fw_name)\s*=\s*([^}]+?)\s*\}', match[2]))
    if parents == PARENTS:
        return
    if parents != PARENTS[1:]:
        raise ValueError('Unexpected UMS9621 DISPC0 DPI mux encoding')
    body = '\t{ .hw = &pixelpll_200m.hw },\n' + match[2]
    path.write_text(source[:match.start(2)] + body + source[match.end(2):])
