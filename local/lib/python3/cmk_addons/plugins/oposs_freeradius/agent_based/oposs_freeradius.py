"""FreeRADIUS status server: section parser and the "FreeRADIUS" service.

The agent plugin prints one JSON line per run, either
{"version": 1, "time": <sample time>, "attributes": {...},
"default_secret": <bool>} or {"version": 1, "error": "..."}. Older agent
plugins send no "time" and no "default_secret".
"""

# Create release PR writes the released version here (version_files in
# .github/repo-infra.json)
__version__ = "1.0.3"

import json
import time
from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    GetRateError,
    Result,
    Service,
    State,
    StringTable,
    check_levels,
    get_average,
    get_rate,
    get_value_store,
    render,
)
from cmk_addons.plugins.oposs_freeradius.lib.oposs_freeradius_counters import (
    DEFAULT_LEVELS,
    GROUPS,
    LENGTH,
    PERCENT,
    PPS,
    SUMMARY_KEYS,
    Group,
    metric_name,
    param_key,
)

SECTION_VERSION = 1

START_TIME = "FreeRADIUS-Stats-Start-Time"
HUP_TIME = "FreeRADIUS-Stats-HUP-Time"
THREADS = (
    ("active", "FreeRADIUS-Stats-Threads-Active"),
    ("total", "FreeRADIUS-Stats-Threads-Total"),
    ("max", "FreeRADIUS-Stats-Threads-Max"),
)


@dataclass(frozen=True)
class Section:
    attributes: Mapping[str, int]
    error: str | None
    # When the agent plugin received the counters; None for older plugins.
    time: float | None = None
    # Whether the status server accepts the FreeRADIUS example secret;
    # None for older plugins.
    default_secret: bool | None = None


def _parse_payload(payload: Any) -> Section | None:
    if not isinstance(payload, dict) or "version" not in payload:
        return None
    if payload.get("version") != SECTION_VERSION:
        return Section(
            attributes={},
            error=(
                f"unsupported section version {payload.get('version')!r},"
                " update the agent plugin"
            ),
        )
    if "error" in payload:
        return Section(attributes={}, error=str(payload["error"]))
    attributes = payload.get("attributes")
    if not isinstance(attributes, dict):
        return None
    sample_time = payload.get("time")
    if isinstance(sample_time, bool) or not isinstance(sample_time, (int, float)):
        sample_time = None
    default_secret = payload.get("default_secret")
    if not isinstance(default_secret, bool):
        default_secret = None
    return Section(
        attributes={
            str(name): value
            for name, value in attributes.items()
            if isinstance(value, int) and not isinstance(value, bool)
        },
        error=None,
        time=None if sample_time is None else float(sample_time),
        default_secret=default_secret,
    )


def parse_oposs_freeradius(string_table: StringTable) -> Section | None:
    # The newest line wins should the section ever contain more than one.
    for row in reversed(string_table):
        if not row:
            continue
        try:
            payload = json.loads(row[0])
        except ValueError:
            continue
        section = _parse_payload(payload)
        if section is not None:
            return section
    return None


agent_section_oposs_freeradius = AgentSection(
    name="oposs_freeradius",
    parse_function=parse_oposs_freeradius,
)


def discover_oposs_freeradius(section: Section) -> DiscoveryResult:
    # Also when the section holds an error, so a broken query is visible.
    yield Service()


# A server that started less than 10 minutes ago is WARN: it was restarted.
DEFAULT_UPTIME_LOWER = ("fixed", (600.0, 0.0))
# All worker threads busy means new requests wait in the queue.
DEFAULT_THREADS_BUSY_UPPER = ("fixed", (80.0, 95.0))


def _render_start(timestamp: float) -> str:
    """Local time of the site in the style of "Dec 5 2026 06:45:46 CET"."""
    moment = datetime.fromtimestamp(timestamp).astimezone()
    return f"{moment:%b} {moment.day} {moment:%Y %H:%M:%S %Z}"


def _check_server(
    params: Mapping[str, Any], attributes: Mapping[str, int], now: float
) -> CheckResult:
    start = attributes.get(START_TIME)
    if start is None:
        yield Result(state=State.OK, summary="status server answered")
    else:
        uptime = max(0.0, float(now - start))
        yield Result(state=State.OK, summary=f"running since {_render_start(start)}")
        yield from check_levels(
            uptime,
            levels_lower=params.get("uptime_lower"),
            metric_name="oposs_freeradius_uptime",
            label="Uptime",
            render_func=render.timespan,
            notice_only=True,
        )

    hup = attributes.get(HUP_TIME)
    if hup is not None:
        if start is not None and hup == start:
            yield Result(state=State.OK, notice="never reloaded")
        else:
            ago = max(0.0, float(now - hup))
            yield Result(state=State.OK, notice=f"Last reload: {render.timespan(ago)} ago")

    threads = [(label, attributes[name]) for label, name in THREADS if name in attributes]
    if threads:
        yield Result(
            state=State.OK,
            summary="threads " + " / ".join(f"{int(value)} {label}" for label, value in threads),
        )
    active = attributes.get(THREADS[0][1])
    maximum = attributes.get(THREADS[2][1])
    # radiusd -X runs single-threaded and reports 0 for all thread counts.
    if active is not None and maximum:
        yield from check_levels(
            100.0 * active / maximum,
            levels_upper=params.get("threads_busy_upper"),
            label="Threads busy",
            render_func=render.percent,
            notice_only=True,
        )


