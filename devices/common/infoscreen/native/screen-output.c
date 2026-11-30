// SPDX-License-Identifier: MIT
/* Ask the compositor which owns DRM to stop/resume the built-in panel. Never
 * acquire DRM master, reset a driver, or change an external monitor. Cage 0.2
 * exposes output-management, not output-power-management. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wayland-client.h>
#include "wlr-output-management-client.h"
#include "screen-frame.h"

struct mode {
    struct mode *next;
    struct zwlr_output_mode_v1 *proxy;
    int width, height, refresh;
    bool preferred, removed;
};
struct head {
    struct head *next;
    struct zwlr_output_head_v1 *proxy;
    struct mode *modes, *current;
    char *name;
    int enabled, x, y, transform;
    int custom_width, custom_height, custom_refresh;
    wl_fixed_t scale;
    bool removed;
};
struct state {
    struct zwlr_output_manager_v1 *manager;
    struct head *heads;
    uint32_t serial;
    bool snapshot, finished, complete, success;
};

static bool panel(const struct head *h) {
    return h->name && (!strncmp(h->name, "DSI-", 4) ||
                       !strncmp(h->name, "DPI-", 4) ||
                       !strncmp(h->name, "LVDS-", 5));
}
static void mode_size(void *data, struct zwlr_output_mode_v1 *p, int32_t w, int32_t h) {
    (void)p;
    struct mode *m = data;
    m->width = w; m->height = h;
}
static void mode_refresh(void *data, struct zwlr_output_mode_v1 *p, int32_t refresh) {
    (void)p; ((struct mode *)data)->refresh = refresh;
}
static void mode_preferred(void *data, struct zwlr_output_mode_v1 *p) {
    (void)p; ((struct mode *)data)->preferred = true;
}
static void mode_finished(void *data, struct zwlr_output_mode_v1 *p) {
    (void)p; ((struct mode *)data)->removed = true;
}
static const struct zwlr_output_mode_v1_listener mode_listener = {
    .size = mode_size, .refresh = mode_refresh,
    .preferred = mode_preferred, .finished = mode_finished,
};
static void head_name(void *data, struct zwlr_output_head_v1 *p, const char *name) {
    (void)p;
    struct head *h = data;
    free(h->name); h->name = strdup(name);
}
static void head_description(void *data, struct zwlr_output_head_v1 *p, const char *s) {
    (void)data; (void)p; (void)s;
}
static void head_physical(void *data, struct zwlr_output_head_v1 *p, int32_t w, int32_t h) {
    (void)data; (void)p; (void)w; (void)h;
}
static void head_mode(void *data, struct zwlr_output_head_v1 *p, struct zwlr_output_mode_v1 *proxy) {
    (void)p;
    struct head *h = data;
    struct mode *m = calloc(1, sizeof(*m));
    if (!m) exit(1);
    m->proxy = proxy; m->next = h->modes; h->modes = m;
    zwlr_output_mode_v1_add_listener(proxy, &mode_listener, m);
}
static void head_enabled(void *data, struct zwlr_output_head_v1 *p, int32_t enabled) {
    (void)p;
    struct head *h = data;
    h->enabled = enabled;
    if (!enabled) h->current = NULL;
}
static void head_current(void *data, struct zwlr_output_head_v1 *p, struct zwlr_output_mode_v1 *proxy) {
    (void)p;
    struct head *h = data;
    h->current = NULL;
    for (struct mode *m = h->modes; m; m = m->next)
        if (m->proxy == proxy && !m->removed) h->current = m;
}
static void head_position(void *data, struct zwlr_output_head_v1 *p, int32_t x, int32_t y) {
    (void)p;
    struct head *h = data;
    h->x = x; h->y = y;
}
static void head_transform(void *data, struct zwlr_output_head_v1 *p, int32_t transform) {
    (void)p; ((struct head *)data)->transform = transform;
}
static void head_scale(void *data, struct zwlr_output_head_v1 *p, wl_fixed_t scale) {
    (void)p; ((struct head *)data)->scale = scale;
}
static void head_finished(void *data, struct zwlr_output_head_v1 *p) {
    (void)p; ((struct head *)data)->removed = true;
}
static const struct zwlr_output_head_v1_listener head_listener = {
    .name = head_name, .description = head_description, .physical_size = head_physical,
    .mode = head_mode, .enabled = head_enabled, .current_mode = head_current,
    .position = head_position, .transform = head_transform, .scale = head_scale,
    .finished = head_finished,
};
static void manager_head(void *data, struct zwlr_output_manager_v1 *p, struct zwlr_output_head_v1 *proxy) {
    (void)p;
    struct state *s = data;
    struct head *h = calloc(1, sizeof(*h));
    if (!h) exit(1);
    h->proxy = proxy; h->scale = wl_fixed_from_int(1);
    h->next = s->heads; s->heads = h;
    zwlr_output_head_v1_add_listener(proxy, &head_listener, h);
}
static void manager_done(void *data, struct zwlr_output_manager_v1 *p, uint32_t serial) {
    (void)p;
    struct state *s = data;
    s->serial = serial; s->snapshot = true;
}
static void manager_finished(void *data, struct zwlr_output_manager_v1 *p) {
    (void)p; ((struct state *)data)->finished = true;
}
static const struct zwlr_output_manager_v1_listener manager_listener = {
    .head = manager_head, .done = manager_done, .finished = manager_finished,
};
static void global(void *data, struct wl_registry *registry, uint32_t name, const char *interface, uint32_t version) {
    (void)version;
    struct state *s = data;
    if (!strcmp(interface, zwlr_output_manager_v1_interface.name) && !s->manager) {
        s->manager = wl_registry_bind(registry, name, &zwlr_output_manager_v1_interface, 1);
        zwlr_output_manager_v1_add_listener(s->manager, &manager_listener, s);
    }
}
static void global_remove(void *data, struct wl_registry *p, uint32_t name) {
    (void)data; (void)p; (void)name;
}
static const struct wl_registry_listener registry_listener = {
    .global = global, .global_remove = global_remove,
};
static void succeeded(void *data, struct zwlr_output_configuration_v1 *p) {
    (void)p;
    struct state *s = data;
    s->complete = s->success = true;
}
static void failed(void *data, struct zwlr_output_configuration_v1 *p) {
    (void)p; ((struct state *)data)->complete = true;
}
static const struct zwlr_output_configuration_v1_listener config_listener = {
    .succeeded = succeeded, .failed = failed, .cancelled = failed,
};

/* Keep the exact panel mode/placement across disable, whose events clear the
 * current mode. This is volatile compositor-session state, never user config. */
