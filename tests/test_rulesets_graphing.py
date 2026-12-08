"""The ruleset and the graphing definitions agree with the check."""

from cmk.rulesets.v1.form_specs import (
    Float,
    Integer,
    LevelDirection,
    ServiceState,
    SimpleLevels,
    TimeSpan,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, HostCondition
from cmk_addons.plugins.oposs_freeradius.agent_based import oposs_freeradius as plugin
from cmk_addons.plugins.oposs_freeradius.lib import (
    oposs_freeradius_counters as counters,
)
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
    expected |= {"uptime_lower", "threads_busy_upper", "default_secret_state"}
    expected |= set(plugin.DEFAULT_RATIO_PARAMETERS)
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


def test_ruleset_server_forms():
    elements = rulesets.rule_spec_oposs_freeradius.parameter_form().elements
    uptime = elements["uptime_lower"].parameter_form
    assert isinstance(uptime, SimpleLevels)
    assert uptime.level_direction is LevelDirection.LOWER
    assert uptime.prefill_fixed_levels.value == plugin.DEFAULT_UPTIME_LOWER[1]
    assert isinstance(uptime.form_spec_template, TimeSpan)
    state = elements["default_secret_state"].parameter_form
    assert isinstance(state, ServiceState)
    assert state.prefill.value == ServiceState.WARN


def test_ruleset_ratio_forms_match_check_defaults():
    elements = rulesets.rule_spec_oposs_freeradius.parameter_form().elements
    defaults = plugin.check_plugin_oposs_freeradius.check_default_parameters
    assert plugin.DEFAULT_RATIO_PARAMETERS.items() <= defaults.items()
    for key, direction in (("auth_reject_ratio_upper", LevelDirection.UPPER),
                           ("acct_response_ratio_lower", LevelDirection.LOWER)):
        form = elements[key].parameter_form
        assert isinstance(form, SimpleLevels)
        assert form.level_direction is direction
        assert form.form_spec_template.unit_symbol == "%"
        assert ("fixed", form.prefill_fixed_levels.value) == defaults[key]
    for key in ("auth_reject_ratio_min_rate", "acct_response_ratio_min_rate"):
        form = elements[key].parameter_form
        assert isinstance(form, Float)
        assert form.prefill.value == defaults[key]
    horizon = elements["ratio_average_minutes"].parameter_form
    assert isinstance(horizon, Integer)
    assert horizon.prefill.value == defaults["ratio_average_minutes"]


# --- graphing ---------------------------------------------------------------

from cmk.graphing.v1 import graphs, metrics, perfometers
from cmk_addons.plugins.oposs_freeradius.graphing import oposs_freeradius as graphing


def defined(prefix, kind):
    return {name: value for name, value in vars(graphing).items()
            if name.startswith(prefix) and isinstance(value, kind)}


def check_metric_names():
    return {counters.metric_name(g, c) for g in counters.GROUPS for c in g.counters} | {
        "oposs_freeradius_uptime"} | {r.name for r in plugin.RATIOS}


def test_every_check_metric_is_defined():
    assert {m.name for m in defined("metric_", metrics.Metric).values()} == check_metric_names()


def test_entry_point_variables_match_names():
    for prefix, kind in (("metric_", metrics.Metric), ("graph_", graphs.Graph),
                         ("perfometer_", perfometers.Perfometer)):
        for variable, value in defined(prefix, kind).items():
            assert variable == prefix + value.name


def test_graph_and_perfometer_names_prefixed():
    names = [g.name for g in defined("graph_", graphs.Graph).values()]
    names += [p.name for p in defined("perfometer_", perfometers.Perfometer).values()]
    assert names
    assert all(n.startswith("oposs_freeradius_") for n in names)
    assert len(names) == len(set(names))


def test_graph_metrics_exist():
    known = check_metric_names()
    graph_list = defined("graph_", graphs.Graph).values()
    assert {g.name for g in graph_list} == {
        f"oposs_freeradius_{group}_{kind}"
        for group in ("auth", "acct", "proxy_auth", "proxy_acct")
        for kind in ("traffic", "errors")} | {
        "oposs_freeradius_queue_length", "oposs_freeradius_queue_pps",
        "oposs_freeradius_response_ratios"}
    for graph in graph_list:
        lines = list(graph.compound_lines) + list(graph.simple_lines)
        assert lines
        assert set(lines) <= known
        assert set(graph.optional) <= set(lines)


def test_every_counter_metric_is_in_a_graph():
    lines = set()
    for graph in defined("graph_", graphs.Graph).values():
        lines |= set(graph.compound_lines) | set(graph.simple_lines)
    assert check_metric_names() - lines == {"oposs_freeradius_uptime",
                                            "oposs_freeradius_queue_use_percentage"}


def test_perfometer_on_auth_requests():
    perfs = list(defined("perfometer_", perfometers.Perfometer).values())
    assert [p.segments for p in perfs] == [["oposs_freeradius_auth_requests"]]


def test_graph_and_perfometer_names_do_not_shadow_metrics():
    # Metric, graph and perfometer names share one registry in Checkmk.
    others = {g.name for g in defined("graph_", graphs.Graph).values()}
    others |= {p.name for p in defined("perfometer_", perfometers.Perfometer).values()}
    assert not others & check_metric_names()


def test_ruleset_prefill_matches_default_levels():
    elements = rulesets.rule_spec_oposs_freeradius.parameter_form().elements
    for key, (_kind, levels) in counters.DEFAULT_LEVELS.items():
        assert elements[key].parameter_form.prefill_fixed_levels.value == levels
    busy = elements["threads_busy_upper"].parameter_form
    assert busy.prefill_fixed_levels.value == plugin.DEFAULT_THREADS_BUSY_UPPER[1]
