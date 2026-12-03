"""Metrics, graphs and the perfometer of the FreeRADIUS service.

The metric, graph and perfometer variables are generated from the counter
tables, so every counter the check can emit is defined here. Checkmk picks
them up by their module-level names (metric_*, graph_*, perfometer_*).
"""

from typing import Dict

from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph
from cmk.graphing.v1.metrics import Color, DecimalNotation, Metric, TimeNotation, Unit
from cmk.graphing.v1.perfometers import Closed, FocusRange, Open, Perfometer

from cmk_addons.plugins.oposs_freeradius.lib.counters import (
    LENGTH,
    PERCENT,
    PPS,
    GROUPS,
    Counter,
    Group,
    metric_name,
)

_RATE_UNIT = Unit(DecimalNotation("/s"))
_UNITS = {
    LENGTH: Unit(DecimalNotation("")),
    PPS: Unit(DecimalNotation("/s")),
    PERCENT: Unit(DecimalNotation("%")),
}

_COLORS: Dict[str, Color] = {
    "requests": Color.BLUE,
    "responses": Color.GREEN,
    "accepts": Color.DARK_GREEN,
    "rejects": Color.ORANGE,
    "challenges": Color.PURPLE,
    "dropped": Color.RED,
    "duplicate": Color.YELLOW,
    "malformed": Color.DARK_RED,
    "invalid": Color.PINK,
    "unknown_types": Color.BROWN,
    "conflicts": Color.DARK_ORANGE,
    "len_internal": Color.GRAY,
    "len_proxy": Color.PURPLE,
    "len_auth": Color.BLUE,
    "len_acct": Color.GREEN,
    "len_detail": Color.ORANGE,
    "pps_in": Color.CYAN,
    "pps_out": Color.DARK_BLUE,
    "use_percentage": Color.DARK_CYAN,
}

_TRAFFIC = ("requests", "responses", "accepts", "rejects", "challenges")
_ERRORS = ("dropped", "duplicate", "malformed", "invalid", "unknown_types", "conflicts")
# Conflict counters (attributes 191/192) are missing on older FreeRADIUS 3.0
# servers; the error graph must still be drawn there.
_OPTIONAL = ("conflicts",)


def _metric(group: Group, counter: Counter) -> Metric:
    return Metric(
        name=metric_name(group, counter),
        title=Title("%s %s") % (group.title, counter.label),
        unit=_RATE_UNIT if group.rate else _UNITS[counter.kind],
        color=_COLORS[counter.key],
    )


def _graph(group: Group, suffix: str, title: str, keys: tuple, stacked: bool) -> Graph:
    names = [metric_name(group, c) for c in group.counters if c.key in keys]
    optional = [metric_name(group, c) for c in group.counters if c.key in _OPTIONAL]
    return Graph(
        name="oposs_freeradius_%s_%s" % (group.name, suffix),
        title=Title("FreeRADIUS %s") % ("%s %s" % (group.title, title)),
        compound_lines=names if stacked else (),
        simple_lines=() if stacked else names,
        optional=[n for n in optional if n in names],
    )


metric_oposs_freeradius_uptime = Metric(
    name="oposs_freeradius_uptime",
    title=Title("FreeRADIUS uptime"),
    unit=Unit(TimeNotation()),
    color=Color.DARK_GREEN,
)

for _group in GROUPS:
    for _counter in _group.counters:
        globals()["metric_" + metric_name(_group, _counter)] = _metric(_group, _counter)
    if _group.rate:
        globals()["graph_oposs_freeradius_%s_traffic" % _group.name] = _graph(
            _group, "traffic", "traffic", _TRAFFIC, stacked=False)
        globals()["graph_oposs_freeradius_%s_errors" % _group.name] = _graph(
            _group, "errors", "errors", _ERRORS, stacked=True)
    else:
        globals()["graph_oposs_freeradius_%s_length" % _group.name] = _graph(
            _group, "length", "lengths", ("len_internal", "len_proxy", "len_auth",
                                          "len_acct", "len_detail"), stacked=True)
        globals()["graph_oposs_freeradius_%s_pps" % _group.name] = _graph(
            _group, "pps", "packets per second", ("pps_in", "pps_out"), stacked=False)

# Checkmk shows one perfometer per service: the first whose metrics all
# exist. A second one (e.g. queue use) would make the choice depend on load
# order, so there is exactly one, on the main traffic figure.
perfometer_oposs_freeradius_auth_requests_rate = Perfometer(
    name="oposs_freeradius_auth_requests_rate",
    focus_range=FocusRange(Closed(0), Open(100)),
    segments=["oposs_freeradius_auth_requests"],
)
