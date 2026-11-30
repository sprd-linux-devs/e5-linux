#!/usr/bin/env python3
"""Verify built Image/config, native touch dependency and delivery archive pairing."""
import argparse
from pathlib import Path
import runpy
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
TOUCH = {'t551m': 'tlsc6x', 't512n': 'edt-ft5x06', 'lym10k': 'lym10k-touch',
         'm8': 'tlsc6x', 'k1': 'tlsc6x', 'changxing60': 'axs15205', 'y60': 'tlsc6x'}


def check(bundle, objects, profile):
    release = (bundle / 'kernel.release').read_text().strip()
    assert release == (objects / 'include/config/kernel.release').read_text().strip()
    assert (bundle / 'Image').read_bytes() == (objects / 'arch/arm64/boot/Image').read_bytes()
    assert (bundle / 'config').read_bytes() == (objects / '.config').read_bytes()
    touch = TOUCH[profile] + '.ko'
    if profile == 'changxing60':
        # This board builds a minimal probe list; production assembly expands
        # it with the common list, using its existing real dependency resolver.
        order = runpy.run_path(str(HERE.parent / 'changxing60/stage.py'))['early_module_order'](bundle, release)
    else:
        order = (bundle / 'module-order.txt').read_text().split()
    assert order.index('sprd-drm.ko') < order.index(touch)
    modules = bundle / 'modules'
    depends = subprocess.check_output(['modinfo', '-F', 'depends', str(modules / touch)], text=True)
    assert 'sprd-drm' in depends.strip().replace('_', '-').split(',')
    with tarfile.open(bundle / 'modules.tar') as archive:
        for name in ('sprd-drm.ko', touch):
            path = modules / name
            version = subprocess.check_output(['modinfo', '-F', 'vermagic', str(path)], text=True).split()[0]
            assert version == release
            entries = [m for m in archive.getmembers() if m.isfile() and Path(m.name).name == name]
            assert len(entries) == 1
            assert archive.extractfile(entries[0]).read() == path.read_bytes()
    print('PASS:', profile, 'Image/config source pairing, DRM-before-touch, dependency/vermagic and archived module bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--objects', type=Path, required=True)
    parser.add_argument('--profile', choices=tuple(TOUCH), required=True)
    args = parser.parse_args()
    check(args.bundle, args.objects, args.profile)
