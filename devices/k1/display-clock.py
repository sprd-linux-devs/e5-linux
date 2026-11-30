"""Retain K1's stock four-bit DISPC0 pixel-clock divider.

AngelCare.K1.YUAN.YD.T1.0 ums9620-clk.ko: dispc0_dpi.div has
offset=4, shift=0, width=4 (the upstream API uses signed offset=-4).
The imported platform source instead uses width=3.  With a 256 MHz parent
that rounds the panel's 16 MHz request up to 32 MHz after output resume.
"""
from pathlib import Path
import runpy


def apply(kernel):
    runpy.run_path(str(Path(__file__).resolve().parents[1] / 'common/display-clock.py'))['apply'](
        kernel, mux_width=3, div_width=4)
