/* SPDX-License-Identifier: GPL-2.0-only */
/* P720S20 describes VBUS on the DWC3 glue, but not on its CC provider. */
static struct extcon_dev *cx60_vbus_provider(struct device *dev)
{
	struct device_node *glue, *cc, *gpio;
	struct extcon_dev *edev;

	if (of_property_present(dev->of_node, "extcon"))
		return extcon_get_edev_by_phandle(dev, 0);

	for_each_compatible_node(glue, NULL, "sprd,qogirn6pro-dwc3") {
		if (!of_device_is_available(glue))
			continue;
		cc = of_parse_phandle(glue, "extcon", 1);
		if (cc != dev->of_node) {
			of_node_put(cc);
			continue;
		}
		of_node_put(cc);
		gpio = of_parse_phandle(glue, "extcon", 0);
		of_node_put(glue);
		edev = NULL;
		if (of_device_is_available(gpio) &&
		    of_device_is_compatible(gpio, "linux,extcon-usb-gpio"))
			edev = extcon_find_edev_by_node(gpio);
		of_node_put(gpio);
		return edev;
	}
	return NULL;
}

/* The GPIO notifier is atomic. Sample the level in the existing CC worker. */
static int cx60_vbus_notify(struct notifier_block *nb, unsigned long event, void *data)
{
	struct sc27xx_typec *sc = container_of(nb, struct sc27xx_typec, vbus_nb);

	if (!event)
		WRITE_ONCE(sc->power_lost, true);
	sc27xx_external_vbus_queue(sc);
	return NOTIFY_OK;
}

/* Called with policy_lock held. Only a successful manual write or an
 * automatic transition can transfer ownership of the temporary UFP mode.
 */
static unsigned long cx60_dock_step(struct sc27xx_typec *sc, bool busy,
				    bool unknown, bool enumerated, bool detached)
{
	struct cx60_dock *dock = &sc->dock;
	bool powered = sc->vbus_dev && extcon_get_state(sc->vbus_dev, EXTCON_USB) > 0;
	unsigned long now = jiffies;
	int ret;

	if (detached || !powered) {
		dock->blocked = false;
		dock->waiting = false;
	}
	if (dock->active) {
		if (!powered || detached || busy || sc->partner_connected || dock->restoring)
			goto restore;
		if (enumerated) {
			dock->waiting = false;
			return 0;
		}
		if (!dock->waiting) {
			/* Allow a downstream reset to finish before dropping the role. */
			dock->deadline = now + msecs_to_jiffies(3000);
			dock->waiting = true;
		}
		if (time_before(now, dock->deadline))
			return dock->deadline - now;
		goto restore;
	}

	/* An Rd plug with pre-existing VBUS cannot safely use local boost.
	 * Without an Rd signature require completed, inconclusive BC1.2.
	 */
	if (!powered || busy || dock->blocked || sc->mode != TYPEC_PORT_DRP ||
	    (sc->partner_connected ? sc->pre_state != SC27XX_ATTACHED_SRC : !unknown)) {
		dock->waiting = false;
		return 0;
	}
	if (!dock->waiting) {
		dock->deadline = now + msecs_to_jiffies(1500);
		dock->waiting = true;
	}
	if (time_before(now, dock->deadline))
		return dock->deadline - now;

	dock->blocked = true;
	ret = sc27xx_policy_set_locked(sc, TYPEC_PORT_UFP, true);
	if (ret) {
		dev_warn(sc->dev, "cannot probe powered OTG: %d\n", ret);
		return 0;
	}
	dock->active = true;
	dock->deadline = jiffies + msecs_to_jiffies(25000);
	return msecs_to_jiffies(25000);

restore:
	ret = sc27xx_policy_set_locked(sc, TYPEC_PORT_DRP, false);
	if (ret) {
		dock->restoring = true;
		dev_warn_ratelimited(sc->dev, "cannot restore DRP: %d\n", ret);
		return msecs_to_jiffies(1000);
	}
	*dock = (struct cx60_dock){ .blocked = powered && !detached };
	return powered && detached ? 1 : 0;
}

unsigned long cx60_typec_update(struct device_node *node, bool busy, bool unknown,
				bool enumerated, bool detached)
{
	struct platform_device *pdev = of_find_device_by_node(node);
	struct sc27xx_typec *sc;
	unsigned long delay = 0;
	bool active;

	if (!pdev)
		return 0;
	device_lock(&pdev->dev);
	sc = platform_get_drvdata(pdev);
	if (sc && !sc->use_pdhub_c2c && !IS_ENABLED(CONFIG_SPRD_TYPEC_TCPM)) {
		mutex_lock(&sc->policy_lock);
		active = sc->dock.active;
		detached |= xchg(&sc->power_lost, false);
		delay = cx60_dock_step(sc, busy, unknown, enumerated, detached);
		if (active != sc->dock.active)
			sc27xx_external_vbus_queue(sc);
		mutex_unlock(&sc->policy_lock);
	}
	device_unlock(&pdev->dev);
	put_device(&pdev->dev);
	return delay;
}
EXPORT_SYMBOL_GPL(cx60_typec_update);
