"""Connect existing chip power sequences to native panel lifecycle events.

No replacement firmware, board GPIO values or polling loop is introduced here.
"""
from pathlib import Path


def edit(source, old, new):
    if new in source:
        return source
    if source.count(old) != 1:
        raise ValueError('Unreviewed touch source: ' + old[:100])
    return source.replace(old, new, 1)


def tlsc6x(kernel):
    path = Path(kernel) / 'drivers/input/touchscreen/tlsc6x/tlsc6x_main.c'
    source = path.read_text()
    if 'static struct sprd_touch_display tlsc_display;' in source:
        source = finish_tlsc_remove(source)
        path.write_text(source)
        return
    source = '#include <linux/input/sprd-touch-display.h>\n' + source
    source = edit(source, 'static int tlsc6x_probe(struct i2c_client *client)', '''
static struct sprd_touch_display tlsc_display;
static bool tlsc_display_registered;

static int tlsc_display_active(void *data, bool active)
{
	struct tlsc6x_data *ts = data;
	int ret;

	/* Finish the vendor resume before an overlapping blank may suspend it. */
	if (!active) {
		cancel_work_sync(&ts->resume_work);
		return tlsc6x_do_suspend();
	}
	ret = tlsc6x_do_resume();
	flush_work(&ts->resume_work);
	return ret;
}

static int tlsc6x_probe(struct i2c_client *client)''')
    # Workqueue, action mutex, IRQ and optional ESD timer must exist first.
    source = edit(source, '\ttlsc6x_get_tp_vendor_info();', '''
	ret = sprd_touch_display_register(&tlsc_display, g_tp_drvdata,
					 tlsc_display_active);
	tlsc_display_registered = !ret;
	if (ret)
		dev_warn(&client->dev, "display sleep unavailable: %d\\n", ret);
	tlsc6x_get_tp_vendor_info();''')
    source = edit(source, '\tfree_irq(client->irq, drvdata);', '''
	if (tlsc_display_registered) {
		sprd_touch_display_unregister(&tlsc_display);
		tlsc_display_registered = false;
	}
	cancel_work_sync(&drvdata->resume_work);
	free_irq(client->irq, drvdata);''')
    # Teardown cannot destroy the action mutex while resume still owns it.
    source = source.replace('\n\tcancel_work_sync(&drvdata->resume_work);\n\tcancel_delayed_work',
                            '\n\tcancel_delayed_work', 1)
    path.write_text(finish_tlsc_remove(source))
    path = path.parent / 'Kconfig'
    source = path.read_text()
    source = edit(source, '\tdepends on I2C\n', '\tdepends on I2C && DRM_SPRD_DPU0\n')
    path.write_text(source)


def finish_tlsc_remove(source):
    """Stop native producers before their IRQ/input/mutex can be released."""
    start = source.index('static void tlsc6x_remove(struct i2c_client *client)')
    end = source.index('static const struct i2c_device_id', start)
    body = source[start:end]
    marker = '/* Drain display/native work before releasing input resources. */'
    if marker in body:
        return source
    registered = '''
	if (tlsc_display_registered) {
		sprd_touch_display_unregister(&tlsc_display);
		tlsc_display_registered = false;
	}'''
    body = body.replace(registered, '').replace('\n\tcancel_work_sync(&drvdata->resume_work);', '')
    body = body.replace('\n\tcancel_delayed_work(&drvdata->fw_upgrade_work);', '')
    body = body.replace('\n\tcancel_delayed_work_sync(&drvdata->fw_upgrade_work);', '')
    body = body.replace('\tTLSC_FUNC_ENTER();', '\tTLSC_FUNC_ENTER();\n\t' + marker + '\n'
        '\tif (!drvdata)\n\t\treturn;\n' + registered + '\n'
        '\tcancel_work_sync(&drvdata->resume_work);\n'
        '\tcancel_delayed_work_sync(&drvdata->fw_upgrade_work);', 1)
    body = body.replace('\n\tinput_free_device(drvdata->input_dev);', '')
    # input_unregister_device() already releases the registered input device.
    return source[:start] + body + source[end:]


def focaltech(kernel):
    path = Path(kernel) / 'drivers/input/touchscreen/edt-ft5x06.c'
    source = path.read_text()
    for action in ('suspend', 'resume'):
        body = '(struct device *dev)\n{\n\tstruct i2c_client *client = to_i2c_client(dev);'
        source = edit(source, 'static int edt_ft5x06_ts_' + action + body,
                      'static int edt_ft5x06_ts_' + action + '_hw' + body)
    if 'struct sprd_touch_display display;' in source:
        path.write_text(source)
        return
    source = '#include <linux/input/sprd-touch-display.h>\n' + source
    source = edit(source, 'struct edt_ft5x06_ts_data {',
                  'struct edt_ft5x06_ts_data {\n\tstruct sprd_touch_display display;')
    source = edit(source, 'static int edt_ft5x06_ts_probe(struct i2c_client *client)', '''
static int edt_ft5x06_ts_suspend_hw(struct device *dev);
static int edt_ft5x06_ts_resume_hw(struct device *dev);

static int edt_ft5x06_set_active(void *data, bool active)
{
	return active ? edt_ft5x06_ts_resume_hw(data) : edt_ft5x06_ts_suspend_hw(data);
}

static int edt_ft5x06_ts_probe(struct i2c_client *client)''')
    source = edit(source, '\tedt_ft5x06_ts_prepare_debugfs(tsdata);', '''
	error = sprd_touch_display_register(&tsdata->display, &client->dev,
					 edt_ft5x06_set_active);
	if (error)
		return error;
	error = devm_add_action_or_reset(&client->dev, sprd_touch_display_unregister,
					 &tsdata->display);
	if (error)
		return error;
	edt_ft5x06_ts_prepare_debugfs(tsdata);''')
    source = edit(source, 'static DEFINE_SIMPLE_DEV_PM_OPS(edt_ft5x06_ts_pm_ops,', '''
static int edt_ft5x06_ts_suspend(struct device *dev)
{
	struct edt_ft5x06_ts_data *ts = dev_get_drvdata(dev);

	return sprd_touch_display_change(&ts->display, true, true);
}

static int edt_ft5x06_ts_resume(struct device *dev)
{
	struct edt_ft5x06_ts_data *ts = dev_get_drvdata(dev);

	return sprd_touch_display_change(&ts->display, true, false);
}

static DEFINE_SIMPLE_DEV_PM_OPS(edt_ft5x06_ts_pm_ops,''')
    path.write_text(source)
    path = path.parent / 'Kconfig'
    source = path.read_text()
    start = source.index('config TOUCHSCREEN_EDT_FT5X06\n')
    end = source.index('\nconfig ', start + 1)
    block = source[start:end]
    block = edit(block, '\tdepends on I2C\n', '\tdepends on I2C && DRM_SPRD_DPU0\n')
    path.write_text(source[:start] + block + source[end:])
