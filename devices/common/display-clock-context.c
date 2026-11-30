/* Restore this power-gated composite from CCF's retained configuration.
 * The display consumer has already powered its domain and opened its gates
 * before clk_prepare_enable(). Do not read this domain from clk_get_rate()
 * while it is off, or change CCF's requested rate to force a cache miss.
 */
static int sprd_comp_restore_prepare(struct clk_hw *hw)
{
	struct clk_hw *parent = clk_hw_get_parent(hw);
	unsigned long rate = clk_hw_get_rate(hw);
	unsigned long parent_rate;
	int index, ret;

	if (!parent || !rate)
		return -EINVAL;
	parent_rate = clk_hw_get_rate(parent);
	if (!parent_rate)
		return -EINVAL;
	index = clk_hw_get_parent_index(hw);
	if (index < 0)
		return index;

	ret = sprd_comp_set_parent(hw, index);
	if (ret)
		return ret;
	return sprd_comp_set_rate(hw, rate, parent_rate);
}

const struct clk_ops sprd_comp_restore_ops = {
	.prepare = sprd_comp_restore_prepare,
	.get_parent = sprd_comp_get_parent,
	.set_parent = sprd_comp_set_parent,
	.determine_rate = sprd_comp_determine_rate,
	.recalc_rate = sprd_comp_recalc_rate,
	.set_rate = sprd_comp_set_rate,
};
EXPORT_SYMBOL_GPL(sprd_comp_restore_ops);
