"""E5's native qogirn6lite display handoff and existing-framebuffer resume.

The actual E5 DT already supplies named reset controllers and DPU/DSI clocks;
do not import UMS9620 reset-syscon, panel rails, touch firmware or GPIO policy.
"""
from pathlib import Path
import runpy


def apply(kernel):
    kernel=Path(kernel)
    common=Path(__file__).resolve().parents[1]/'common'
    binding=runpy.run_path(str(common/'display-bindings.py'))
    path=kernel/'drivers/unisoc_platform/sprd_disp/qogirn6lite/global_dpu.c'
    source=path.read_text()
    source=binding['output_power_capability'](
        source, reset_type='reset_control', parse_end='\nstatic int dpu_dpi_vrr(')
    path.write_text(source)
    binding['parse_results'](kernel)
    binding['panel_handoff'](kernel)
    runpy.run_path(str(common/'display-clock-context.py'))['apply'](
        kernel, clock_file='ums9621-clk.c')
    runpy.run_path(str(common/'display-resume-planes.py'))['apply'](kernel)
