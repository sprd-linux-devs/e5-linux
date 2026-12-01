/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef YUANHANG41S_TOUCH_PANEL_H
#define YUANHANG41S_TOUCH_PANEL_H
#include <linux/string.h>

enum yh41s_panel { YH41S_UNKNOWN, YH41S_SITRONIX, YH41S_TONGXINGDA, YH41S_EASYQUICK,
	YH41S_OTHER_CHIPONE };

/* Stock DT lists every touch compatible. LK's actual panel label selects
 * the fitted controller and panel-specific RAM image, even with CMDLINE_FORCE.
 */
static inline enum yh41s_panel yh41s_touch_panel(const char *args)
{
	const char *name;
	size_t len;

	if (!args)
		return YH41S_UNKNOWN;
	name = strstr(args, "lcd_name=");
	if (!name)
		return YH41S_UNKNOWN;
	name += strlen("lcd_name=");
	len = strcspn(name, " \t\n");
	if (strnstr(name, "st7123", len))
		return YH41S_SITRONIX;
	if (!strnstr(name, "chipone", len))
		return YH41S_UNKNOWN;
	if (strnstr(name, "tongxingda", len))
		return YH41S_TONGXINGDA;
	if (strnstr(name, "easyquick", len))
		return YH41S_EASYQUICK;
	return YH41S_OTHER_CHIPONE;
}
#endif
