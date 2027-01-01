"""Compile the P720S20 CC policy and USB event handlers from a prepared kernel."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
function = runpy.run_path(str(HERE.parent/'common/test_dwc3_host_sink.py'))['function']


def check_c(code):
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory)/'test'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-Wno-unused-function', '-Wno-sign-compare',
                        '-x', 'c', '-', '-o', str(output)], text=True, input=code, check=True)
        subprocess.run([str(output)], check=True)


@unittest.skipUnless(os.environ.get('E5_TEST_KERNEL'), 'Set E5_TEST_KERNEL to a prepared Changxing 60 tree')
class PoweredOTG(unittest.TestCase):
    def setUp(self):
        self.kernel = Path(os.environ['E5_TEST_KERNEL'])
        self.usb = self.kernel/'drivers/usb'
        self.typec = (self.usb/'typec/powered-otg-typec.h').read_text()
        self.glue = (self.usb/'dwc3/powered-otg-dwc3.h').read_text()

    def test_replay_and_notifier_lifetime(self):
        paths = ('drivers/usb/typec/sc27xx_typec.c', 'drivers/usb/typec/ums9620-typec-policy.h',
                 'drivers/usb/dwc3/dwc3-sprd-role.h', 'include/linux/usb/sprd-dwc3-host-sink.h')
        apply = runpy.run_path(str(HERE/'powered-otg.py'))['apply']
        with tempfile.TemporaryDirectory() as tmp:
            for name in paths:
                path = Path(tmp)/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((self.kernel/name).read_bytes())
            apply(tmp)
            for path in Path(tmp).rglob('*'):
                if path.is_file():
                    self.assertEqual(path.read_bytes(), (self.kernel/path.relative_to(tmp)).read_bytes())
        role = (self.kernel/paths[2]).read_text()
        stop = function(role, 'sprd_dwc3_role_stop')
        self.assertLess(stop.index('usb_unregister_notify'), stop.index('cancel_delayed_work_sync'))
        self.assertEqual(role.count('usb_register_notify(&r->usb_nb)'), 1)
        self.assertIn('cx60_dock_update(r, dwc)', function(role, 'sprd_dwc3_role_work'))

    def test_matching_vbus_provider_and_probe_defer(self):
        check_c(r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
struct device_node { bool available, gpio, explicit; };
struct device { struct device_node *of_node; };
struct extcon_dev { int value; };
static struct device_node controller, cc, other, gpio, *provider;
static struct extcon_dev direct, deferred, live, *result;
static int refs;
#define for_each_compatible_node(n, unused, compat) \
	for (n = &controller, refs++; n; n = NULL, refs--)
#define of_property_present(n, prop) ((n)->explicit)
#define of_device_is_available(n) ((n) && (n)->available)
#define of_device_is_compatible(n, compat) ((n)->gpio && !strcmp(compat,"linux,extcon-usb-gpio"))
#define extcon_get_edev_by_phandle(dev, index) (&direct)
#define extcon_find_edev_by_node(n) (result)
static struct device_node *of_parse_phandle(struct device_node *n, const char *prop, int index)
{
	refs++;
	return index ? provider : &gpio;
}
static void of_node_put(struct device_node *n) { if (n) refs--; }
''' + function(self.typec, 'cx60_vbus_provider') + r'''
int main(void)
{
	struct device dev = { &cc };
	controller.available = gpio.available = gpio.gpio = true;
	provider = &other;
	result = &deferred;
	assert(!cx60_vbus_provider(&dev) && !refs);
	provider = &cc;
	assert(cx60_vbus_provider(&dev) == &deferred && !refs);
	result = &live;
	assert(cx60_vbus_provider(&dev) == &live && !refs);
	gpio.gpio = false;
	assert(!cx60_vbus_provider(&dev) && !refs);
	cc.explicit = true;
	assert(cx60_vbus_provider(&dev) == &direct && !refs);
}
''')

    def test_controller_events_and_deadline(self):
        check_c(r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define READ_ONCE(x) (x)
#define set_bit(n,p) (*(p) |= 1UL << (n))
#define clear_bit(n,p) (*(p) &= ~(1UL << (n)))
#define spin_lock_irqsave(lock,flags) ((flags) = 0)
#define spin_unlock_irqrestore(lock,flags) ((void)(flags))
#define system_wq NULL
#define CHARGER_DETECT_DONE 4
enum { NOTIFY_DONE, NOTIFY_OK, USB_DEVICE_ADD, USB_DEVICE_REMOVE, USB_SPEED_SUPER,
       USB_CHARGER_PRESENT, UNKNOWN_TYPE, SDP_TYPE, CDP_TYPE, DCP_TYPE };
struct notifier_block { int unused; };
struct device { struct device *parent; void *of_node; };
struct usb_bus { struct device *controller; };
struct usb_device { struct usb_device *parent; struct usb_bus *bus; int speed; };
struct usb_phy { int chg_state, flags, chg_type; };
struct dwc3 { bool connected; };
struct sprd_dwc3_role {
	struct notifier_block usb_nb;
	struct usb_phy *phy;
	void *child, *typec_node;
	bool stopped, external_host, enabled;
	unsigned long downstream, work;
};
static bool busy, unknown, found;
static const unsigned long pending_delay = 1;
static unsigned long cx60_typec_update(void *node, bool b, bool u, bool f, bool detach)
{
	busy = b;
	unknown = u;
	found = f;
	return pending_delay;
}
static void mod_delayed_work(void *wq, unsigned long *work, unsigned long delay)
{
	*work = delay;
}
static void queue_delayed_work(void *wq, unsigned long *work, unsigned long delay)
{
	if (*work == ~0UL)
		*work = delay;
}
''' + function(self.glue, 'cx60_usb_notify') + function(self.glue, 'cx60_dock_update') + r'''
int main(void)
{
	struct device core = { .of_node = &core }, xhci = { .parent = &core };
	struct usb_bus bus = { .controller = &xhci };
	struct usb_device root = { .bus = &bus }, nic = { .parent = &root, .bus = &bus };
	struct usb_device child = { .parent = &nic, .bus = &bus };
	struct usb_phy phy = { .chg_state = USB_CHARGER_PRESENT, .chg_type = UNKNOWN_TYPE };
	struct sprd_dwc3_role r = { .phy = &phy, .work = ~0UL };
	struct dwc3 dwc = {0};
	struct notifier_block *nb = &r.usb_nb;

	assert(!cx60_usb_notify(nb, USB_DEVICE_ADD, &nic));
	r.child = &core;
	assert(!cx60_usb_notify(nb, USB_DEVICE_ADD, &root));
	assert(!cx60_usb_notify(nb, USB_DEVICE_ADD, &child));
	assert(!cx60_usb_notify(nb, 100, NULL));
	cx60_dock_update(&r, &dwc);
	assert(r.work == pending_delay && !unknown && !found && !busy);
	phy.flags = CHARGER_DETECT_DONE;
	assert(cx60_usb_notify(nb, USB_DEVICE_ADD, &nic));
	cx60_dock_update(&r, &dwc);
	assert(unknown && !found && !r.work);
	r.external_host = true;
	cx60_dock_update(&r, &dwc);
	assert(found);
	struct usb_device ss = nic;
	ss.speed = USB_SPEED_SUPER;
	assert(cx60_usb_notify(nb, USB_DEVICE_ADD, &ss));
	assert(cx60_usb_notify(nb, USB_DEVICE_REMOVE, &nic));
	assert(r.downstream);
	assert(cx60_usb_notify(nb, USB_DEVICE_REMOVE, &ss));
	assert(!r.downstream);
	for (int type = SDP_TYPE; type <= DCP_TYPE; type++) {
		phy.chg_type = type;
		cx60_dock_update(&r, &dwc);
		assert(!unknown);
	}
	r.enabled = true;
	cx60_dock_update(&r, &dwc);
	assert(busy);
	r.enabled = false;
	dwc.connected = true;
	cx60_dock_update(&r, &dwc);
	assert(busy);
	r.stopped = true;
	r.work = ~0UL;
	cx60_usb_notify(nb, USB_DEVICE_ADD, &nic);
	cx60_dock_update(&r, &dwc);
	assert(r.work == ~0UL);
}
''')

    def test_auto_and_manual_ownership(self):
        m8 = runpy.run_path(str(HERE.parent/'m8/test_typec_policy.py'))
        policy = (self.usb/'typec/ums9620-typec-policy.h').read_text()
        driver = (self.usb/'typec/sc27xx_typec.c').read_text()
        dock = driver[driver.index('struct cx60_dock {'):driver.index('struct sc27xx_typec {')]
        fallback = (self.usb/'typec/sprd-host-sink-typec.h').read_text()
        prelude = m8['PRELUDE'].replace('struct sc27xx_typec {', dock + '''
#include <stddef.h>
struct work_struct { int unused; };
struct delayed_work { struct work_struct work; };
struct sc27xx_typec {
	struct cx60_dock dock;
	struct delayed_work external_vbus_work;
	int pre_state;
	bool external_host_policy, external_vbus_stopped, vbus_only_connect;
	void *vbus_dev;
''')
        prelude += r'''
#define lockdep_assert_held(p) assert(*(p))
#define WRITE_ONCE(x,v) ((x)=(v))
#define dev_warn(...) ((void)0)
#define dev_warn_ratelimited(...) ((void)0)
#define dev_info(...) ((void)0)
#define IS_ERR_OR_NULL(p) (!(p))
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define to_delayed_work(p) container_of(p,struct delayed_work,work)
#define EXTCON_SINK 3
#define time_before(a,b) ((long)((a)-(b)) < 0)
#define msecs_to_jiffies(ms) (ms)
static unsigned long jiffies;
static int gpio, sink;
#define extcon_get_state(p,c) ((p) == &gpio ? gpio : extcon_get_state(p,c))
static void extcon_set_state_sync(void *dev, int cable, bool on)
{
	assert(cable == EXTCON_USB || cable == EXTCON_SINK);
	if (cable == EXTCON_USB)
		usb = on;
	else
		sink = on;
}
static void extcon_sync(void *dev, int cable) {}
static void sc27xx_external_vbus_queue(struct sc27xx_typec *sc) {}
'''
        prelude += function(fallback, 'sc27xx_external_vbus_clear')
        prelude += function(fallback, 'sc27xx_external_vbus_work')
        functions = ''.join(function(policy, name) for name in (
            'sc27xx_policy_hw', 'sc27xx_policy_set_locked', 'sc27xx_policy_set',
            'usb_role_policy_show', 'usb_role_policy_store'))
        check_c(prelude + functions + function(self.typec, 'cx60_dock_step') + r'''
static struct variant variant = { .mode = 4 };
static struct device dev;
static struct sc27xx_typec sc;
/* Exercise the policy at its deadline boundaries. */
enum { DEBOUNCE = 1500, PROBE_TIMEOUT = 25000, REENUM_GRACE = 3000, RETRY = 1000 };
static unsigned long step(unsigned long now, bool busy, bool unknown, bool found, bool lost)
{
	unsigned long delay;
	jiffies = now;
	mutex_lock(&sc.policy_lock);
	delay = cx60_dock_step(&sc, busy, unknown, found, lost);
	mutex_unlock(&sc.policy_lock);
	return delay;
}
static void init(void)
{
	sc = (struct sc27xx_typec){ .dev = &dev, .var_data = &variant, .vbus_dev = &gpio,
				    .mode = TYPEC_PORT_DRP };
	dev.data = &sc;
	calls = fail_at = disconnected = 0;
	usb = host = sink = 0;
	gpio = 1;
}
static void probe(void)
{
	assert(step(0, false, true, false, false) == DEBOUNCE);
	assert(step(sc.dock.deadline - 1, false, true, false, false) == 1);
	assert(step(sc.dock.deadline, false, true, false, false) == PROBE_TIMEOUT);
	assert(sc.dock.active && sc.external_host_policy && sc.mode == TYPEC_PORT_UFP);
	sc27xx_external_vbus_work(&sc.external_vbus_work.work);
	assert(usb && sink && !host);
}
int main(void)
{
	char buf[4096];
	init();
	assert(usb_role_policy_store(&dev, NULL, "host-sink", 9) == 9);
	sc27xx_external_vbus_work(&sc.external_vbus_work.work);
	assert(usb && sink && !host && !sc.dock.active);
	gpio = 0;
	sc27xx_external_vbus_work(&sc.external_vbus_work.work);
	assert(!usb && !sink && !host && sc.external_host_policy);
	init();
	/* Attached PC, audio/debug and self-supplied boost never start a probe. */
	sc.partner_connected = true;
	for (int state = 2; state <= 7; state++) {
		if (state == SC27XX_ATTACHED_SRC)
			continue;
		sc.pre_state = state;
		assert(!step(0, false, true, false, false));
	}
	sc.pre_state = SC27XX_ATTACHED_SRC;
	host = 1;
	assert(!step(0, true, true, false, false) && !calls);
	assert(step(0, false, false, false, false) == DEBOUNCE);
	assert(step(sc.dock.deadline, false, false, false, false) == PROBE_TIMEOUT);
	assert(disconnected == 1);
	sc27xx_external_vbus_work(&sc.external_vbus_work.work);
	assert(gpio && usb && sink && !host);
	usb_role_policy_show(&dev, NULL, buf);
	assert(!strcmp(buf, "auto\n"));
	assert(!step(sc.dock.deadline - 1, false, true, true, false));
	assert(!step(sc.dock.deadline + 1, false, true, true, false));
	assert(step(jiffies + 1, false, true, false, false) == REENUM_GRACE);
	assert(!step(sc.dock.deadline - 1, false, true, true, false));
	assert(step(jiffies + 1, false, true, false, false) == REENUM_GRACE);
	assert(!step(sc.dock.deadline, false, true, false, false) && sc.mode == TYPEC_PORT_DRP);
	assert(!usb && !sink && gpio);
	assert(!step(jiffies + 1, false, true, false, false) && !sc.external_host_policy);

	/* No CC: do not steal a known charger or an active gadget. */
	init();
	assert(!step(0, false, false, false, false));
	assert(!step(0, true, true, false, false));
	probe();
	assert(!step(sc.dock.deadline, false, true, false, false) && !sc.dock.active);
	assert(!step(jiffies + 1, false, true, false, false));
	assert(step(jiffies + 1, false, true, false, true) == DEBOUNCE);
	gpio = 0;
	assert(!step(sc.dock.deadline - 1, false, true, false, false) && !sc.dock.waiting);

	init();
	probe();
	sc.partner_connected = true;
	assert(!step(jiffies + 1, false, true, true, false) && sc.mode == TYPEC_PORT_DRP);
	init();
	probe();
	assert(step(jiffies + 1, false, true, true, true) == 1 && !sc.dock.active);
	init();
	probe();
	gpio = 0;
	fail_at = calls + 1;
	assert(step(jiffies + 1, false, true, false, false) == RETRY && sc.dock.active);
	assert(!step(jiffies + RETRY, false, true, false, false) && !sc.dock.active);

	init();
	probe();
	fail_at = calls + 1;
	assert(usb_role_policy_store(&dev, NULL, "host", 4) == -EIO && sc.dock.active);
	assert(usb_role_policy_store(&dev, NULL, "host-sink", 9) == 9 && !sc.dock.active);
	gpio = 0;
	assert(!step(jiffies + 1, false, true, false, true) && sc.external_host_policy);
	assert(usb_role_policy_store(&dev, NULL, "device", 6) == 6);
	gpio = 1;
	assert(!step(jiffies + 1, false, true, false, false) && !sc.external_host_policy);
	assert(usb_role_policy_store(&dev, NULL, "host", 4) == 4);
	assert(!step(jiffies + 1, false, true, false, false) && sc.mode == TYPEC_PORT_DFP);
}
''')


if __name__ == '__main__':
    unittest.main()