static bool saved(struct head *h, bool write) {
    char file[512];
    if (!h->name || strchr(h->name, '/') || strstr(h->name, "..")) return false;
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    if (!runtime || snprintf(file, sizeof(file), "%s/panel-%s", runtime, h->name) >= (int)sizeof(file)) return false;
    FILE *f = fopen(file, write ? "w" : "r");
    if (!f) return false;
    bool ok = false;
    if (write && h->current) {
        struct mode *m = h->current;
        ok = fprintf(f, "%d %d %d %d %d %d %d\n", m->width, m->height, m->refresh,
                     h->x, h->y, h->transform, h->scale) > 0;
    } else if (!write) {
        int w, height, refresh, x, y, transform, scale;
        if (fscanf(f, "%d %d %d %d %d %d %d", &w, &height, &refresh, &x, &y, &transform, &scale) == 7 &&
            w > 0 && height > 0 && refresh >= 0 && scale > 0 &&
            transform >= 0 && transform <= WL_OUTPUT_TRANSFORM_FLIPPED_270) {
            h->x = x; h->y = y; h->transform = transform; h->scale = scale;
            h->custom_width = w; h->custom_height = height; h->custom_refresh = refresh;
            ok = true;
            for (struct mode *m = h->modes; m; m = m->next)
                if (!m->removed && m->width == w && m->height == height && m->refresh == refresh) {
                    h->current = m;
                    break;
                }
        }
    }
    if (fclose(f)) ok = false;
    return ok;
}
static bool prepare(struct state *s, bool on) {
    for (struct head *h = s->heads; h; h = h->next) {
        if (h->removed) continue;
        if (h->current && h->current->removed) h->current = NULL;
        if (panel(h)) {
            if (!on && h->enabled && !saved(h, true)) return false;
            if (on && !h->enabled && !saved(h, false)) {
                for (struct mode *m = h->modes; m; m = m->next)
                    if (m->preferred && !m->removed) { h->current = m; break; }
            }
        }
        if ((panel(h) ? on : !!h->enabled) && !h->current && !h->custom_width) return false;
    }
    return true;
}
static int ready(struct state *s) {
    for (struct head *h = s->heads; h; h = h->next) {
        if (!h->removed && panel(h) && screen_frame_wait(h->name) < 0) {
            perror("screen-output: panel scanout");
            return 1;
        }
    }
    return 0;
}
static int apply(struct wl_display *display, struct state *s, bool on) {
    bool found = false, changed = false;
    for (struct head *h = s->heads; h; h = h->next)
        if (!h->removed && panel(h)) { found = true; changed |= !!h->enabled != on; }
    if (!found) return 3;
    if (!changed) return on ? ready(s) : 0;
    if (!prepare(s, on)) return 1;
    struct zwlr_output_configuration_v1 *config = zwlr_output_manager_v1_create_configuration(s->manager, s->serial);
    zwlr_output_configuration_v1_add_listener(config, &config_listener, s);
    for (struct head *h = s->heads; h; h = h->next) {
        if (h->removed) continue;
        bool enabled = panel(h) ? on : !!h->enabled;
        if (!enabled) {
            zwlr_output_configuration_v1_disable_head(config, h->proxy);
        } else {
            struct zwlr_output_configuration_head_v1 *c = zwlr_output_configuration_v1_enable_head(config, h->proxy);
            if (h->current)
                zwlr_output_configuration_head_v1_set_mode(c, h->current->proxy);
            else
                zwlr_output_configuration_head_v1_set_custom_mode(c, h->custom_width, h->custom_height, h->custom_refresh);
            zwlr_output_configuration_head_v1_set_position(c, h->x, h->y);
            zwlr_output_configuration_head_v1_set_transform(c, h->transform);
            zwlr_output_configuration_head_v1_set_scale(c, h->scale);
        }
    }
    zwlr_output_configuration_v1_apply(config);
    while (!s->complete && !s->finished)
        if (wl_display_dispatch(display) < 0) break;
    zwlr_output_configuration_v1_destroy(config);
    return s->success ? (on ? ready(s) : 0) : 1;
}
int main(int argc, char **argv) {
    if (argc != 2 || (strcmp(argv[1], "on") && strcmp(argv[1], "off"))) return 2;
    umask(077);
    /* A bounded one-shot RPC. A hung compositor must not hang screen control. */
    signal(SIGALRM, SIG_DFL);
    sigset_t signals;
    sigemptyset(&signals); sigaddset(&signals, SIGALRM);
    sigprocmask(SIG_UNBLOCK, &signals, NULL);
    alarm(3);
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) { perror("screen-output: compositor connection"); return 1; }
    struct state s = {0};
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &registry_listener, &s);
    int rc = 1;
    int roundtrip = wl_display_roundtrip(display);
    if (roundtrip >= 0 && !s.manager) rc = 3;
    if (roundtrip >= 0 && s.manager) {
        while (!s.snapshot && !s.finished)
            if (wl_display_dispatch(display) < 0) break;
        if (s.snapshot && !s.finished) rc = apply(display, &s, !strcmp(argv[1], "on"));
    }
    if (rc) fprintf(stderr, "screen-output: %s not applied (%s)\n", argv[1], rc == 3 ? "no built-in panel" : "compositor rejected or disconnected");
    wl_registry_destroy(registry);
    wl_display_disconnect(display);
    for (struct head *h = s.heads, *next; h; h = next) {
        next = h->next;
        for (struct mode *m = h->modes, *n; m; m = n) { n = m->next; free(m); }
        free(h->name); free(h);
    }
    return rc;
}
