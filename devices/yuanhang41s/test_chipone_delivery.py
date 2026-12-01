#!/usr/bin/env python3
"""Real preparer/converter regressions; synthetic unit data, no device access."""
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TOP = HERE.parents[1]


class Delivery(unittest.TestCase):
    def test_kernel_staging_introduction_and_repeat(self):
        stage = runpy.run_path(str(HERE / 'touch.py'))['apply']
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for file in ('Makefile', 'Kconfig'):
                dest = root / 'drivers/input/touchscreen' / file
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text('# existing platform\n')
            for _ in range(2):
                stage(root)
                base = root / 'drivers/input/touchscreen'
                self.assertEqual((base / 'Makefile').read_text().count('CONFIG_TOUCHSCREEN_YH41S_CHIPONE'), 1)
                self.assertEqual((base / 'st7123.c').read_bytes(), (HERE / 'st7123.c').read_bytes())
                for source in (HERE / 'chipone').rglob('*'):
                    if source.is_file() and (source.suffix in ('.c', '.h', '.bin') or source.name == 'Makefile'):
                        self.assertEqual((base / 'yuanhang41s-chipone' / source.relative_to(HERE / 'chipone')).read_bytes(), source.read_bytes())
                self.assertEqual((root/'include/linux/input/yuanhang41s-panel.h').read_bytes(), (HERE/'touch-panel.h').read_bytes())

    def test_magisk_converter_uses_own_optional_touch_files(self):
        convert = runpy.run_path(str(TOP/'openwrt/bundle/magisk-firmware.py'))['convert']
        def tools(path):
            name = Path(path).name
            if name == 'sprd-bt-config.py':
                return {'PSKEY_LEN':8, 'RF_LEN':8, 'parse':lambda p:None, 'pack':lambda *args:b'own BT'}
            if name == 'vbc-profile.py':
                return {'build':lambda p:(Path(p).stem, b'own audio')}
            if name == 'yuanhang41s-audio-routes.py':
                return {'generate':lambda *args:('own route',25)}
            raise AssertionError(path)
        for panel in ('sitronix_st7123_huaying', 'chipone_icnl9911c2_tongxingda', 'chipone_icnl9911c2_easyquick'):
            with self.subTest(panel=panel), tempfile.TemporaryDirectory() as directory:
                root=Path(directory);raw=root/'raw';raw.mkdir()
                for name in ('wcnmodem.bin','aw883xx_acf.bin','wifi_board_config.ini','btmac.txt',
                             'bt_configure_pskey.ini','bt_configure_rf.ini','audio_route.xml','audio_pga.xml'):
                    (raw/name).write_bytes(b'own unit')
                (raw/'btmac.txt').write_text('02:11:22:33:44:55')
                (raw/'android-bootargs').write_text('x=1 lcd_name=lcd_'+panel+'_mipi_hdplus y=2')
                (raw/'l_agdsp_a.img').write_bytes(b'SharkL5_AUD'.ljust(6291456,b'\0'))
                touch = 'sitronix_firmware_huaying.dump' if panel.startswith('sitronix') else 'chipone_firmware_'+panel.rsplit('_',1)[1]+'.bin'
                (raw/touch).write_bytes(b'own selected touch')
                with patch('runpy.run_path', side_effect=tools):
                    convert(raw,root/'out',root/'tools','test-ssid','yuanhang41s')
                fw=root/'out/lib/firmware'
                self.assertEqual((fw/touch).read_bytes(),b'own selected touch')
                self.assertEqual((fw/'sitronix/st7123.bin').is_symlink(), panel.startswith('sitronix'))
                # Chipone works even without a collected blob: matching defaults
                # are image-owned builtin firmware, not another unit's calibration.
                if panel.startswith('chipone'):
                    (raw/touch).unlink()
                    with patch('runpy.run_path', side_effect=tools):
                        convert(raw,root/'fallback',root/'tools','test-ssid','yuanhang41s')
                else:
                    (raw/touch).unlink()
                    with patch('runpy.run_path', side_effect=tools), self.assertRaises(FileNotFoundError):
                        convert(raw,root/'missing',root/'tools','test-ssid','yuanhang41s')


if __name__ == '__main__':
    unittest.main()
