// SPDX-License-Identifier: MIT
/* Observe one complete scanout before lighting a resumed panel. These are
 * read/wait ioctls: the compositor keeps DRM master and all modeset ownership. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <xf86drm.h>
#include <xf86drmMode.h>
#include "screen-frame.h"

#ifndef SCREEN_FRAME_SYSFS
#define SCREEN_FRAME_SYSFS "/sys/class/drm"
#endif
#ifndef SCREEN_FRAME_DEV
#define SCREEN_FRAME_DEV "/dev/dri"
#endif

static int wait_card(int fd, unsigned int connector_id)
{
    drmModeRes *res = drmModeGetResources(fd);
    drmModeConnector *connector = drmModeGetConnectorCurrent(fd, connector_id);
    drmModeEncoder *encoder = connector && connector->encoder_id ?
        drmModeGetEncoder(fd, connector->encoder_id) : NULL;
    int result = -1;
    if (res && connector && encoder && connector->connection == DRM_MODE_CONNECTED) {
        for (int i = 0; i < res->count_crtcs; i++) {
            if (res->crtcs[i] != encoder->crtc_id) continue;
            drmVBlank blank = {0};
            blank.request.type = _DRM_VBLANK_RELATIVE |
                ((unsigned int)i << _DRM_VBLANK_HIGH_CRTC_SHIFT);
            blank.request.sequence = 1;
            result = drmWaitVBlank(fd, &blank);
            break;
        }
    }
    int saved = errno;
    if (encoder) drmModeFreeEncoder(encoder);
    if (connector) drmModeFreeConnector(connector);
    if (res) drmModeFreeResources(res);
    errno = saved;
    return result;
}

int screen_frame_wait(const char *head)
{
    char pattern[512], path[512];
    glob_t nodes = {0};
    if (!head || strchr(head, '/') || strstr(head, "..") ||
        snprintf(pattern, sizeof(pattern), SCREEN_FRAME_SYSFS "/card[0-9]*-%s", head) >= (int)sizeof(pattern)) {
        errno = EINVAL;
        return -1;
    }
    if (glob(pattern, 0, NULL, &nodes)) {
        globfree(&nodes);
        errno = ENODEV;
        return -1;
    }
    int result = -1, saved = ENODEV;
    for (size_t i = 0; i < nodes.gl_pathc; i++) {
        unsigned int id;
        if (snprintf(path, sizeof(path), "%s/connector_id", nodes.gl_pathv[i]) >= (int)sizeof(path)) continue;
        FILE *f = fopen(path, "r");
        if (!f) continue;
        int valid = fscanf(f, "%u", &id) == 1;
        fclose(f);
        if (!valid) continue;
        const char *card = strrchr(nodes.gl_pathv[i], '/') + 1;
        const char *dash = strchr(card, '-');
        if (!dash || snprintf(path, sizeof(path), SCREEN_FRAME_DEV "/%.*s", (int)(dash-card), card) >= (int)sizeof(path)) continue;
        int fd = open(path, O_RDWR | O_CLOEXEC);
        if (fd < 0) { saved = errno; continue; }
        errno = ENODEV;
        result = wait_card(fd, id);
        saved = errno;
        close(fd);
        if (result == 0) break;
    }
    globfree(&nodes);
    errno = saved;
    return result;
}
