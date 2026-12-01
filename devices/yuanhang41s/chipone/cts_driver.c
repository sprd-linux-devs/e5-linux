// SPDX-License-Identifier: GPL-2.0-only
/* ZTE 7546N SPI lifecycle; retain the community Chipone protocol core.
 * Synchronous SRAM loads, no flash updater or independent polling worker.
 */
#include "cts_config.h"
#include "cts_platform.h"
#include "cts_core.h"
#include "cts_firmware.h"
#include <linux/input/sprd-touch-display.h>
#include <linux/input/yuanhang41s-panel.h>

bool cts_show_debug_log;
module_param_named(debug_log, cts_show_debug_log, bool, 0644);

struct cts_runtime {
	struct chipone_ts_data ts;
	struct sprd_touch_display display;
	const struct cts_firmware *firmware;
	bool opened;
};

static int cts_restore(struct cts_runtime *rt)
{
	struct cts_device *chip = &rt->ts.cts_dev;
	int ret;

	cts_lock_device(chip);
	ret = cts_update_firmware(chip, rt->firmware, false);
	if (!ret)
		chip->rtdata.suspended = false;
	cts_unlock_device(chip);
	return ret ? ret : cts_start_device(chip);
}

static int cts_set_active(void *data, bool active)
{
	struct cts_runtime *rt = data;
	struct cts_device *chip = &rt->ts.cts_dev;
	int ret;

	if (active)
		return rt->opened ? cts_restore(rt) : 0;
	ret = cts_stop_device(chip);
	if (ret)
		return ret;
	cts_lock_device(chip);
	ret = cts_suspend_device(chip);
	cts_unlock_device(chip);
	return ret;
}

int cts_input_open(struct input_dev *input)
{
	struct cts_platform_data *pdata = input_get_drvdata(input);
	struct chipone_ts_data *ts = container_of(pdata->cts_dev, struct chipone_ts_data, cts_dev);
	struct cts_runtime *rt = container_of(ts, struct cts_runtime, ts);
	int ret = 0;

	mutex_lock(&rt->display.lock);
	rt->opened = true;
	if (rt->display.panel_on && !rt->display.system_asleep)
		ret = cts_restore(rt);
	if (ret)
		rt->opened = false;
	mutex_unlock(&rt->display.lock);
	return ret;
}

void cts_input_close(struct input_dev *input)
{
	struct cts_platform_data *pdata = input_get_drvdata(input);
	struct chipone_ts_data *ts = container_of(pdata->cts_dev, struct chipone_ts_data, cts_dev);
	struct cts_runtime *rt = container_of(ts, struct cts_runtime, ts);

	mutex_lock(&rt->display.lock);
	rt->opened = false;
	cts_stop_device(&ts->cts_dev);
	mutex_unlock(&rt->display.lock);
}

