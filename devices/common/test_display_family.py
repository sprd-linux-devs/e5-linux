#!/usr/bin/env python3
"""Check actual prepared model inputs and execute the native display C tests."""
import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
LITE = ('t551m', 't512n', 'lym10k')
PRO = ('m8', 'k1', 'changxing60', 'y60')


def check(kernel, profile):
    platform = 'qogirn6lite' if profile in LITE else 'qogirn6pro'
    base = kernel / 'drivers/unisoc_platform/sprd_disp'
    paths = [p for p in base.rglob('*') if p.is_file() and
             p.name in ('sprd_dpu.c', 'sprd_dsi.c', 'sprd_dsi_panel.c', 'sprd_plane.c',
                        'sprd_dphy.c', 'global_dpu.c', 'global_dsi.c', 'display-reset.h', 'sprd_dsi_api.c')]
    clock_file = 'ums9621-clk.c' if profile in LITE else 'ums9620-clk.c'
    paths += [kernel/'drivers/clk/sprd'/name for name in ('composite.c', 'composite.h', clock_file)]
    # Small source fixtures only; never substitute a prepared source/object cache.
    with tempfile.TemporaryDirectory(prefix='display-family-') as temporary:
        root = Path(temporary)
        for path in paths:
            dest = root / path.relative_to(kernel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(path.read_bytes())
        (root / 'include/linux/input').mkdir(parents=True)
        before = {p.relative_to(kernel): p.read_bytes() for p in paths}
        prepare = runpy.run_path(str(HERE / 'display-output-power.py'))['apply']
        prepare(root, platform=platform)
        assert before == {name: (root / name).read_bytes() for name in before}
        prepare(root, platform=platform)
        assert before == {name: (root / name).read_bytes() for name in before}
        panel = (root / 'drivers/unisoc_platform/sprd_disp/sprd_dsi_panel.c').read_text()
        assert panel.count('static BLOCKING_NOTIFIER_HEAD(sprd_touch_panel_chain);') == 1
        assert panel.count('blocking_notifier_call_chain(&sprd_touch_panel_chain, 0, NULL)') == 1
        assert panel.count('blocking_notifier_call_chain(&sprd_touch_panel_chain, 1, NULL)') == 2
        if profile == 'changxing60':
            assert 'else if (info->esd_check_mode == 4)' in panel
    if profile in ('t551m', 'm8', 'k1', 'y60'):
        driver = kernel / 'drivers/input/touchscreen/tlsc6x/tlsc6x_main.c'
        assert 'tlsc_display_active' in driver.read_text()
        with tempfile.TemporaryDirectory(prefix='touch-family-') as temporary:
            root = Path(temporary)
            for path in (driver, driver.parent / 'Kconfig'):
                dest = root / path.relative_to(kernel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(path.read_bytes())
            before = (root / driver.relative_to(kernel)).read_bytes()
            runpy.run_path(str(HERE / 'touch-display.py'))['tlsc6x'](root)
            assert before == (root / driver.relative_to(kernel)).read_bytes()
    elif profile == 't512n':
        driver = kernel / 'drivers/input/touchscreen/edt-ft5x06.c'
        with tempfile.TemporaryDirectory(prefix='touch-family-') as temporary:
            root = Path(temporary)
            dest = root / driver.relative_to(kernel)
            dest.parent.mkdir(parents=True)
            dest.write_bytes(driver.read_bytes())
            runpy.run_path(str(HERE / 'touch-display.py'))['focaltech'](root)
            assert dest.read_bytes() == driver.read_bytes()
    # Run the real reset/clock acquisition and panel wrappers, not Python models.
    native = HERE.parent / 'e5/test_display_power.py' if profile in LITE else HERE / 'test_display_bindings.py'
    subprocess.run(['python3', str(native), '--kernel', str(kernel)], check=True)
    subprocess.run(['python3', str(HERE / 'test_display_handoff.py'), '--kernel', str(kernel)], check=True)
    if profile in PRO:
        subprocess.run(['python3', str(HERE / 'test_display_clock.py'),
                        '--kernel', str(kernel), '--profile', profile], check=True)
    runpy.run_path(str(HERE/'test_display_clock_context.py'))['check'](kernel, clock_file=clock_file)
    print('PASS:', profile, platform, 'actual C binding/handoff, repeat preparation and native touch integration')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--profile', choices=LITE + PRO, required=True)
    args = parser.parse_args()
    check(args.kernel, args.profile)
