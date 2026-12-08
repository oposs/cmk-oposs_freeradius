"""FreeRADIUS counters, shared by the check, the ruleset and the graphing.

Each counter maps one FreeRADIUS status server attribute to a metric. The
tables are the single place that knows which attributes exist and how they
are grouped, so the check, its ruleset and its graphs cannot drift apart.
"""

from dataclasses import dataclass

# How a counter is shown: a rate in 1/s computed from a growing counter, a
# queue length, a packets-per-second gauge or a percentage gauge.
RATE = "rate"
LENGTH = "length"
PPS = "pps"
PERCENT = "percent"


@dataclass(frozen=True)
class Counter:
    key: str
    attribute: str
    label: str
    kind: str = RATE


@dataclass(frozen=True)
class Group:
    name: str
    title: str  # used in graph and ruleset titles
    label: str  # prefixed to each counter label in the service output
    rate: bool
    counters: tuple[Counter, ...]


_P = "FreeRADIUS-"


def _auth_counters(total, auth, with_conflicts):
    """Counters of an authentication group.

    `total` is the request/accept/... prefix (Total-Access or
    Total-Proxy-Access), `auth` the one for responses and errors
    (Total-Auth or Total-Proxy-Auth).
    """
    found = (
        Counter("requests", _P + total + "-Requests", "requests"),
        Counter("responses", _P + auth + "-Responses", "responses"),
        Counter("accepts", _P + total + "-Accepts", "accepts"),
        Counter("rejects", _P + total + "-Rejects", "rejects"),
        Counter("challenges", _P + total + "-Challenges", "challenges"),
        Counter("dropped", _P + auth + "-Dropped-Requests", "dropped"),
        Counter("duplicate", _P + auth + "-Duplicate-Requests", "duplicates"),
        Counter("malformed", _P + auth + "-Malformed-Requests", "malformed"),
        Counter("invalid", _P + auth + "-Invalid-Requests", "invalid"),
        Counter("unknown_types", _P + auth + "-Unknown-Types", "unknown types"),
    )
    if with_conflicts:
        found += (Counter("conflicts", _P + auth + "-Conflicts", "conflicts"),)
    return found


def _acct_counters(total, acct, with_conflicts):
    found = (
        Counter("requests", _P + total + "-Requests", "requests"),
        Counter("responses", _P + total + "-Responses", "responses"),
        Counter("dropped", _P + acct + "-Dropped-Requests", "dropped"),
        Counter("duplicate", _P + acct + "-Duplicate-Requests", "duplicates"),
        Counter("malformed", _P + acct + "-Malformed-Requests", "malformed"),
        Counter("invalid", _P + acct + "-Invalid-Requests", "invalid"),
        Counter("unknown_types", _P + acct + "-Unknown-Types", "unknown types"),
    )
    if with_conflicts:
        found += (Counter("conflicts", _P + acct + "-Conflicts", "conflicts"),)
    return found


GROUPS: tuple[Group, ...] = (
    Group("auth", "Authentication", "Auth", True,
          _auth_counters("Total-Access", "Total-Auth", True)),
    Group("acct", "Accounting", "Acct", True,
          _acct_counters("Total-Accounting", "Total-Acct", True)),
    Group("proxy_auth", "Proxy authentication", "Proxy auth", True,
          _auth_counters("Total-Proxy-Access", "Total-Proxy-Auth", False)),
    Group("proxy_acct", "Proxy accounting", "Proxy acct", True,
          _acct_counters("Total-Proxy-Accounting", "Total-Proxy-Acct", False)),
    Group("queue", "Queue", "Queue", False, (
        Counter("len_internal", _P + "Queue-Len-Internal", "internal length", LENGTH),
        Counter("len_proxy", _P + "Queue-Len-Proxy", "proxy length", LENGTH),
        Counter("len_auth", _P + "Queue-Len-Auth", "auth length", LENGTH),
        Counter("len_acct", _P + "Queue-Len-Acct", "acct length", LENGTH),
        Counter("len_detail", _P + "Queue-Len-Detail", "detail length", LENGTH),
        Counter("pps_in", _P + "Queue-PPS-In", "packets in", PPS),
        Counter("pps_out", _P + "Queue-PPS-Out", "packets out", PPS),
        Counter("use_percentage", _P + "Queue-Use-Percentage", "use", PERCENT),
    )),
)

# (group name, counter key) shown in the summary line; all others go to the
# details unless their levels are breached.
SUMMARY_KEYS = (
    ("auth", "requests"),
    ("auth", "accepts"),
    ("auth", "rejects"),
    ("acct", "requests"),
)


def metric_name(group: Group, counter: Counter) -> str:
    return f"oposs_freeradius_{group.name}_{counter.key}"


def param_key(group: Group, counter: Counter, direction: str) -> str:
    """Key of a level parameter; `direction` is "upper" or "lower"."""
    return f"{group.name}_{counter.key}_{direction}"


def _upper(warn, crit):
    return ("fixed", (warn, crit))


def _default_levels() -> dict[str, tuple[str, tuple[float, float]]]:
    """Upper levels that hold on any FreeRADIUS, whatever its traffic.

    Only counters that report trouble get levels: traffic rates such as
    requests or rejects depend on the installation and stay informational.
    Rates are per second over the check interval, so a single dropped or
    malformed packet in a one-minute interval (0.017/s) stays below them;
    a steady stream of them does not. Dropped requests warn from 0.05/s:
    in the database outage of 2026-12-08 a server with 0.1 to 0.16 acct
    requests per second dropped all of them, right at a 0.1/s level.
    """
    error_levels = {
        "dropped": _upper(0.05, 0.5),       # overload, hung module, unreachable backend
        "malformed": _upper(0.1, 1.0),      # broken client or wrong secret on a NAS
        "unknown_types": _upper(0.1, 1.0),
        "conflicts": _upper(0.1, 1.0),
        "duplicate": _upper(1.0, 5.0),      # NAS retransmits: replies come too late
        "invalid": _upper(1.0, 10.0),       # packets from unknown clients
    }
    levels: dict[str, tuple[str, tuple[float, float]]] = {}
    for group in GROUPS:
        for counter in group.counters:
            if group.rate and counter.key in error_levels:
                levels[param_key(group, counter, "upper")] = error_levels[counter.key]
    # A queue that does not drain means requests wait for a worker thread.
    # With the default 32 threads, 200 waiting requests is a hung server.
    for key in ("len_internal", "len_proxy", "len_auth", "len_acct"):
        levels[f"queue_{key}_upper"] = _upper(50, 200)
    levels["queue_use_percentage_upper"] = _upper(50.0, 80.0)
    return levels


DEFAULT_LEVELS = _default_levels()
