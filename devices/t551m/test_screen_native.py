"""Execute the production C screen-power code against fake sysfs/UCI."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

SOURCE=(Path(__file__).resolve().parents[1] / 'common/infoscreen')/'native/screen-power.c'


class ScreenPower(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build=tempfile.TemporaryDirectory();cls.binary=Path(cls.build.name)/'screen-power'
        subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-DSCREEN_POWER_TEST',str(SOURCE),'-o',str(cls.binary)],check=True)

    @classmethod
    def tearDownClass(cls):cls.build.cleanup()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.light=self.root/'sys/class/backlight/panel/brightness'
        self.touch=self.root/'sys/class/input/input7/inhibited'
        for p in (self.light,self.touch):p.parent.mkdir(parents=True,exist_ok=True);p.write_text('0\n')
        (self.touch.parent/'properties').write_text('2\n')
        for d in ('run','etc/config','tmp/.uci','tmp/run/e5-infoscreen','bin'):(self.root/d).mkdir(parents=True,exist_ok=True)
        self.setting=self.root/'etc/config/e5-infoscreen';self.setting.write_text('1\n')
        uci=self.root/'bin/uci';uci.write_text('#!/bin/sh\ncat "$E5_SCREEN_ROOT/etc/config/e5-infoscreen"\n');uci.chmod(0o755)
        self.trace=self.root/'trace'
        self.env=dict(os.environ,E5_SCREEN_ROOT=str(self.root),SCREEN_POWER_TRACE=str(self.trace),PATH=str(self.root/'bin')+':'+os.environ['PATH'])

    def call(self,*args,ok=True):
        r=subprocess.run([str(self.binary),*args],env=self.env,capture_output=True,text=True,timeout=4)
        self.assertEqual(r.returncode==0,ok,r.stderr)
        return r

    def test_dark_wake_order_and_repeated_operations(self):
        self.call('set','0');self.call('set','180')
        self.assertEqual(self.trace.read_text().splitlines(),['inhibited=1','inhibited=0','brightness=180'])
        for _ in range(4):self.call('set','0');self.call('set','180')
        self.assertEqual(self.touch.read_text(),'0\n')

    def test_explicit_touch_off_and_config_change(self):
        self.setting.write_text('0\n');self.call('set','255');self.assertEqual(self.touch.read_text(),'1\n')
        self.setting.write_text('1\n');self.call('sync');self.assertEqual(self.touch.read_text(),'0\n')

    def test_same_brightness_skips_driver_write_but_reconciles_touch(self):
        self.call('set','120')
        self.trace.write_text('')
        self.setting.write_text('0\n');self.call('set','120')
        self.assertEqual(self.trace.read_text().splitlines(),['inhibited=1'])
        self.setting.write_text('1\n');self.call('set','120')
        self.assertEqual(self.trace.read_text().splitlines(),['inhibited=1','inhibited=0'])
        self.call('set','120')
        self.assertEqual(self.trace.read_text().splitlines(),['inhibited=1','inhibited=0'])

    def test_each_backlight_is_reconciled_independently(self):
        second=self.root/'sys/class/backlight/second/brightness'
        second.parent.mkdir();second.write_text('20\n')
        self.light.write_text('120\n')
        self.call('set','120')
        self.assertEqual(second.read_text(),'120\n')
        self.assertEqual(self.trace.read_text().splitlines(),['brightness=120'])

    def test_driver_names_and_indirect_input(self):
        for name in ('tlsc6x_touch','fts_ts','other-panel'):
            (self.touch.parent/'name').write_text(name);self.call('sync')
        (self.touch.parent/'properties').write_text('0\n');self.call('sync',ok=False)

    def test_external_state_and_restart(self):
        self.light.write_text('120\n');self.touch.write_text('1\n');self.call('sync');self.assertEqual(self.touch.read_text(),'0\n')
        self.light.write_text('0\n');self.call('sync');self.assertEqual(self.touch.read_text(),'1\n')

    def test_invalid_commands_and_clamping(self):
        for args in [('bad',),('set',),('set','bad'),('sync','1')]:self.call(*args,ok=False)
        self.call('set','999');self.assertEqual(self.light.read_text(),'255\n')
        self.call('set','-20');self.assertEqual(self.light.read_text(),'0\n')

    def test_event_watch_config_external_brightness_idle_and_shutdown(self):
        p=subprocess.Popen([str(self.binary),'watch'],env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        def wait_value(path,value):
            deadline=time.monotonic()+2
            while time.monotonic()<deadline:
                if path.read_text()==value:return
                time.sleep(.01)
            self.fail('Event was not reconciled: '+str(path))
        try:
            wait_value(self.touch,'1\n')
            time.sleep(.05)
            before=self.trace.read_text()
            self.light.write_text('90\n');wait_value(self.touch,'0\n')
            replacement=self.root/'new';replacement.write_text('0\n');replacement.replace(self.setting)
            wait_value(self.touch,'1\n')
            before=self.trace.read_text();time.sleep(.15);self.assertEqual(self.trace.read_text(),before)
        finally:
            p.terminate();out,err=p.communicate(timeout=3);self.assertEqual(p.returncode,0,err)

    def output_helper(self):
        helper=self.root/'usr/libexec/e5-infoscreen/output-power';helper.parent.mkdir(parents=True)
        helper.write_text('#!/bin/sh\necho "output=$1" >> "$SCREEN_POWER_TRACE"\nexit "${OUTPUT_RESULT:-0}"\n')
        helper.chmod(0o755)

    def test_compositor_off_after_backlight_and_on_before_light_or_touch(self):
        self.output_helper()
        self.call('set','120');self.trace.write_text('')
        self.call('set','0');self.call('set','120')
        self.assertEqual(self.trace.read_text().splitlines(),[
            'inhibited=1','brightness=0','output=off',
            'output=on','inhibited=0','brightness=120'])

    def test_external_brightness_and_restart_reconcile_output(self):
        self.output_helper()
        self.call('sync');self.light.write_text('90\n');self.call('sync')
        self.assertEqual([x for x in self.trace.read_text().splitlines() if x.startswith('output=')],['output=off','output=on'])

    def test_no_compositor_keeps_old_behavior_but_failure_does_not_light_panel(self):
        self.output_helper();self.env['OUTPUT_RESULT']='3'
        self.call('set','120');self.assertEqual(self.light.read_text(),'120\n')
        self.call('set','0');self.env['OUTPUT_RESULT']='1'
        self.call('set','120',ok=False)
        self.assertEqual(self.light.read_text(),'0\n')
        self.env['OUTPUT_RESULT']='0';self.call('set','120')
        self.assertEqual(self.light.read_text(),'120\n')

    def test_concurrent_requests_remain_serialized_with_output_rpc(self):
        self.output_helper()
        levels=['120','0']*12
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda level:self.call('set',level),levels))
        self.call('set','120')
        self.assertEqual(self.light.read_text(),'120\n')
        self.assertEqual(self.touch.read_text(),'0\n')
        trace=self.trace.read_text().splitlines()
        self.assertEqual(trace[-1] if trace[-1].startswith('output=') else 'output=on','output=on')

    def test_screen_update_refreshes_only_replaced_running_monitor(self):
        installed=self.root/'usr/libexec/t551m-screen-power';installed.parent.mkdir(parents=True)
        installed.write_bytes(self.binary.read_bytes());installed.chmod(0o755)
        init=self.root/'power-init';log=self.root/'service.log'
        init.write_text('#!/bin/sh\necho "$1" >> "$SERVICE_LOG"\n[ "$1" != running ] || exit "${SERVICE_RUNNING:-0}"\n')
        init.chmod(0o755)
        service=(SOURCE.parent.parent/'base/service').read_text()
        start=service.index('start_service() {')
        service=service[start:service.index('\n}\n',start)+3]
        service=service.replace('/usr/libexec/t551m-screen-power',str(installed)).replace('/etc/init.d/t551m-screen-power',str(init))
        prelude='config_load() { :; }; config_get_bool() { enabled=0; }; pidof() { echo "$MONITOR_PID"; }; logger() { :; };\n'
        p=subprocess.Popen([str(installed),'watch'],env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        env=dict(self.env,MONITOR_PID=str(p.pid),SERVICE_LOG=str(log))
        try:
            subprocess.run(['sh','-ec',prelude+service+'\nstart_service'],env=env,check=True)
            self.assertFalse(log.exists(),'Normal UI restart must leave the monitor alone')
            replacement=installed.with_suffix('.new');replacement.write_bytes(self.binary.read_bytes());replacement.chmod(0o755);replacement.replace(installed)
            subprocess.run(['sh','-ec',prelude+service+'\nstart_service'],env=env,check=True)
            self.assertEqual(log.read_text().splitlines(),['running','restart'])
            log.write_text('');env['SERVICE_RUNNING']='1'
            subprocess.run(['sh','-ec',prelude+service+'\nstart_service'],env=env,check=True)
            self.assertEqual(log.read_text().splitlines(),['running'],'Do not start a stopped service')
        finally:
            p.terminate();out,err=p.communicate(timeout=3);self.assertEqual(p.returncode,0,err)

    def test_service_start_does_not_contact_retiring_compositor(self):
        # Execute the real service body with enabled UI and an old session
        # marker. procd may still be taking down its previous compositor.
        service=(SOURCE.parent.parent/'base/service').read_text()
        start=service.index('start_service() {')
        service=service[start:service.index('\n}\n',start)+3]
        helper=self.root/'power-command';log=self.root/'service-power.log'
        helper.write_text('#!/bin/sh\necho "$*" >> "$POWER_COMMAND_LOG"\nexit 1\n')
        helper.chmod(0o755)
        service=service.replace('/usr/libexec/t551m-screen-power',str(helper))
        service=service.replace('/usr/libexec/e5-infoscreen/plugin','true')
        (self.root/'tmp/run/e5-infoscreen/display').write_text('wayland-old\n')
        prelude='''
config_load() { :; }
config_get_bool() { enabled=1; }
config_get() { level=120; }
pidof() { return 1; }
procd_open_instance() { :; }
procd_set_param() { :; }
procd_close_instance() { :; }
'''
        result=subprocess.run(['sh','-ec',prelude+service+'\nstart_service'],
                              env=dict(self.env,POWER_COMMAND_LOG=str(log)),capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertFalse(log.exists(),'Service start must defer brightness to the new Cage client')

    def test_session_unpublishes_socket_before_compositor_teardown(self):
        source=(SOURCE.parent.parent/'base/session').read_text()
        start=source.index('on_term() {')
        stop=source.index('\n}',start)+2
        runtime=self.root/'tmp/run/e5-infoscreen'
        (runtime/'display').write_text('wayland-old\n')
        marker=self.root/'teardown.log'
        prelude='''
kill() { test ! -e "$XDG_RUNTIME_DIR/display" || exit 11; echo kill >> "$TEARDOWN_LOG"; }
stop_clients() { test ! -e "$XDG_RUNTIME_DIR/display" || exit 12; echo clients >> "$TEARDOWN_LOG"; }
CAGE=99999
'''
        result=subprocess.run(['sh','-ec',prelude+source[start:stop]+'\non_term'],
                              env=dict(self.env,XDG_RUNTIME_DIR=str(runtime),TEARDOWN_LOG=str(marker)),
                              capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(marker.read_text().splitlines(),['kill','clients'])

    def test_compositor_session_publish_triggers_sync_without_backlight_change(self):
        self.output_helper()
        p=subprocess.Popen([str(self.binary),'watch'],env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        def wait_for(condition):
            deadline=time.monotonic()+2
            while not condition():
                if time.monotonic()>deadline:self.fail('No compositor session reconciliation')
                time.sleep(.01)
        try:
            wait_for(lambda:self.trace.exists() and 'output=off\n' in self.trace.read_text())
            time.sleep(.05);before=self.trace.read_text()
            (self.root/'tmp/run/e5-infoscreen/display').write_text('wayland-1\n')
            wait_for(lambda:self.trace.read_text()!=before)
            self.assertEqual(self.light.read_text(),'0\n')
            before=self.trace.read_text();time.sleep(.15)
            self.assertEqual(self.trace.read_text(),before,'Session reconciliation must settle back to event wait')
        finally:
            p.terminate();out,err=p.communicate(timeout=3);self.assertEqual(p.returncode,0,err)


if __name__=='__main__':unittest.main()
