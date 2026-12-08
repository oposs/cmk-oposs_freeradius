"""Section parser and check plugins on the Checkmk side."""

import json
import pathlib

import pytest
from cmk.agent_based.v2 import Metric, Result, Service, State
from cmk_addons.plugins.oposs_freeradius.agent_based import oposs_freeradius as plugin
from cmk_addons.plugins.oposs_freeradius.lib import (
    oposs_freeradius_counters as counters,
)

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
    assert check.check_default_parameters == plugin.DEFAULT_PARAMETERS
    assert set(plugin.DEFAULT_RATIO_PARAMETERS) <= set(check.check_default_parameters)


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
    monkeypatch.setattr(plugin, "get_value_store", dict)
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


# --- counters ---------------------------------------------------------------


def metrics_of(output):
    return {m.name: m.value for m in output if isinstance(m, Metric)}


def auth_only(**values):
    names = {
        "requests": "FreeRADIUS-Total-Access-Requests",
        "rejects": "FreeRADIUS-Total-Access-Rejects",
        "accepts": "FreeRADIUS-Total-Access-Accepts",
    }
    return ok_section({names[k]: v for k, v in values.items()})


def test_counter_first_run_collecting():
    output = run(auth_only(requests=100, rejects=4), store={})
    assert Result(state=State.OK, summary="Collecting data") in output
    assert [r for r in results_of(output) if r.summary == "Collecting data"] == [
        Result(state=State.OK, summary="Collecting data")]
    assert metrics_of(output) == {}


def test_counter_rate():
    store = {}
    run(auth_only(requests=100), store=store, at=1000.0)
    output = run(auth_only(requests=150), store=store, at=1010.0)
    assert metrics_of(output)["oposs_freeradius_auth_requests"] == 5.0
    assert not any(r.summary == "Collecting data" for r in results_of(output))
    assert any(r.summary.startswith("Auth requests: 5.00/s") for r in results_of(output))


def test_counter_reset_no_negative():
    store = {}
    run(auth_only(requests=100, rejects=50), store=store, at=1000.0)
    output = run(auth_only(requests=150, rejects=3), store=store, at=1010.0)
    metrics = metrics_of(output)
    assert "oposs_freeradius_auth_rejects" not in metrics
    assert metrics["oposs_freeradius_auth_requests"] == 5.0
    assert all(v >= 0 for v in metrics.values())
    # The counter that went down rates normally on the next run.
    output = run(auth_only(requests=160, rejects=13), store=store, at=1020.0)
    assert metrics_of(output)["oposs_freeradius_auth_rejects"] == 1.0


def test_counter_upper_level_warn():
    store = {}
    params = {"auth_rejects_upper": ("fixed", (1.0, 5.0))}
    run(auth_only(rejects=0), params=params, store=store, at=1000.0)
    output = run(auth_only(rejects=20), params=params, store=store, at=1010.0)
    assert State.WARN in {r.state for r in results_of(output)}


def test_breached_notice_counter_is_visible():
    store = {}
    attrs = {"FreeRADIUS-Total-Auth-Dropped-Requests": 0}
    params = {"auth_dropped_upper": ("fixed", (1.0, 5.0))}
    run(ok_section(attrs), params=params, store=store, at=1000.0)
    output = run(ok_section({"FreeRADIUS-Total-Auth-Dropped-Requests": 100}),
                 params=params, store=store, at=1010.0)
    crit = [r for r in results_of(output) if r.state is State.CRIT]
    assert crit and crit[0].summary.startswith("Auth dropped")


def test_lower_level():
    store = {}
    params = {"acct_requests_lower": ("fixed", (5.0, 1.0))}
    attr = "FreeRADIUS-Total-Accounting-Requests"
    run(ok_section({attr: 0}), params=params, store=store, at=1000.0)
    output = run(ok_section({attr: 30}), params=params, store=store, at=1010.0)
    assert State.WARN in {r.state for r in results_of(output)}