static int cts_driver_probe(struct spi_device *spi)
{
	struct device *dev = &spi->dev;
	struct cts_runtime *rt;
	struct chipone_ts_data *ts;
	const char *args = NULL, *name;
	char fallback[128];
	int ret;

	of_property_read_string(of_chosen, "bootargs", &args);
	switch (yh41s_touch_panel(args)) {
	case YH41S_TONGXINGDA: name = "chipone_firmware_tongxingda.bin"; break;
	case YH41S_EASYQUICK: name = "chipone_firmware_easyquick.bin"; break;
	default:
		if (of_property_read_string(dev->of_node, "firmware-name", &name))
			return -ENODEV;
	}
	rt = devm_kzalloc(dev, sizeof(*rt), GFP_KERNEL);
	if (!rt)
		return -ENOMEM;
	ts = &rt->ts;
	ts->device = dev;
	ts->spi_client = spi;
	ts->pdata = devm_kzalloc(dev, sizeof(*ts->pdata), GFP_KERNEL);
	if (!ts->pdata)
		return -ENOMEM;
	ts->cts_dev.pdata = ts->pdata;
	ts->cts_dev.firmware_name = name;
	ts->pdata->cts_dev = &ts->cts_dev;
	spi_set_drvdata(spi, rt);
	/* Register input only after firmware, IRQ and display state are ready. */
	mutex_init(&rt->display.lock);
	rt->display.panel_on = true;
	ts->workqueue = alloc_ordered_workqueue("chipone-tddi", 0);
	if (!ts->workqueue)
		return -ENOMEM;
	ret = cts_init_platform_data(ts->pdata, spi);
	if (ret)
		goto free_queue;
	ret = cts_plat_reset_device(ts->pdata);
	if (ret)
		goto free_input;
	ret = cts_probe_device(&ts->cts_dev);
	if (ret)
		goto free_input;
	rt->firmware = cts_request_firmware_from_fs(&ts->cts_dev, name);
	if (!rt->firmware) {
		/* Prefer this unit's extracted firmware over the supplied model default. */
		snprintf(fallback, sizeof(fallback), "yuanhang41s/%s", name);
		rt->firmware = cts_request_firmware_from_fs(&ts->cts_dev, fallback);
	}
	if (!rt->firmware) {
		ret = -ENOENT;
		goto free_input;
	}
	cts_lock_device(&ts->cts_dev);
	ret = cts_update_firmware(&ts->cts_dev, rt->firmware, false);
	cts_unlock_device(&ts->cts_dev);
	if (ret)
		goto free_firmware;
	ret = cts_plat_request_irq(ts->pdata);
	if (ret)
		goto free_firmware;
	ret = sprd_touch_display_register(&rt->display, rt, cts_set_active);
	if (ret)
		goto free_irq;
	ret = input_register_device(ts->pdata->ts_input_dev);
	if (!ret)
		return 0;
	sprd_touch_display_unregister(&rt->display);
free_irq:
	cts_stop_device(&ts->cts_dev);
	cts_plat_free_irq(ts->pdata);
free_firmware:
	cts_release_firmware(rt->firmware);
free_input:
	input_free_device(ts->pdata->ts_input_dev);
free_queue:
	destroy_workqueue(ts->workqueue);
	return dev_err_probe(dev, ret, "Chipone touch probe failed\n");
}

static void cts_driver_remove(struct spi_device *spi)
{
	struct cts_runtime *rt = spi_get_drvdata(spi);
	struct chipone_ts_data *ts = &rt->ts;

	sprd_touch_panel_unregister(&rt->display.notifier);
	input_unregister_device(ts->pdata->ts_input_dev);
	cts_stop_device(&ts->cts_dev);
	cts_plat_free_irq(ts->pdata);
	cts_release_firmware(rt->firmware);
	destroy_workqueue(ts->workqueue);
}

static int cts_pm_suspend(struct device *dev)
{
	struct cts_runtime *rt = dev_get_drvdata(dev);
	return sprd_touch_display_change(&rt->display, true, true);
}

static int cts_pm_resume(struct device *dev)
{
	struct cts_runtime *rt = dev_get_drvdata(dev);
	return sprd_touch_display_change(&rt->display, true, false);
}

static DEFINE_SIMPLE_DEV_PM_OPS(cts_pm, cts_pm_suspend, cts_pm_resume);
static const struct of_device_id cts_of_match[] = {
	{ .compatible = "chipone-tddi" }, { }
};
MODULE_DEVICE_TABLE(of, cts_of_match);
static const struct spi_device_id cts_spi_ids[] = { { "chipone-tddi" }, { } };
MODULE_DEVICE_TABLE(spi, cts_spi_ids);
static struct spi_driver cts_driver = {
	.driver = { .name = "chipone-tddi", .of_match_table = cts_of_match,
		.pm = pm_sleep_ptr(&cts_pm) },
	.probe = cts_driver_probe, .remove = cts_driver_remove, .id_table = cts_spi_ids,
};
module_spi_driver(cts_driver);
MODULE_DESCRIPTION("ZTE 7546N Chipone ICNL9911C SPI RAM touchscreen");
MODULE_AUTHOR("Miao Defang <dfmiao@chiponeic.com>; community OpenWrt adaptation");
MODULE_LICENSE("GPL");
MODULE_FIRMWARE("chipone_firmware_tongxingda.bin");
MODULE_FIRMWARE("chipone_firmware_easyquick.bin");
MODULE_FIRMWARE("yuanhang41s/chipone_firmware_tongxingda.bin");
MODULE_FIRMWARE("yuanhang41s/chipone_firmware_easyquick.bin");