_RENDER: Mapping[str, Callable[[float], str]] = {
    LENGTH: lambda v: f"{int(v)}",
    PPS: lambda v: f"{int(v)}/s",
    PERCENT: lambda v: f"{int(v)} %",
}


def _render_rate(value: float) -> str:
    return f"{value:.2f}/s"


def _rate_key(name: str) -> str:
    return name + ".last_rate"


def _counter_rate(
    value_store: MutableMapping[str, Any],
    name: str,
    raw: int,
    now: float,
    sample_time: float | None,
) -> float | None:
    """The rate of one counter, or None while there is none yet.

    The agent plugin may run asynchronously (cached output): the same sample
    then reaches several checks. A repeated sample yields the last rate again
    rather than 0/s now and a spike once a fresh sample arrives.
    """
    if sample_time is not None:
        last = value_store.get(name)
        if isinstance(last, tuple) and len(last) == 2 and last[0] == sample_time:
            return value_store.get(_rate_key(name))
    try:
        # raise_overflow: a counter that went down (restart) is skipped once.
        rate = get_rate(value_store, name, now if sample_time is None else sample_time,
                        raw, raise_overflow=True)
    except GetRateError:
        value_store.pop(_rate_key(name), None)
        return None
    value_store[_rate_key(name)] = rate
    return rate


def _check_group(
    group: Group,
    params: Mapping[str, Any],
    attributes: Mapping[str, int],
    value_store: MutableMapping[str, Any],
    now: float,
    sample_time: float | None = None,
    rates: dict[str, float] | None = None,
) -> tuple[list[Any], int, int]:
    """Results of one group, the number of rate counters seen and of rates computed.

    Computed rates are also stored in `rates` by metric name.
    """
    output: list[Any] = []
    seen = computed = 0
    for counter in group.counters:
        if counter.attribute not in attributes:
            continue
        raw = attributes[counter.attribute]
        name = metric_name(group, counter)
        if group.rate:
            seen += 1
            rate = _counter_rate(value_store, name, raw, now, sample_time)
            if rate is None:
                continue
            value = rate
            computed += 1
            if rates is not None:
                rates[name] = rate
            render_func = _render_rate
        else:
            value = float(raw)
            render_func = _RENDER[counter.kind]
        output.extend(check_levels(
            value,
            levels_upper=params.get(param_key(group, counter, "upper")),
            levels_lower=params.get(param_key(group, counter, "lower")),
            metric_name=name,
            label=f"{group.label} {counter.label}",
            render_func=render_func,
            notice_only=(group.name, counter.key) not in SUMMARY_KEYS,
        ))
    return output, seen, computed


def check_freeradius(
    params: Mapping[str, Any],
    section: Section,
    value_store: MutableMapping[str, Any],
    now: float,
) -> CheckResult:
    """The testable core of the check; time and value store come from outside."""
    # Checkmk merges the defaults into the rule already; tests call this
    # directly with only the parameters they set.
    params = {**DEFAULT_PARAMETERS, **params}
    if section.error is not None:
        yield Result(state=State.CRIT, summary=section.error)
        return
    yield from _check_server(params, section.attributes, now)
    if section.default_secret:
        yield Result(
            state=State(params.get("default_secret_state")),
            summary="status server uses the default secret",
        )

    seen = computed = 0
    rates: dict[str, float] = {}
    for group in GROUPS:
        output, group_seen, group_computed = _check_group(
            group, params, section.attributes, value_store, now, section.time, rates)
        seen += group_seen
        computed += group_computed
        yield from output
    if seen and not computed:
        yield Result(state=State.OK, summary="Collecting data")
    for ratio in RATIOS:
        yield from _check_ratio(ratio, params, rates, value_store,
                                now if section.time is None else section.time)


@dataclass(frozen=True)
class Ratio:
    """A ratio of two averaged rates, with levels and a minimum traffic."""

    name: str  # metric name and value store key
    label: str
    numerator: str  # metric names of the rates
    denominator: str
    traffic: str  # rate that must reach the minimum for levels to apply
    traffic_label: str
    levels_key: str
    min_rate_key: str
    upper: bool  # True: levels_upper, False: levels_lower


