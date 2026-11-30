"""Shared native panel lifecycle; mode-4 ESD remains an explicit CX60 option."""
from pathlib import Path

HERE=Path(__file__).resolve().parent


def apply(kernel, *, esd_mode4=False):
    kernel=Path(kernel)
    header=kernel/'include/linux/input/sprd_touch_panel.h'
    header.write_bytes((HERE/'sprd_touch_panel.h').read_bytes())
    (header.parent/'sprd-touch-display.h').write_bytes((HERE/'sprd-touch-display.h').read_bytes())
    path=kernel/'drivers/unisoc_platform/sprd_disp/sprd_dsi_panel.c'
    source=path.read_text()
    if 'static BLOCKING_NOTIFIER_HEAD(sprd_touch_panel_chain);' not in source:
        helpers='''
/* Native display/touch lifecycle; do not infer power events from a timer. */
static BLOCKING_NOTIFIER_HEAD(sprd_touch_panel_chain);
static atomic_t sprd_touch_esd = ATOMIC_INIT(0);
int sprd_touch_panel_register(struct notifier_block *nb)
{
    return blocking_notifier_chain_register(&sprd_touch_panel_chain, nb);
}
EXPORT_SYMBOL_GPL(sprd_touch_panel_register);
int sprd_touch_panel_unregister(struct notifier_block *nb)
{
    return blocking_notifier_chain_unregister(&sprd_touch_panel_chain, nb);
}
EXPORT_SYMBOL_GPL(sprd_touch_panel_unregister);
bool sprd_touch_panel_active(void)
{
    return lcd_panel && READ_ONCE(lcd_panel->enabled);
}
EXPORT_SYMBOL_GPL(sprd_touch_panel_active);
void sprd_touch_panel_report_esd(void)
{
    atomic_set(&sprd_touch_esd, 1);
}
EXPORT_SYMBOL_GPL(sprd_touch_panel_report_esd);
'''
        def replace(old,new):
            nonlocal source
            if source.count(old)!=1:raise ValueError('Unexpected panel lifecycle source: '+old[:90])
            source=source.replace(old,new,1)
        replace('#include <linux/backlight.h>', '#include <linux/backlight.h>\n#include <linux/atomic.h>\n#include <linux/input/sprd_touch_panel.h>')
        replace('static struct sprd_panel *lcd_panel;', 'static struct sprd_panel *lcd_panel;\n'+helpers)
        replace('static int sprd_panel_disable(struct drm_panel *p)\n{\n\tstruct sprd_panel *panel = to_sprd_panel(p);',
                'static int sprd_panel_disable(struct drm_panel *p)\n{\n\tstruct sprd_panel *panel = to_sprd_panel(p);\n'
                '\tblocking_notifier_call_chain(&sprd_touch_panel_chain, 0, NULL);')
        replace('\tpanel->info.vrefresh_cmd_changed = true;\n\tmutex_unlock(&panel->lock);',
                '\tpanel->info.vrefresh_cmd_changed = true;\n\tmutex_unlock(&panel->lock);\n'
                '\tatomic_set(&sprd_touch_esd, 0);\n'
                '\tblocking_notifier_call_chain(&sprd_touch_panel_chain, 1, NULL);')
    # A delayed panel probe adopts LK's already-lit display without calling
    # enable(). An earlier touch probe must still receive that initial wake.
    handoff='\tlcd_panel = panel;'
    adopted=handoff+'\n\tblocking_notifier_call_chain(&sprd_touch_panel_chain, 1, NULL);'
    if adopted not in source:
        if source.count(handoff)!=1:raise ValueError('Unexpected panel probe handoff')
        source=source.replace(handoff,adopted,1)
    if esd_mode4 and 'else if (info->esd_check_mode == 4)' not in source:
        anchor='\telse if (info->esd_check_mode == ESD_MODE_MIX_CHECK)\n\t\tret = sprd_panel_mix_check(panel);'
        if source.count(anchor)!=1:raise ValueError('Unexpected CX60 ESD dispatch')
        source=source.replace(anchor,anchor+'\n\telse if (info->esd_check_mode == 4)\n'
                              '\t\tret = atomic_xchg(&sprd_touch_esd, 0) ? -EIO : 0;',1)
    path.write_text(source)
