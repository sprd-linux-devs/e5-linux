#!/usr/bin/env python3
"""Exercise actual E5 diff generation/apply/rollback with real new module bytes.

Small synthetic ext4 fixtures and regular-file boot partitions only. No device,
mount or production rootfs duplication. Use --kernel with the registered output.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

TOP = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(TOP/'installer'), str(TOP/'installer/tests')]
from backend.ota_package import analyze
from backend.ota_engine import Engine, Patch
from test_ota_full import boot_image
from boot import layout, archives, entries


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel',type=Path,required=True)
    args=parser.parse_args()
    kernel=args.kernel
    release=(kernel/'kernel.release').read_text().strip()
    module=(kernel/'modules/chipone_tddi.ko').read_bytes()
    image=(kernel/'Image.lk').read_bytes()
    with tempfile.TemporaryDirectory(prefix='chipone-ota-', dir='/home/kano/openwrt-build/tmp') as directory:
        base=Path(directory); live=base/'live'
        for version in (1,2,3):
            dest=base/str(version); source=dest/'root'; files=dest/'files'
            files.mkdir(parents=True)
            values={'etc/e5/device-profile':b'yuanhang41s\n',
                    'etc/config/wireless':b'factory WiFi',
                    'lib/modules/'+release+'/st7123.ko':b'unchanged old module'}
            if version>1:
                values['lib/modules/'+release+'/chipone_tddi.ko']=module
                values['etc/modules.d/62-chipone-tddi']=(b'# refresh\n' if version==3 else b'')+b'chipone_tddi\n'
            for name,data in values.items():
                p=source/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
            info={'profile':'yuanhang41s','image_version':'yh41s-test-r'+str(version),
                  'kernel_release':release,'openwrt':'25.12.5'}
            (source/'etc/e5/release.json').write_text(json.dumps(info))
            if version==1:
                shutil.copytree(source,live)
            ext4=dest/'fixture.ext4'
            subprocess.run(['mke2fs','-q','-t','ext4','-F','-d',str(source),str(ext4),'16M'],check=True,capture_output=True)
            with ext4.open('rb') as src,gzip.open(files/'openwrt.ext4.gz','wb') as out:
                shutil.copyfileobj(src,out)
            ext4.unlink()
            boot=boot_image('b',kernel=image if version>1 else b'previous-kernel',extra={
                'linux-modules/chipone_tddi.ko':(module,stat.S_IFREG|0o644)} if version>1 else None)
            (files/'boot.img').write_bytes(boot)
            (files/'device-profile.json').write_text(json.dumps({'profile':'yuanhang41s'}))
            (files/'RELEASE.json').write_text(json.dumps(info))
            (files/'SHA256SUMS').write_text(''.join(hashlib.sha256((files/n).read_bytes()).hexdigest()+'  files/'+n+'\n' for n in ('boot.img','openwrt.ext4.gz')))
        bootdir=live/'dev/block/by-name';bootdir.mkdir(parents=True)
        original=boot_image('a',kernel=b'previous-kernel')
        (bootdir/'boot_a').write_bytes(original)
        (bootdir/'boot_b').write_bytes(b'ANDROID UNCHANGED')
        (live/'etc/e5/linux-slot').write_text('a\n')
        (live/'etc/config/wireless').write_bytes(b'own SSID/password')
        config=live/'etc/e5-infoscreen/ui.json';config.parent.mkdir();config.write_bytes(b'own scaling and wallpaper')
        engine=Engine(live)
        for old,new in ((1,2),(2,3)):
            output=base/f'{old}-{new}.ota'
            analyze(base/str(old),base/str(new),output)
            with Patch(output) as patch:
                engine.apply(patch)
            assert (live/'lib/modules'/release/'chipone_tddi.ko').read_bytes()==module
            assert (live/'etc/modules.d/62-chipone-tddi').read_bytes().endswith(b'chipone_tddi\n')
            assert (live/'etc/config/wireless').read_bytes()==b'own SSID/password'
            assert config.read_bytes()==b'own scaling and wallpaper'
            assert (bootdir/'boot_b').read_bytes()==b'ANDROID UNCHANGED'
            incoming=(bootdir/'boot_a').read_bytes()
            assert incoming[4096:4096+len(image)]==image
            start,size,*_=layout(incoming,'e5')
            payload={name:data for raw in archives(incoming[start:start+size]) for name,data,_ in entries(raw)}
            assert payload['linux-modules/chipone_tddi.ko']==module
            print(f'Actual E5 OTA {old}->{new}: kernel/early+root module/autoload delivered; WiFi/scaling preserved',flush=True)
            assert engine.rollback_check()['available']
            subprocess.run([sys.executable,str(TOP/'installer/runtime/luci-app-unisoc-ota/root/usr/lib/unisoc-ota/engine.py'),
                            'rollback','--root',str(live)],check=True,capture_output=True)
            if old==1:
                assert (bootdir/'boot_a').read_bytes()==original
                assert not (live/'lib/modules'/release/'chipone_tddi.ko').exists()
                assert not (live/'etc/modules.d/62-chipone-tddi').exists()
                with Patch(output) as patch:
                    engine.apply(patch)
            else:
                assert (live/'etc/modules.d/62-chipone-tddi').read_bytes()==b'chipone_tddi\n'
                assert (live/'lib/modules'/release/'chipone_tddi.ko').read_bytes()==module
            assert config.read_bytes()==b'own scaling and wallpaper'
            print(f'Actual E5 OTA {new}->{old} rollback: boot/modules/configuration restored',flush=True)


if __name__=='__main__':
    main()
