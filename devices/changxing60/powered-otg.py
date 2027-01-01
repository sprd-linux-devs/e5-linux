"""Opt the P720S20 legacy CC and DWC3 pair into powered OTG detection."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def edit(source, old, new):
    if new in source:
        return source
    if source.count(old) != 1:
        raise ValueError('Changxing 60 powered OTG anchor: ' + old[:80])
    return source.replace(old, new, 1)


def typec(source):
    source = edit(source, 'struct sc27xx_typec {', '''struct cx60_dock {
	bool active, waiting, blocked, restoring;
	unsigned long deadline;
};

struct sc27xx_typec {''')
    source = edit(source, 'struct delayed_work external_vbus_work;',
                  'struct delayed_work external_vbus_work;\n\tstruct cx60_dock dock;\n\tbool power_lost;')
    source = edit(source, 'sc->vbus_connect_value = event;',
                  '''sc->vbus_connect_value = event;
	if (!event)
		WRITE_ONCE(sc->power_lost, true);''')
    source = edit(source, 'static int sc27xx_typec_get_vbus_notify(',
                  '#include "powered-otg-typec.h"\n\nstatic int sc27xx_typec_get_vbus_notify(')
    source = edit(source, '''	if (of_property_present(pdev->dev.of_node, "extcon")) {
		sc->vbus_dev = extcon_get_edev_by_phandle(&pdev->dev, 0);''',
                  '''	sc->vbus_dev = cx60_vbus_provider(&pdev->dev);
	if (sc->vbus_dev) {''')
    return edit(source, 'sc->vbus_nb.notifier_call = sc27xx_typec_get_vbus_notify;',
                '''sc->vbus_nb.notifier_call = of_property_present(node, "extcon") ?
			sc27xx_typec_get_vbus_notify : cx60_vbus_notify;''')


def policy(source):
    # Share the actual CC transaction, including its register rollback. Keep
    # user ownership and the temporary hardware mode under the same mutex.
    signature = 'static int sc27xx_policy_set(struct sc27xx_typec *sc, int mode, bool external)'
    if 'static int sc27xx_policy_set_locked(' not in source:
        source = edit(source, signature, signature.replace('_set(', '_set_locked('))
        source = edit(source, '\tmutex_lock(&sc->policy_lock);\n\told = sc->mode;',
                      '\tlockdep_assert_held(&sc->policy_lock);\n\told = sc->mode;')
        source = edit(source, '\tmutex_unlock(&sc->policy_lock);', '''	return ret;
}

''' + signature + '''
{
	int ret;

	mutex_lock(&sc->policy_lock);
	ret = sc27xx_policy_set_locked(sc, mode, external);
	if (!ret)
		sc->dock = (struct cx60_dock){};
	mutex_unlock(&sc->policy_lock);''')
    source = edit(source, '\tif (READ_ONCE(sc->external_host_policy))',
                  '''	if (READ_ONCE(sc->dock.active))
		return sysfs_emit(buf, "auto\\n");
	if (READ_ONCE(sc->external_host_policy))''')
    return edit(source, 'enabled = READ_ONCE(sc->external_host_policy);',
                '''enabled = READ_ONCE(sc->external_host_policy) &&
			  !(READ_ONCE(sc->dock.active) && READ_ONCE(sc->partner_connected));''')


def role(source):
    source = edit(source, 'struct notifier_block power_nb, charger_nb;',
                  '''struct notifier_block power_nb, charger_nb;
	struct notifier_block usb_nb;
	unsigned long downstream;
	bool usb_registered;''')
    source = edit(source, 'static bool sprd_dwc3_wants_host(',
                  '#include "powered-otg-dwc3.h"\n\nstatic bool sprd_dwc3_wants_host(')
    source = edit(source, '\thost = sprd_dwc3_wants_host(r);',
                  '''	cx60_dock_update(r, dwc);
	if (!r->enabled && extcon_get_state(r->extcon, EXTCON_USB_HOST) > 0 &&
	    extcon_get_state(r->power_extcon, EXTCON_USB) != 0)
		host = false;
	else
		host = sprd_dwc3_wants_host(r);''')
    source = edit(source, '\tret = extcon_register_notifier_all(',
                  '''	r->usb_nb.notifier_call = cx60_usb_notify;
	usb_register_notify(&r->usb_nb);
	r->usb_registered = true;
	ret = extcon_register_notifier_all(''')
    source = edit(source, '\tcancel_delayed_work_sync(&r->work);',
                  '''	if (r->usb_registered)
		usb_unregister_notify(&r->usb_nb);
	cancel_delayed_work_sync(&r->work);''')
    return edit(source, '\tcancel_delayed_work_sync(&r->work);',
                '''	cancel_delayed_work_sync(&r->work);
	if (r->charger_registered)
		cx60_typec_update(r->typec_node, true, false, false, true);''')


def apply(kernel):
    usb = Path(kernel) / 'drivers/usb'
    api = Path(kernel) / 'include/linux/usb/sprd-dwc3-host-sink.h'
    changes = {
        usb/'typec/sc27xx_typec.c': typec,
        usb/'typec/ums9620-typec-policy.h': policy,
        usb/'dwc3/dwc3-sprd-role.h': role,
    }
    files = {path: adapt(path.read_text()) for path, adapt in changes.items()}
    files[api] = edit(api.read_text(), '#endif', '''unsigned long cx60_typec_update(struct device_node *node, bool busy, bool unknown,
				bool enumerated, bool detached);
#endif''')
    for driver in ('typec', 'dwc3'):
        name = 'powered-otg-' + driver + '.h'
        files[usb/driver/name] = (HERE/name).read_text()
    for path, text in files.items():
        path.write_text(text)
