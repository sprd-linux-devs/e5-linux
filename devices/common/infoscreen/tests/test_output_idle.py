"""Sustained idle monitor: no timer-driven compositor IPC, CPU spin or FD leak."""
import argparse
from pathlib import Path
import runpy
import subprocess
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--seconds', type=float, default=60)
args = parser.parse_args()
if args.seconds <= 0:
    parser.error('--seconds must be positive')
repo = Path(__file__).resolve().parents[4]
fixture = runpy.run_path(str(repo / 'devices/t551m/test_screen_native.py'))['ScreenPower']
fixture.setUpClass()
case = fixture('test_event_watch_config_external_brightness_idle_and_shutdown')
case.setUp(); case.output_helper()
p = subprocess.Popen([str(case.binary), 'watch'], env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def wait_for(condition):
    deadline = time.monotonic() + 3
    while not condition():
        if p.poll() is not None or time.monotonic() > deadline:
            raise AssertionError('monitor did not reconcile event')
        time.sleep(.01)


def ticks():
    fields = Path(f'/proc/{p.pid}/stat').read_text().split(') ', 1)[1].split()
    return int(fields[11]) + int(fields[12])


try:
    wait_for(lambda: case.trace.exists() and case.trace.read_text().count('output=off\n') >= 2)
    before = case.trace.read_text(); cpu = ticks()
    descriptors = len(list(Path(f'/proc/{p.pid}/fd').iterdir()))
    deadline = time.monotonic() + args.seconds
    while time.monotonic() < deadline:
        time.sleep(min(.5, max(0, deadline - time.monotonic())))
        assert p.poll() is None
        assert case.trace.read_text() == before, 'idle monitor sent compositor IPC without an event'
    assert ticks() - cpu <= 2, 'idle monitor consumed CPU while waiting for events'
    assert len(list(Path(f'/proc/{p.pid}/fd').iterdir())) == descriptors
    case.light.write_text('120\n')
    wait_for(lambda: case.touch.read_text() == '0\n' and 'output=on\n' in case.trace.read_text())
    print(f'PASS: {args.seconds:g}s idle, no repeated output IPC, no CPU spin/FD leak, external wake still works')
finally:
    p.terminate(); out, err = p.communicate(timeout=3)
    case.assertEqual(p.returncode, 0, err)
    case.doCleanups(); fixture.tearDownClass()