# The reject ratio divides by responses rather than requests: dropped and
# duplicate requests get no response and would lower the ratio. On
# 2026-12-08 a production installation lost its database for 1.5 hours;
# auth responses were 99 to 100 % rejects (normally 60 to 74 %, where one
# of two redundant requests is rejected on purpose) and accounting answered
# 0 to 36 % of its requests while the service stayed OK. Its normal acct
# rate of 0.10 to 0.16/s sets the acct minimum rate at 0.05/s; a 10 minute
# horizon took about 31 minutes to reach CRIT on the reject ratio, 5 about 16.
RATIOS = (
    Ratio("oposs_freeradius_auth_reject_ratio", "Auth reject ratio",
          "oposs_freeradius_auth_rejects", "oposs_freeradius_auth_responses",
          "oposs_freeradius_auth_requests", "auth requests",
          "auth_reject_ratio_upper", "auth_reject_ratio_min_rate", upper=True),
    Ratio("oposs_freeradius_acct_response_ratio", "Acct response ratio",
          "oposs_freeradius_acct_responses", "oposs_freeradius_acct_requests",
          "oposs_freeradius_acct_requests", "acct requests",
          "acct_response_ratio_lower", "acct_response_ratio_min_rate", upper=False),
)

DEFAULT_RATIO_PARAMETERS: Mapping[str, Any] = {
    "ratio_average_minutes": 5,
    "auth_reject_ratio_upper": ("fixed", (90.0, 97.0)),
    "auth_reject_ratio_min_rate": 0.3,
    "acct_response_ratio_lower": ("fixed", (80.0, 50.0)),
    "acct_response_ratio_min_rate": 0.05,
}

DEFAULT_PARAMETERS: Mapping[str, Any] = {
    **DEFAULT_LEVELS,
    "uptime_lower": DEFAULT_UPTIME_LOWER,
    "threads_busy_upper": DEFAULT_THREADS_BUSY_UPPER,
    "default_secret_state": State.WARN.value,
    **DEFAULT_RATIO_PARAMETERS,
}


def _param(params: Mapping[str, Any], key: str) -> Any:
    return params.get(key, DEFAULT_RATIO_PARAMETERS[key])


def _check_ratio(
    ratio: Ratio,
    params: Mapping[str, Any],
    rates: Mapping[str, float],
    value_store: MutableMapping[str, Any],
    timestamp: float,
) -> CheckResult:
    """The ratio of the averaged rates, judged only with enough traffic.

    The two rates are averaged separately and then divided, so a minute
    with one request weighs less than a minute with a hundred. Nothing is
    fed into the averages while a rate is missing (first run, counter
    reset): the run shows no ratio and the averages stay consistent.
    """
    names = (ratio.numerator, ratio.denominator, ratio.traffic)
    if any(name not in rates for name in names):
        return
    minutes = float(_param(params, "ratio_average_minutes"))
    # The acct ratio uses the request rate twice; it is averaged once.
    average = {
        name: get_average(value_store, f"{ratio.name}.avg.{name}", timestamp,
                          rates[name], minutes)
        for name in dict.fromkeys(names)
    }
    numerator = average[ratio.numerator]
    denominator = average[ratio.denominator]
    traffic = average[ratio.traffic]
    if denominator <= 0:
        return
    value = min(100.0, 100.0 * numerator / denominator)
    min_rate = float(_param(params, ratio.min_rate_key))
    enough = traffic >= min_rate
    levels = _param(params, ratio.levels_key) if enough else None
    yield from check_levels(
        value,
        levels_upper=levels if ratio.upper else None,
        levels_lower=None if ratio.upper else levels,
        metric_name=ratio.name,
        label=f"{ratio.label} ({minutes:g} min average)",
        render_func=render.percent,
        notice_only=True,
    )
    if not enough:
        yield Result(
            state=State.OK,
            notice=(f"{ratio.label} not evaluated: {ratio.traffic_label} "
                    f"{_render_rate(traffic)} below {_render_rate(min_rate)}"),
        )


def check_oposs_freeradius(params: Mapping[str, Any], section: Section) -> CheckResult:
    yield from check_freeradius(params, section, get_value_store(), time.time())


check_plugin_oposs_freeradius = CheckPlugin(
    name="oposs_freeradius",
    service_name="FreeRADIUS",
    sections=["oposs_freeradius"],
    discovery_function=discover_oposs_freeradius,
    check_function=check_oposs_freeradius,
    check_ruleset_name="oposs_freeradius",
    check_default_parameters=dict(DEFAULT_PARAMETERS),
)