def test_summary_and_details_split():
    store = {}
    attributes = recorded_attributes()
    run(ok_section(attributes), store=store, at=START + 10)
    output = run(ok_section(attributes), store=store, at=START + 20)
    summaries = [r.summary for r in results_of(output) if r.summary]
    labels = [s.split(":")[0] for s in summaries if s.endswith("/s")]
    assert labels == ["Auth requests", "Auth accepts", "Auth rejects", "Acct requests"]
    assert any(r.details.startswith("Proxy acct dropped") for r in results_of(output))


def test_queue_gauge_no_store_needed():
    output = run(ok_section({"FreeRADIUS-Queue-Len-Auth": 3,
                             "FreeRADIUS-Queue-Use-Percentage": 12}), store={})
    metrics = metrics_of(output)
    assert metrics["oposs_freeradius_queue_len_auth"] == 3
    assert metrics["oposs_freeradius_queue_use_percentage"] == 12
    assert not any(r.summary == "Collecting data" for r in results_of(output))


def test_all_recorded_counters_become_metrics():
    store = {}
    attributes = recorded_attributes()
    run(ok_section(attributes), store=store, at=START + 10)
    output = run(ok_section(attributes), store=store, at=START + 20)
    expected = {counters.metric_name(g, c) for g in counters.GROUPS for c in g.counters
                if c.attribute in attributes}
    assert set(metrics_of(output)) == expected | {"oposs_freeradius_uptime"}


def test_error_section_has_no_counters():
    output = run(plugin.Section(attributes={}, error="boom"), store={})
    assert metrics_of(output) == {}


# --- asynchronous agent plugin (cached output) ------------------------------


def sampled(sample_time, **values):
    section = auth_only(**values)
    return plugin.Section(attributes=section.attributes, error=None, time=sample_time)


def test_parse_carries_sample_time():
    section = plugin.parse_oposs_freeradius(payload_table(
        {"version": 1, "time": 1796312504.25, "attributes": {"FreeRADIUS-Total-Access-Requests": 2}}))
    assert section.time == 1796312504.25
    assert section.attributes == {"FreeRADIUS-Total-Access-Requests": 2}


def test_parse_without_sample_time():
    section = plugin.parse_oposs_freeradius(payload_table({"version": 1, "attributes": {}}))
    assert section.time is None


def test_cached_output_repeats_previous_rate_without_spike():
    store = {}
    run(sampled(1000.0, requests=100), store=store, at=1005.0)
    output = run(sampled(1300.0, requests=400), store=store, at=1305.0)
    assert metrics_of(output)["oposs_freeradius_auth_requests"] == 1.0
    # The agent plugin runs every 300 s, the check every 60 s: cached output.
    output = run(sampled(1300.0, requests=400), store=store, at=1365.0)
    assert metrics_of(output)["oposs_freeradius_auth_requests"] == 1.0
    assert not any(r.summary == "Collecting data" for r in results_of(output))
    output = run(sampled(1300.0, requests=400), store=store, at=1425.0)
    assert metrics_of(output)["oposs_freeradius_auth_requests"] == 1.0
    # The next fresh sample covers 300 s, not the 60 s since the last check.
    output = run(sampled(1600.0, requests=700), store=store, at=1605.0)
    assert metrics_of(output)["oposs_freeradius_auth_requests"] == 1.0


def test_cached_output_before_first_rate_is_collecting():
    store = {}
    run(sampled(1000.0, requests=100), store=store, at=1005.0)
    output = run(sampled(1000.0, requests=100), store=store, at=1065.0)
    assert Result(state=State.OK, summary="Collecting data") in output
    assert metrics_of(output) == {}


def test_three_samples_300s_apart_with_checks_in_between():
    store = {}
    seen = []
    for sample_time, requests in ((0.0, 0), (300.0, 600), (600.0, 1500)):
        for offset in (10.0, 70.0, 130.0, 190.0, 250.0):
            output = run(sampled(1000.0 + sample_time, requests=requests),
                         store=store, at=1000.0 + sample_time + offset)
            seen.append(metrics_of(output).get("oposs_freeradius_auth_requests"))
    assert seen == [None] * 5 + [2.0] * 5 + [3.0] * 5


