/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef SPRD_TOUCH_DISPLAY_H
#define SPRD_TOUCH_DISPLAY_H
#include <linux/mutex.h>
#include <linux/notifier.h>
#include <linux/input/sprd_touch_panel.h>

/* Display blank and system PM are independent owners. Run the chip's native
 * transition once, after both owners allow it; preserve an error for retry.
 * No input enable/disable here: the user's inhibited setting belongs to input.
 */
struct sprd_touch_display {
	struct mutex lock;
	struct notifier_block notifier;
	void *data;
	int (*set_active)(void *data, bool active);
	bool panel_on, system_asleep, active;
};

static inline int sprd_touch_display_change(struct sprd_touch_display *power,
					   bool system, bool value)
{
	bool active;
	int ret = 0;

	mutex_lock(&power->lock);
	if (system)
		power->system_asleep = value;
	else
		power->panel_on = value;
	active = power->panel_on && !power->system_asleep;
	if (active != power->active) {
		ret = power->set_active(power->data, active);
		if (!ret)
			power->active = active;
	}
	mutex_unlock(&power->lock);
	return ret;
}

static inline int sprd_touch_display_notify(struct notifier_block *nb,
					    unsigned long on, void *unused)
{
	struct sprd_touch_display *power = container_of(nb, struct sprd_touch_display, notifier);

	return notifier_from_errno(sprd_touch_display_change(power, false, !!on));
}

static inline void sprd_touch_display_unregister(void *data)
{
	struct sprd_touch_display *power = data;

	sprd_touch_panel_unregister(&power->notifier);
	/* Native devm cleanup expects the probe-time supply/IRQ balance. */
	sprd_touch_display_change(power, true, false);
	sprd_touch_display_change(power, false, true);
}

static inline int sprd_touch_display_register(struct sprd_touch_display *power,
					     void *data,
					     int (*set_active)(void *, bool))
{
	int ret;

	mutex_init(&power->lock);
	power->data = data;
	power->set_active = set_active;
	power->system_asleep = false;
	power->active = power->panel_on = true; /* probe already initialized chip */
	power->notifier.notifier_call = sprd_touch_display_notify;
	/* Hold our state lock across subscribing and reading the initial state:
	 * a concurrent panel event must not be overwritten by an older snapshot.
	 */
	mutex_lock(&power->lock);
	ret = sprd_touch_panel_register(&power->notifier);
	if (ret) {
		mutex_unlock(&power->lock);
		return ret;
	}
	power->panel_on = sprd_touch_panel_active();
	if (!power->panel_on) {
		ret = power->set_active(data, false);
		if (!ret)
			power->active = false;
	}
	mutex_unlock(&power->lock);
	if (ret)
		sprd_touch_display_unregister(power);
	return ret;
}
#endif
