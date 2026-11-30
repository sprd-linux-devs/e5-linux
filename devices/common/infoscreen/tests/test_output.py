"""Real Wayland socket regressions; no DRM, GPIO, or physical hardware access."""
import os
import signal
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'native'


class Output(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='screen-output-build-')
        cls.build = Path(cls.tmp.name)
        xml = SOURCE / 'protocols/wlr-output-management-unstable-v1.xml'
        for kind, name in [('client-header', 'client.h'), ('server-header', 'server.h'), ('private-code', 'protocol.c')]:
            subprocess.run(['wayland-scanner', kind, str(xml), str(cls.build / ('wlr-output-management-' + name if name.endswith('.h') else name))], check=True)
        for source, name, library in [(SOURCE / 'screen-output.c', 'output', 'wayland-client'),
                                      (HERE / 'output-server.c', 'server', 'wayland-server')]:
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-g',
                            '-I' + str(cls.build), str(source), str(cls.build / 'protocol.c'),
                            *([str(HERE / 'frame-stub.c')] if name == 'output' else []),
                            '-l' + library, '-o', str(cls.build / name)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='screen-output-runtime-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = dict(os.environ, XDG_RUNTIME_DIR=str(self.root), WAYLAND_DISPLAY='wayland-test')
        self.server = subprocess.Popen([str(self.build / 'server'), str(self.root)], env=self.env,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(self.server.stdout.readline().strip(), 'ready')
        self.addCleanup(self.stop)

    def stop(self):
        self.server.terminate()
        out, err = self.server.communicate(timeout=3)
        self.assertIn(self.server.returncode, (0, -15), err)
        self.assertEqual(err, '')

    def call(self, action, expected=0, env=None):
        result = subprocess.run([str(self.build / 'output'), action], env=env or self.env,
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def state(self):
        return [list(map(int, line.split())) for line in (self.root / 'state').read_text().splitlines()]

    def test_round_1_real_protocol_off_on_preserves_mode_and_external_display(self):
        original = self.state()
        self.call('off')
        self.assertEqual(self.state(), [[0, *original[0][1:]], original[1]])
        self.call('on')
        self.assertEqual(self.state(), original)
        self.assertEqual((self.root / 'frames').read_text(), 'DSI-1\n')

    def test_round_2_idempotence(self):
        self.call('on')
        self.assertFalse((self.root / 'trace').exists())
        self.call('off'); before = (self.root / 'trace').read_text()
        self.call('off'); self.assertEqual((self.root / 'trace').read_text(), before)
        self.call('on')
        self.assertEqual(self.state()[0][0], 1)

    def test_round_3_fail_cancel_disconnect_and_explicit_retry(self):
        original = self.state()
        for failure in ('fail', 'cancel', 'disconnect'):
            (self.root / 'control').write_text(failure)
            self.call('off', 1)
            self.assertEqual(self.state(), original)
        (self.root / 'control').write_text('')
        self.call('off'); self.call('on')
        self.assertEqual(self.state(), original)

    def test_round_4_hung_compositor_is_bounded(self):
        (self.root / 'control').write_text('stall')
        start = time.monotonic()
        self.call('off', -14)
        self.assertLess(time.monotonic() - start, 4)
        self.assertEqual(self.state()[0][0], 1)

    def test_frame_failure_stays_an_error_and_retry_waits_without_remodeset(self):
        self.call('off')
        (self.root / 'control').write_text('frame-fail')
        self.call('on', 1)
        trace = (self.root / 'trace').read_bytes()
        self.assertEqual(self.state()[0][0], 1)
        (self.root / 'control').write_text('')
        self.call('on')
        self.assertEqual((self.root / 'trace').read_bytes(), trace)
        self.assertEqual((self.root / 'frames').read_text(), 'DSI-1\nDSI-1\n')

    def test_round_5_missing_panel_and_corrupt_volatile_state(self):
        (self.root / 'control').write_text('no-panel')
        original = self.state(); self.call('off', 3); self.assertEqual(self.state(), original)
        (self.root / 'control').write_text('')
        self.call('off')
        (self.root / 'panel-DSI-1').write_text('broken session state\n')
        self.call('on')
        self.assertEqual(self.state()[0][:2], [1, 0])  # advertised preferred mode
        self.assertEqual(self.state()[1], original[1])

    def test_round_6_sustained_cycles_and_process_restarts(self):
        original = self.state()
        for _ in range(80):
            self.call('off'); self.call('on')
        self.assertEqual(self.state(), original)
        self.assertEqual(len((self.root / 'trace').read_text().splitlines()), 160)

    def test_cage_020_headless_off_on(self):
        # Only the connector classification changes for this virtual panel;
        # the complete production Wayland transaction runs against real Cage.
        source = self.root / 'headless.c'
        source.write_text((SOURCE / 'screen-output.c').read_text().replace(
            '!strncmp(h->name, "DSI-", 4)', '!strncmp(h->name, "HEADLESS-", 9)'))
        helper = self.root / 'headless-output'
        subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-I' + str(self.build), '-I' + str(SOURCE), str(source),
                        str(self.build / 'protocol.c'), str(HERE / 'frame-stub.c'),
                        '-lwayland-client', '-o', str(helper)], check=True)
        client = self.root / 'client.sh'
        client.write_text('#!/bin/sh\nprintf "%s\\n" "$WAYLAND_DISPLAY" > "$XDG_RUNTIME_DIR/display"\nexec sleep 60\n')
        client.chmod(0o755)
        env = dict(self.env, WLR_BACKENDS='headless', WLR_RENDERER='pixman',
                   WLR_HEADLESS_OUTPUTS='1', WLR_RENDERER_ALLOW_SOFTWARE='1')
        del env['WAYLAND_DISPLAY']
        log = self.root / 'cage.log'
        with log.open('w') as f:
            cage = subprocess.Popen(['cage', '-d', '--', str(client)], env=env, stdout=f, stderr=f, start_new_session=True)
            try:
                deadline = time.monotonic() + 5
                while not (self.root / 'display').exists() and time.monotonic() < deadline and cage.poll() is None:
                    time.sleep(.02)
                self.assertTrue((self.root / 'display').exists(), log.read_text())
                env['WAYLAND_DISPLAY'] = (self.root / 'display').read_text().strip()
                for _ in range(5):
                    for action in ('off', 'on'):
                        r = subprocess.run([str(helper), action], env=env, capture_output=True, text=True, timeout=5)
                        self.assertEqual(r.returncode, 0, r.stderr + log.read_text())
                self.assertIsNone(cage.poll(), log.read_text())
            finally:
                os.killpg(cage.pid, signal.SIGTERM); cage.wait(timeout=5)


if __name__ == '__main__':
    unittest.main(verbosity=2)
