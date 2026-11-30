"""Select the reviewed native DPU binding; retain each board's actual DT."""
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent


def apply(kernel, *, platform):
    kernel=Path(kernel)
    binding=runpy.run_path(str(HERE/'display-bindings.py'))
    if platform=='qogirn6lite':
        path=kernel/'drivers/unisoc_platform/sprd_disp/qogirn6lite/global_dpu.c'
        path.write_text(binding['output_power_capability'](path.read_text(),
            reset_type='reset_control',parse_end='\nstatic int dpu_dpi_vrr('))
        binding['parse_results'](kernel)
        binding['panel_handoff'](kernel)
    elif platform=='qogirn6pro':
        for name in ('display-pipeline','display-dsi-fifo','display-bindings'):
            runpy.run_path(str(HERE/(name+'.py')))['apply'](kernel)
    else:
        raise ValueError('Unreviewed display platform: '+platform)
    runpy.run_path(str(HERE/'display-clock-context.py'))['apply'](
        kernel, clock_file='ums9621-clk.c' if platform=='qogirn6lite' else 'ums9620-clk.c')
    runpy.run_path(str(HERE/'display-resume-planes.py'))['apply'](kernel)
    runpy.run_path(str(HERE/'display-touch-events.py'))['apply'](kernel)
