"""P720S20-only RAM touch + stock display ESD mode4 notification path."""
from pathlib import Path

HERE=Path(__file__).resolve().parent


def apply(kernel):
    kernel=Path(kernel)
    for source,target in (
        ('axs15205.c','drivers/input/touchscreen/axs15205.c'),
    ):
        (kernel/target).write_bytes((HERE/source).read_bytes())
    for name,marker,extra in (
        ('drivers/input/touchscreen/Makefile','CONFIG_TOUCHSCREEN_AXS15205',
         'obj-$(CONFIG_TOUCHSCREEN_AXS15205) += axs15205.o\n'),
        ('drivers/input/touchscreen/Kconfig','config TOUCHSCREEN_AXS15205',
         'config TOUCHSCREEN_AXS15205\n\ttristate "P720S20 AXS15205 RAM SPI touchscreen"\n'
         '\tdepends on SPI && GPIOLIB && DRM_SPRD_DPU0\n\tselect INPUT_MT\n'),
    ):
        p=kernel/name;s=p.read_text()
        if marker not in s:p.write_text(s+'\n'+extra)
    import runpy
    runpy.run_path(str(HERE.parent/'common/display-touch-events.py'))['apply'](kernel, esd_mode4=True)
