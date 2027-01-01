/* SPDX-License-Identifier: GPL-2.0-only */
#include <linux/usb.h>

/* Each roothub has one downstream port on this controller. Ignore the
 * roothubs themselves, devices behind hubs, and unrelated controllers.
 */
static int cx60_usb_notify(struct notifier_block *nb, unsigned long event, void *data)
{
	struct sprd_dwc3_role *r = container_of(nb, struct sprd_dwc3_role, usb_nb);
	struct usb_device *udev = data;
	struct device *controller;
	int bit;

	if (event != USB_DEVICE_ADD && event != USB_DEVICE_REMOVE)
		return NOTIFY_DONE;
	controller = udev->bus->controller;
	if (!udev->parent || udev->parent->parent || !controller->parent ||
	    controller->parent->of_node != r->child)
		return NOTIFY_DONE;

	bit = udev->speed >= USB_SPEED_SUPER;
	if (event == USB_DEVICE_ADD)
		set_bit(bit, &r->downstream);
	else
		clear_bit(bit, &r->downstream);
	if (!READ_ONCE(r->stopped))
		mod_delayed_work(system_wq, &r->work, 0);
	return NOTIFY_OK;
}

static void cx60_dock_update(struct sprd_dwc3_role *r, struct dwc3 *dwc)
{
	unsigned long delay, flags;
	bool unknown, busy;

	unknown = READ_ONCE(r->phy->chg_state) == USB_CHARGER_PRESENT &&
		  (READ_ONCE(r->phy->flags) & CHARGER_DETECT_DONE) &&
		  READ_ONCE(r->phy->chg_type) == UNKNOWN_TYPE;
	spin_lock_irqsave(&dwc->lock, flags);
	busy = r->enabled || dwc->connected;
	spin_unlock_irqrestore(&dwc->lock, flags);
	delay = cx60_typec_update(r->typec_node, busy, unknown,
				  r->external_host && READ_ONCE(r->downstream), false);
	/* A concurrent power/CC notification must win over this deadline. */
	if (delay && !READ_ONCE(r->stopped))
		queue_delayed_work(system_wq, &r->work, delay);
}
