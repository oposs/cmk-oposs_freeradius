"""Section parser and check plugins on the Checkmk side."""

import json
import pathlib

import pytest

from cmk.agent_based.v2 import Metric, Result, Service, State

from cmk_addons.plugins.oposs_freeradius.agent_based import oposs_freeradius as plugin
from cmk_addons.plugins.oposs_freeradius.lib import counters

DATA = pathlib.Path(__file__).resolve().parent / "data"
START = 1796312504


def recorded_attributes():
    return json.loads((DATA / "freeradius_all.json").read_text())


def payload_table(payload):
    return [[json.dumps(payload)]]


def ok_section(attributes):
    return plugin.Section(attributes=attributes, error=None)


# --- parser -----------------------------------------------------------------


def test_parse_ok():
    attributes = recorded_attributes()
    section = plugin.parse_oposs_freeradius(
        payload_table({"version": 1, "attributes": attributes}))
    assert section == plugin.Section(attributes=attributes, error=None)
    assert section.attributes["FreeRADIUS-Total-Access-Requests"] == 2


def test_parse_error():
    section = plugin.parse_oposs_freeradius(
        payload_table({"version": 1, "error": "no reply from 127.0.0.1:18121"}))
    assert section == plugin.Section(attributes={}, error="no reply from 127.0.0.1:18121")


@pytest.mark.parametrize("table", [[["{not json"]], [], [["[1, 2]"]], [["{}"]]])
def test_parse_garbage_returns_none(table):
    assert plugin.parse_oposs_freeradius(table) is None


def test_parse_unknown_version_is_an_error():
    section = plugin.parse_oposs_freeradius(payload_table({"version": 2, "attributes": {}}))
    assert section is not None
    assert "version" in section.error


# --- the FreeRADIUS service: state part ------------------------------------


def run(section, params=None, store=None, at=START + 3600):
    return list(plugin.check_freeradius(
        params or {}, section, {} if store is None else store, at))


def results_of(output):
    return [r for r in output if isinstance(r, Result)]


def test_discovery_yields_one_service():
    assert list(plugin.discover_oposs_freeradius(ok_section(recorded_attributes()))) == [Service()]
    error = plugin.Section(attributes={}, error="boom")
    assert list(plugin.discover_oposs_freeradius(error)) == [Service()]


def test_check_plugin_registration():
    check = plugin.check_plugin_oposs_freeradius
    assert check.name == "oposs_freeradius"
    assert check.service_name == "FreeRADIUS"
    assert check.sections == ["oposs_freeradius"]
    assert check.check_ruleset_name == "oposs_freeradius"
    assert check.check_default_parameters == {}


def test_error_is_crit_and_nothing_else():
    output = run(plugin.Section(attributes={}, error="no reply from 127.0.0.1:18121"))
    assert output == [Result(state=State.CRIT, summary="no reply from 127.0.0.1:18121")]


def test_uptime_and_never_reloaded():
    output = run(ok_section(recorded_attributes()), at=START + 3600)
    assert all(r.state is State.OK for r in results_of(output))
    assert Metric("oposs_freeradius_uptime", 3600.0) in output
    assert results_of(output)[0].summary.startswith("running since ")
    details = " ".join(r.details for r in results_of(output))
    assert "1 hour" in details
    assert "never reloaded" in details


def test_reloaded():
    attributes = dict(recorded_attributes())
    attributes["FreeRADIUS-Stats-HUP-Time"] = START + 7200 - 600
    output = run(ok_section(attributes), at=START + 7200)
    assert all(r.state is State.OK for r in results_of(output))
    details = [r.details for r in results_of(output)]
    assert any(d.startswith("Last reload:") and "10 minutes" in d for d in details)
    assert not any("never reloaded" in d for d in details)


def test_threads_in_summary():
    attributes = dict(recorded_attributes())
    attributes.update({"FreeRADIUS-Stats-Threads-Active": 1,
                       "FreeRADIUS-Stats-Threads-Total": 7,
                       "FreeRADIUS-Stats-Threads-Max": 32})
    output = run(ok_section(attributes))
    assert Result(state=State.OK, summary="threads 1 active / 7 total / 32 max") in output


def test_zero_threads_is_ok():
    # A single-threaded server (radiusd -X) reports 0 for all thread counts.
    output = run(ok_section(recorded_attributes()))
    assert Result(state=State.OK, summary="threads 0 active / 0 total / 0 max") in output


def test_without_start_time_is_ok():
    output = run(ok_section({}))
    assert output
    assert all(r.state is State.OK for r in results_of(output))
    assert not any(isinstance(r, Metric) for r in output)


def test_registered_check_uses_clock(monkeypatch):
    monkeypatch.setattr(plugin.time, "time", lambda: START + 3600)
    monkeypatch.setattr(plugin, "get_value_store", lambda: {})
    output = list(plugin.check_oposs_freeradius({}, ok_section(recorded_attributes())))
    assert Metric("oposs_freeradius_uptime", 3600.0) in output


# --- counter tables ---------------------------------------------------------


def test_metric_names_prefixed():
    names = [counters.metric_name(g, c) for g in counters.GROUPS for c in g.counters]
    assert all(n.startswith("oposs_freeradius_") for n in names)
    assert len(names) == len(set(names))


def test_groups_cover_recorded_attributes():
    """Every counter attribute the real server sends belongs to exactly one counter."""
    mapped = [c.attribute for g in counters.GROUPS for c in g.counters]
    assert len(mapped) == len(set(mapped))
    status_only = {
        "FreeRADIUS-Stats-Start-Time", "FreeRADIUS-Stats-HUP-Time",
        "FreeRADIUS-Stats-Threads-Active", "FreeRADIUS-Stats-Threads-Total",
        "FreeRADIUS-Stats-Threads-Max",
    }
    assert set(recorded_attributes()) - status_only == set(mapped) - {
        "FreeRADIUS-Queue-Use-Percentage"}
