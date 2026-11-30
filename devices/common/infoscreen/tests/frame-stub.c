// SPDX-License-Identifier: MIT
/* Wayland protocol tests exercise frame-ready success/failure separately from
 * the real DRM helper's own C fixture; no display device is opened here. */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int screen_frame_wait(const char *head)
{
    char path[512], control[64] = {0};
    const char *root = getenv("XDG_RUNTIME_DIR");
    snprintf(path, sizeof(path), "%s/frames", root);
    FILE *f = fopen(path, "a");
    if (!f) return -1;
    fprintf(f, "%s\n", head);
    fclose(f);
    snprintf(path, sizeof(path), "%s/control", root);
    f = fopen(path, "r");
    if (f) { (void)fgets(control, sizeof(control), f); fclose(f); }
    if (!strncmp(control, "frame-fail", 10)) { errno = EIO; return -1; }
    return 0;
}
