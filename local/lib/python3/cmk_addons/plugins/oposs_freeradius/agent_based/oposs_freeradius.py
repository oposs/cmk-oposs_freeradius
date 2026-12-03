"""FreeRADIUS status server: section parser and the "FreeRADIUS" service.

The agent plugin prints one JSON line per run, either
{"version": 1, "attributes": {...}} or {"version": 1, "error": "..."}.
"""

import json
import time
from dataclasses import dataclass
from typing import Any, Mapping, MutableMapping, Optional

from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    Metric,
    Result,
    Service,
    State,
    StringTable,
    get_value_store,
    render,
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
    error: Optional[str]


def _parse_payload(payload: Any) -> Optional[Section]:
    if not isinstance(payload, dict) or "version" not in payload:
        return None
    if payload.get("version") != SECTION_VERSION:
        return Section(
            attributes={},
            error="unsupported section version %r, update the agent plugin"
            % payload.get("version"),
        )
    if "error" in payload:
        return Section(attributes={}, error=str(payload["error"]))
    attributes = payload.get("attributes")
    if not isinstance(attributes, dict):
        return None
    return Section(
        attributes={
            str(name): value
            for name, value in attributes.items()
            if isinstance(value, int) and not isinstance(value, bool)
        },
        error=None,
    )


def parse_oposs_freeradius(string_table: StringTable) -> Optional[Section]:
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


def _check_server(attributes: Mapping[str, int], now: float) -> CheckResult:
    start = attributes.get(START_TIME)
    if start is None:
        yield Result(state=State.OK, summary="status server answered")
    else:
        uptime = max(0.0, float(now - start))
        yield Result(state=State.OK, summary="running since %s" % render.datetime(start))
        yield Result(state=State.OK, notice="Uptime: %s" % render.timespan(uptime))
        yield Metric("oposs_freeradius_uptime", uptime)

    hup = attributes.get(HUP_TIME)
    if hup is not None:
        if start is not None and hup == start:
            yield Result(state=State.OK, notice="never reloaded")
        else:
            ago = max(0.0, float(now - hup))
            yield Result(state=State.OK, notice="Last reload: %s ago" % render.timespan(ago))

    threads = [(label, attributes[name]) for label, name in THREADS if name in attributes]
    if threads:
        yield Result(
            state=State.OK,
            summary="threads " + " / ".join("%d %s" % (value, label) for label, value in threads),
        )


def check_freeradius(
    params: Mapping[str, Any],
    section: Section,
    value_store: MutableMapping[str, Any],
    now: float,
) -> CheckResult:
    """The testable core of the check; time and value store come from outside."""
    if section.error is not None:
        yield Result(state=State.CRIT, summary=section.error)
        return
    yield from _check_server(section.attributes, now)


def check_oposs_freeradius(params: Mapping[str, Any], section: Section) -> CheckResult:
    yield from check_freeradius(params, section, get_value_store(), time.time())


check_plugin_oposs_freeradius = CheckPlugin(
    name="oposs_freeradius",
    service_name="FreeRADIUS",
    sections=["oposs_freeradius"],
    discovery_function=discover_oposs_freeradius,
    check_function=check_oposs_freeradius,
    check_ruleset_name="oposs_freeradius",
    check_default_parameters={},
)
