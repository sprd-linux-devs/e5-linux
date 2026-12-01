"""Stage both actual 41S touch controllers and their model-specific inputs."""
from pathlib import Path


def apply(kernel):
    kernel = Path(kernel)
    target = kernel / 'drivers/input/touchscreen/st7123.c'
    target.write_bytes(Path(__file__).with_name('st7123.c').read_bytes())
    here = Path(__file__).parent
    header = kernel / 'include/linux/input/yuanhang41s-panel.h'
    header.parent.mkdir(parents=True, exist_ok=True)
    header.write_bytes((here / 'touch-panel.h').read_bytes())
    source = here / 'chipone'
    dest = kernel / 'drivers/input/touchscreen/yuanhang41s-chipone'
    for item in source.rglob('*'):
        if item.is_file() and (item.suffix in ('.c', '.h', '.bin') or item.name == 'Makefile'):
            target = dest / item.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(item.read_bytes())
    for name, marker, addition in (
        ('drivers/input/touchscreen/Makefile', 'CONFIG_TOUCHSCREEN_ST7123',
         'obj-$(CONFIG_TOUCHSCREEN_ST7123) += st7123.o\n'),
        ('drivers/input/touchscreen/Kconfig', 'config TOUCHSCREEN_ST7123',
         'config TOUCHSCREEN_ST7123\n\ttristate "Sitronix ST7123 SPI RAM touchscreen"\n'
         '\tdepends on SPI && GPIOLIB\n'),
        ('drivers/input/touchscreen/Makefile', 'CONFIG_TOUCHSCREEN_YH41S_CHIPONE',
         'obj-$(CONFIG_TOUCHSCREEN_YH41S_CHIPONE) += yuanhang41s-chipone/\n'),
        ('drivers/input/touchscreen/Kconfig', 'config TOUCHSCREEN_YH41S_CHIPONE',
         'config TOUCHSCREEN_YH41S_CHIPONE\n\ttristate "ZTE 7546N Chipone ICNL9911C SPI RAM touchscreen"\n'
         '\tdepends on SPI && GPIOLIB && DRM_SPRD_DPU0\n'),
    ):
        path = kernel / name
        text = path.read_text()
        if marker not in text:
            path.write_text(text + '\n' + addition)


if __name__ == '__main__':
    import sys
    apply(sys.argv[1])
