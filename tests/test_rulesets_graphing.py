"""The ruleset and the graphing definitions agree with the check."""

from cmk.rulesets.v1.form_specs import Float, Integer, LevelDirection, SimpleLevels
from cmk.rulesets.v1.rule_specs import CheckParameters, HostCondition

from cmk_addons.plugins.oposs_freeradius.agent_based import oposs_freeradius as plugin
from cmk_addons.plugins.oposs_freeradius.lib import counters
from cmk_addons.plugins.oposs_freeradius.rulesets import oposs_freeradius as rulesets


def rule_specs():
    return {name: value for name, value in vars(rulesets).items()
            if name.startswith("rule_spec_")}


def test_ruleset_name_matches_check():
    specs = rule_specs()
    assert list(specs) == ["rule_spec_oposs_freeradius"]
    spec = specs["rule_spec_oposs_freeradius"]
    assert isinstance(spec, CheckParameters)
    assert spec.name == plugin.check_plugin_oposs_freeradius.check_ruleset_name
    assert isinstance(spec.condition, HostCondition)


def test_ruleset_keys_cover_every_counter():
    elements = rulesets.rule_spec_oposs_freeradius.parameter_form().elements
    expected = {counters.param_key(g, c, d)
                for g in counters.GROUPS for c in g.counters for d in ("upper", "lower")}
    assert set(elements) == expected
    assert not any(e.required for e in elements.values())


def test_ruleset_level_forms():
    elements = rulesets.rule_spec_oposs_freeradius.parameter_form().elements
    upper = elements["auth_rejects_upper"].parameter_form
    assert isinstance(upper, SimpleLevels)
    assert upper.level_direction is LevelDirection.UPPER
    assert isinstance(upper.form_spec_template, Float)
    assert upper.form_spec_template.unit_symbol == "/s"
    lower = elements["acct_requests_lower"].parameter_form
    assert lower.level_direction is LevelDirection.LOWER
    assert isinstance(elements["queue_len_auth_upper"].parameter_form.form_spec_template, Integer)
    assert elements["queue_use_percentage_upper"].parameter_form.form_spec_template.unit_symbol == "%"