def test_queue_gauge_unaffected_by_cached_output():
    store = {}
    section = plugin.Section(attributes={"FreeRADIUS-Queue-Len-Auth": 3}, error=None,
                             time=1000.0)
    run(section, store=store, at=1005.0)
    output = run(section, store=store, at=1065.0)
    assert metrics_of(output)["oposs_freeradius_queue_len_auth"] == 3


# --- start time format, restart detection, default secret -------------------


def test_running_since_uses_local_time_with_zone(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Zurich")
    plugin.time.tzset()
    try:
        # 2026-12-05 05:45:46 UTC
        output = run(ok_section({"FreeRADIUS-Stats-Start-Time": 1796449546}),
                     at=1796449546 + 3600)
    finally:
        monkeypatch.delenv("TZ")
        plugin.time.tzset()
    assert results_of(output)[0].summary == "running since Dec 5 2026 06:45:46 CET"


def test_uptime_below_default_level_warns():
    output = run(ok_section(recorded_attributes()), at=START + 300)
    states = {r.state for r in results_of(output)}
    assert State.WARN in states
    warn = [r for r in results_of(output) if r.state is State.WARN]
    assert len(warn) == 1
    assert warn[0].summary.startswith("Uptime: 5 minutes")
    assert Metric("oposs_freeradius_uptime", 300.0) in output


def test_uptime_above_default_level_is_ok():
    output = run(ok_section(recorded_attributes()), at=START + 601)
    assert all(r.state is State.OK for r in results_of(output))


def test_uptime_levels_can_be_turned_off():
    output = run(ok_section(recorded_attributes()),
                 params={"uptime_lower": ("no_levels", None)}, at=START + 60)
    assert all(r.state is State.OK for r in results_of(output))


def test_uptime_levels_from_rule():
    output = run(ok_section(recorded_attributes()),
                 params={"uptime_lower": ("fixed", (7200.0, 1800.0))}, at=START + 600)
    assert State.CRIT in {r.state for r in results_of(output)}


def test_default_secret_warns_by_default():
    section = plugin.Section(attributes=recorded_attributes(), error=None, default_secret=True)
    output = run(section)
    warn = [r for r in results_of(output) if r.state is State.WARN]
    assert [r.summary for r in warn] == ["status server uses the default secret"]


def test_default_secret_state_from_rule():
    section = plugin.Section(attributes=recorded_attributes(), error=None, default_secret=True)
    output = run(section, params={"default_secret_state": 0})
    assert all(r.state is State.OK for r in results_of(output))
    assert any("default secret" in r.details for r in results_of(output))


def test_own_secret_or_old_agent_says_nothing():
    for flag in (False, None):
        section = plugin.Section(attributes=recorded_attributes(), error=None,
                                 default_secret=flag)
        output = run(section)
        assert not any("default secret" in r.details for r in results_of(output))


def test_parse_default_secret_flag():
    for flag in (True, False):
        section = plugin.parse_oposs_freeradius(payload_table(
            {"version": 1, "attributes": {}, "default_secret": flag}))
        assert section.default_secret is flag
    section = plugin.parse_oposs_freeradius(payload_table({"version": 1, "attributes": {}}))
    assert section.default_secret is None
    section = plugin.parse_oposs_freeradius(payload_table(
        {"version": 1, "attributes": {}, "default_secret": "yes"}))
    assert section.default_secret is None


# --- response ratios --------------------------------------------------------

AUTH_REJECT = "oposs_freeradius_auth_reject_ratio"
ACCT_RESPONSE = "oposs_freeradius_acct_response_ratio"


class Traffic:
    """Counters of a server that is sampled once a minute.

    Each minute adds `auth` auth requests (all answered, `reject` of them
    rejected) and `acct` acct requests (`answered` of them answered).
    """

    def __init__(self):
        self.store = {}
        self.at = 1_000_000.0
        self.counters = dict.fromkeys(
            ("auth_requests", "auth_responses", "auth_rejects", "auth_accepts",
             "acct_requests", "acct_responses"), 0)

    def section(self):
        c = self.counters
        return plugin.Section(attributes={
            "FreeRADIUS-Total-Access-Requests": c["auth_requests"],
            "FreeRADIUS-Total-Auth-Responses": c["auth_responses"],
            "FreeRADIUS-Total-Access-Rejects": c["auth_rejects"],
            "FreeRADIUS-Total-Access-Accepts": c["auth_accepts"],
            "FreeRADIUS-Total-Accounting-Requests": c["acct_requests"],
            "FreeRADIUS-Total-Accounting-Responses": c["acct_responses"],
        }, error=None, time=self.at)

    def minutes(self, count, auth, reject, acct, answered, params=None):
        output = run(self.section(), params=params, store=self.store, at=self.at)
        for _ in range(count):
            self.at += 60.0
            c = self.counters
            c["auth_requests"] += round(auth * 60)
            c["auth_responses"] += round(auth * 60)
            c["auth_rejects"] += round(auth * 60 * reject)
            c["auth_accepts"] += round(auth * 60) - round(auth * 60 * reject)
            c["acct_requests"] += round(acct * 60)
            c["acct_responses"] += round(acct * 60 * answered)
            output = run(self.section(), params=params, store=self.store, at=self.at)
        return output


def ratio_results(output, label):
    return [r for r in results_of(output) if label in (r.summary or r.details)]


def worst(output):
    return State.worst(*(r.state for r in results_of(output)))


def normal(traffic, count=30, params=None):
    # Normal operation of a production installation: 74 % of the auth
    # responses are rejects (one of two redundant requests is rejected on
    # purpose), accounting is answered.
    return traffic.minutes(count, auth=2.0, reject=0.74, acct=1.0, answered=1.0,
                           params=params)


def outage(traffic, count, params=None):
    # The database outage of 2026-12-08: every auth request is rejected and
    # accounting is not answered.
    return traffic.minutes(count, auth=2.0, reject=1.0, acct=1.0, answered=0.0,
                           params=params)


def test_ratios_normal_operation_ok():
    output = normal(Traffic())
    assert worst(output) is State.OK
    metrics = metrics_of(output)
    assert metrics[AUTH_REJECT] == pytest.approx(74.0, abs=0.5)
    assert metrics[ACCT_RESPONSE] == pytest.approx(100.0)
    # Within levels the ratios stay out of the summary.
    assert not any("ratio" in r.summary for r in results_of(output) if r.summary)
    assert ratio_results(output, "Auth reject ratio (5 min average)")
    assert ratio_results(output, "Acct response ratio (5 min average)")


def test_ratio_metrics_carry_levels():
    output = normal(Traffic())
    metrics = {m.name: m for m in output if isinstance(m, Metric)}
    assert metrics[AUTH_REJECT].levels == (90.0, 97.0)
    # Lower levels are not attached to metrics by check_levels.
    assert metrics[ACCT_RESPONSE].value == pytest.approx(100.0)


def test_ratios_outage_crit_after_averaging():
    traffic = Traffic()
    normal(traffic)
    # One minute of outage does not alarm yet.
    output = outage(traffic, 1)
    assert worst(output) is State.OK
    output = outage(traffic, 60)
    metrics = metrics_of(output)
    assert metrics[AUTH_REJECT] > 97.0
    assert metrics[ACCT_RESPONSE] < 50.0
    crit = [r for r in results_of(output) if r.state is State.CRIT]
    assert [r.summary.split(":")[0] for r in crit] == [
        "Auth reject ratio (5 min average)", "Acct response ratio (5 min average)"]


def test_ratios_outage_escalate_over_time():
    traffic = Traffic()
    normal(traffic)
    states = []
    for _ in range(40):
        output = outage(traffic, 1)
        states.append((ratio_results(output, "Auth reject ratio")[0].state,
                       ratio_results(output, "Acct response ratio")[0].state))
    auth = [a for a, _ in states]
    acct = [b for _, b in states]
    # Accounting drops from 100 % and is CRIT after about 5 minutes; the reject
    # ratio starts from 74 % and is WARN after about 7, CRIT after about 16.
    assert acct[0] is State.OK
    assert State.CRIT in acct[3:6]
    assert auth[:5] == [State.OK] * 5
    assert State.CRIT in auth[14:18]
    assert State.WARN in auth
    assert auth[-1] is State.CRIT
    # Levels escalate and never fall back while the outage lasts.
    order = {State.OK: 0, State.WARN: 1, State.CRIT: 2}
    assert [order[s] for s in auth] == sorted(order[s] for s in auth)
    assert [order[s] for s in acct] == sorted(order[s] for s in acct)


def test_ratios_recover_after_outage():
    traffic = Traffic()
    normal(traffic)
    outage(traffic, 60)
    output = normal(traffic, 60)
    assert worst(output) is State.OK


def test_ratios_low_traffic_not_evaluated():
    traffic = Traffic()
    output = traffic.minutes(30, auth=0.2, reject=1.0, acct=0.03, answered=0.0)
    assert worst(output) is State.OK
    metrics = metrics_of(output)
    assert metrics[AUTH_REJECT] == pytest.approx(100.0)
    assert metrics[ACCT_RESPONSE] == pytest.approx(0.0)
    details = [r.details for r in results_of(output)]
    assert "Auth reject ratio not evaluated: auth requests 0.20/s below 0.30/s" in details
    assert "Acct response ratio not evaluated: acct requests 0.03/s below 0.05/s" in details


def test_ratios_minimum_rate_from_rule():
    params = {"auth_reject_ratio_min_rate": 0.1, "acct_response_ratio_min_rate": 0.02}
    traffic = Traffic()
    output = traffic.minutes(30, auth=0.2, reject=1.0, acct=0.03, answered=0.0, params=params)
    assert worst(output) is State.CRIT


def test_ratios_levels_disabled():
    params = {"auth_reject_ratio_upper": ("no_levels", None),
              "acct_response_ratio_lower": ("no_levels", None)}
    traffic = Traffic()
    normal(traffic, params=params)
    output = outage(traffic, 60, params=params)
    assert worst(output) is State.OK
    metrics = metrics_of(output)
    assert metrics[AUTH_REJECT] > 97.0
    assert metrics[ACCT_RESPONSE] < 50.0


def test_ratios_levels_from_rule():
    params = {"auth_reject_ratio_upper": ("fixed", (70.0, 80.0)),
              "acct_response_ratio_lower": ("fixed", (101.0, 0.0))}
    output = normal(Traffic(), params=params)
    states = {r.summary.split(":")[0]: r.state for r in results_of(output) if r.summary}
    assert states["Auth reject ratio (5 min average)"] is State.WARN
    assert states["Acct response ratio (5 min average)"] is State.WARN


def test_ratios_shorter_horizon_alarms_sooner():
    params = {"ratio_average_minutes": 2}
    traffic = Traffic()
    normal(traffic, params=params)
    output = outage(traffic, 10, params=params)
    crit = [r for r in results_of(output) if r.state is State.CRIT]
    assert [r.summary.split(":")[0] for r in crit] == [
        "Auth reject ratio (2 min average)", "Acct response ratio (2 min average)"]


def test_ratios_first_run_and_counter_reset():
    traffic = Traffic()
    output = traffic.minutes(0, auth=2.0, reject=1.0, acct=1.0, answered=0.0)
    assert AUTH_REJECT not in metrics_of(output)
    assert ACCT_RESPONSE not in metrics_of(output)
    assert worst(output) is State.OK
    normal(traffic)
    # FreeRADIUS restarts: all counters start from zero.
    traffic.counters = dict.fromkeys(traffic.counters, 0)
    traffic.at += 60.0
    output = run(traffic.section(), store=traffic.store, at=traffic.at)
    assert AUTH_REJECT not in metrics_of(output)
    assert worst(output) is State.OK
    output = normal(traffic, 1)
    assert metrics_of(output)[AUTH_REJECT] == pytest.approx(74.0, abs=0.5)
    assert worst(output) is State.OK


def test_ratios_cached_output_counts_once():
    traffic = Traffic()
    normal(traffic)
    outage(traffic, 1)
    before = dict(traffic.store)
    # The same sample checked again (asynchronous agent plugin) changes nothing.
    output = run(traffic.section(), store=traffic.store, at=traffic.at + 30)
    assert traffic.store == before
    assert worst(output) is State.OK


def test_ratios_need_their_counters():
    # Without the response counters (older output) there is no ratio and no error.
    store = {}
    run(auth_only(requests=0, rejects=0), store=store, at=1000.0)
    output = run(auth_only(requests=600, rejects=600), store=store, at=1060.0)
    assert AUTH_REJECT not in metrics_of(output)
    assert worst(output) is State.OK


# --- default levels ----------------------------------------------------------


def test_default_levels_cover_only_error_counters():
    keys = set(counters.DEFAULT_LEVELS)
    assert "auth_dropped_upper" in keys
    assert "acct_dropped_upper" in keys
    assert "proxy_auth_malformed_upper" in keys
    assert "queue_len_auth_upper" in keys
    assert "queue_use_percentage_upper" in keys
    for traffic in ("auth_requests_upper", "auth_rejects_upper", "acct_requests_upper",
                    "queue_len_detail_upper", "queue_pps_in_upper"):
        assert traffic not in keys
    every_key = {counters.param_key(g, c, d)
                 for g in counters.GROUPS for c in g.counters for d in ("upper", "lower")}
    assert keys <= every_key


def _two_samples(changes, interval=60):
    """Run the check on two samples `interval` seconds apart; `changes` grow."""
    first = dict(recorded_attributes())
    second = dict(first)
    for name, increase in changes.items():
        second[name] = first[name] + increase
    store = {}
    run(ok_section(first), store=store, at=START + 3600)
    return run(ok_section(second), store=store, at=START + 3600 + interval)


def test_one_dropped_request_per_minute_is_ok():
    output = _two_samples({"FreeRADIUS-Total-Acct-Dropped-Requests": 1})
    assert all(r.state is State.OK for r in results_of(output))


def test_steady_drops_warn_and_crit():
    warn = _two_samples({"FreeRADIUS-Total-Auth-Dropped-Requests": 12})   # 0.2/s
    assert State.WARN in {r.state for r in results_of(warn)}
    crit = _two_samples({"FreeRADIUS-Total-Auth-Dropped-Requests": 120})  # 2/s
    crit_results = [r for r in results_of(crit) if r.state is State.CRIT]
    assert len(crit_results) == 1
    assert crit_results[0].summary.startswith("Auth dropped: 2.00/s")


def test_high_reject_rate_has_no_default_level():
    output = _two_samples({"FreeRADIUS-Total-Access-Requests": 6000,
                           "FreeRADIUS-Total-Access-Rejects": 6000})
    assert all(r.state is State.OK for r in results_of(output))


def test_default_level_can_be_turned_off():
    first = dict(recorded_attributes())
    second = dict(first, **{"FreeRADIUS-Total-Auth-Dropped-Requests":
                            first["FreeRADIUS-Total-Auth-Dropped-Requests"] + 120})
    params = {"auth_dropped_upper": ("no_levels", None)}
    store = {}
    run(ok_section(first), params=params, store=store, at=START + 3600)
    output = run(ok_section(second), params=params, store=store, at=START + 3660)
    assert all(r.state is State.OK for r in results_of(output))


def test_queue_backlog_warns():
    attributes = dict(recorded_attributes(), **{"FreeRADIUS-Queue-Len-Auth": 150})
    output = run(ok_section(attributes))
    warn = [r for r in results_of(output) if r.state is State.WARN]
    assert [r.summary.split(" (")[0] for r in warn] == ["Queue auth length: 150"]


def _threads(active, maximum):
    return dict(recorded_attributes(), **{"FreeRADIUS-Stats-Threads-Active": active,
                                          "FreeRADIUS-Stats-Threads-Total": maximum,
                                          "FreeRADIUS-Stats-Threads-Max": maximum})


def test_busy_threads_levels():
    assert all(r.state is State.OK for r in results_of(run(ok_section(_threads(8, 32)))))
    warn = run(ok_section(_threads(28, 32)))
    assert [r.summary.split(" (")[0] for r in results_of(warn) if r.state is State.WARN] == [
        "Threads busy: 87.50%"]
    crit = run(ok_section(_threads(32, 32)))
    assert State.CRIT in {r.state for r in results_of(crit)}
