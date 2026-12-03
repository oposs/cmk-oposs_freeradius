"""FreeRADIUS counters, shared by the check, the ruleset and the graphing.

Each counter maps one FreeRADIUS status server attribute to a metric. The
tables are the single place that knows which attributes exist and how they
are grouped, so the check, its ruleset and its graphs cannot drift apart.
"""

from dataclasses import dataclass
from typing import Tuple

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
    counters: Tuple[Counter, ...]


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


GROUPS: Tuple[Group, ...] = (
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
    return "oposs_freeradius_%s_%s" % (group.name, counter.key)


def param_key(group: Group, counter: Counter, direction: str) -> str:
    """Key of a level parameter; `direction` is "upper" or "lower"."""
    return "%s_%s_%s" % (group.name, counter.key, direction)
