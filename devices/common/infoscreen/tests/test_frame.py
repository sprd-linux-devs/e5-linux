"""Run the actual first-frame helper with DRM responses and temporary device files."""
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='screen-frame-') as tmp:
    root = Path(tmp)
    sysfs = root / 'sysfs'
    node = sysfs / 'card2-DSI-1'
    node.mkdir(parents=True)
    (node / 'connector_id').write_text('45\n')
    devices = root / 'dev'
    devices.mkdir()
    (devices / 'card2').write_bytes(b'not-a-real-device')
    (root / 'xf86drm.h').write_text('''
#include <stdint.h>
typedef union { struct {unsigned int type,sequence;unsigned long signal;} request; } drmVBlank;
#define _DRM_VBLANK_RELATIVE 1
#define _DRM_VBLANK_HIGH_CRTC_SHIFT 1
int drmWaitVBlank(int,drmVBlank*);
''')
    (root / 'xf86drmMode.h').write_text('''
#include <stdint.h>
#define DRM_MODE_CONNECTED 1
typedef struct {int count_crtcs;uint32_t *crtcs;} drmModeRes;
typedef struct {uint32_t encoder_id;int connection;} drmModeConnector;
typedef struct {uint32_t crtc_id;} drmModeEncoder;
drmModeRes *drmModeGetResources(int);
drmModeConnector *drmModeGetConnectorCurrent(int,uint32_t);
drmModeEncoder *drmModeGetEncoder(int,uint32_t);
void drmModeFreeResources(drmModeRes*);
void drmModeFreeConnector(drmModeConnector*);
void drmModeFreeEncoder(drmModeEncoder*);
''')
    stub = root / 'drm.c'
    stub.write_text('''
#include <assert.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include "xf86drm.h"
#include "xf86drmMode.h"
#include "screen-frame.h"
static int mode,allocs,frees,waits;
static uint32_t crtcs[]={101,102};
static drmModeRes res={2,crtcs};
static drmModeConnector connector={202,DRM_MODE_CONNECTED};
static drmModeEncoder encoder={102};
drmModeRes *drmModeGetResources(int fd) {
 assert(fd>=0);if(mode==1)return NULL;allocs++;return &res;
}
drmModeConnector *drmModeGetConnectorCurrent(int fd,uint32_t id) {
 assert(fd>=0 && id==45);allocs++;return &connector;
}
drmModeEncoder *drmModeGetEncoder(int fd,uint32_t id) {
 assert(fd>=0 && id==202);if(mode==3)return NULL;allocs++;return &encoder;
}
void drmModeFreeResources(drmModeRes *p) {assert(p==&res);frees++;}
void drmModeFreeConnector(drmModeConnector *p) {assert(p==&connector);frees++;}
void drmModeFreeEncoder(drmModeEncoder *p) {assert(p==&encoder);frees++;}
int drmWaitVBlank(int fd,drmVBlank *v) {
 assert(fd>=0);assert(v->request.sequence==1);
 assert(v->request.type==(_DRM_VBLANK_RELATIVE|(1<<_DRM_VBLANK_HIGH_CRTC_SHIFT)));
 waits++;if(mode==5){errno=EIO;return -1;}return 0;
}
int main(int argc,char **argv) {
 assert(argc==2);mode=atoi(argv[1]);
 if(mode==2)connector.connection=2;
 if(mode==4)encoder.crtc_id=999;
 const char *name=mode==7?"../DSI-1":"DSI-1";
 int result=screen_frame_wait(name),saved=errno;
 assert(allocs==frees);
 if(mode==0) {assert(result==0 && waits==1);}
 else if(mode==5) {assert(result==-1 && waits==1 && saved==EIO);}
 else {assert(result==-1 && waits==0);}
 if(mode==7)assert(saved==EINVAL && !allocs);
 return 0;
}
''')
    binary = root / 'frame'
    native = HERE.parent / 'native'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(root), '-I' + str(native),
                    '-DSCREEN_FRAME_SYSFS="' + str(sysfs) + '"',
                    '-DSCREEN_FRAME_DEV="' + str(devices) + '"',
                    str(native / 'screen-frame.c'), str(stub), '-o', str(binary)], check=True)
    for case in range(6):
        subprocess.run([str(binary), str(case)], check=True)
    subprocess.run([str(binary), '7'], check=True)
    (node / 'connector_id').unlink()
    subprocess.run([str(binary), '6'], check=True)
    assert (devices / 'card2').read_bytes() == b'not-a-real-device'
    print('PASS: actual C first-frame wait, six DRM cases, missing/invalid target, correct CRTC and cleanup; no modesetting or writes')
