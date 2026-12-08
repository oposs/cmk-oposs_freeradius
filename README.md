# Checkmk FreeRADIUS Status Server Plugin

[![CI](https://github.com/oposs/cmk-oposs_freeradius/actions/workflows/ci.yml/badge.svg)](https://github.com/oposs/cmk-oposs_freeradius/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/oposs/cmk-oposs_freeradius)](https://github.com/oposs/cmk-oposs_freeradius/releases/latest)

Monitors FreeRADIUS 3.0 and 3.2 through its status virtual server. An agent
plugin on the FreeRADIUS host sends a RADIUS Status-Server request to
`127.0.0.1:18121` and passes the statistics to Checkmk. The plugin speaks
RADIUS itself and needs only the Python 3 standard library.

## Features

- One service, `FreeRADIUS`, per host.
- Server state: start time, uptime, time of the last reload, thread counts.
- Authentication: requests, responses, accepts, rejects, challenges, dropped,
  duplicate, malformed and invalid requests, unknown types, conflicts (per
  second).
- Accounting: requests, responses, dropped, duplicate, malformed and invalid
  requests, unknown types, conflicts (per second).
- Proxy authentication and proxy accounting: the same counters for requests
  FreeRADIUS proxies to other servers.
- Queue: queue lengths (internal, proxy, auth, acct, detail), packets in and
  out per second, queue use in percent.
- Auth reject ratio and acct response ratio with levels active by default.
- Optional upper and lower levels for every counter.
- Metrics, graphs and a perfometer.
- Agent bakery rule that deploys the plugin and writes its configuration,
  with the secret taken from the rule or from the Checkmk password store.

## Requirements

- Checkmk 2.4.0 or later. The agent bakery rule needs a Checkmk edition with
  the agent bakery.
- FreeRADIUS 3.0 or 3.2 with the status virtual server enabled.
- Python 3.6 or later on the FreeRADIUS host. No extra packages.

## Download

Get the MKP package `oposs_freeradius-X.Y.Z.mkp` from the
[GitHub releases page](https://github.com/oposs/cmk-oposs_freeradius/releases).

## Installation

### MKP package

Through the GUI: **Setup > Extension packages > Upload package**, select
`oposs_freeradius-X.Y.Z.mkp` and install it.

On the command line, as the site user:

```sh
mkp add oposs_freeradius-X.Y.Z.mkp
mkp enable oposs_freeradius X.Y.Z
```

### From source

As the site user, in a checkout of this repository:

```sh
cp -r local/* ~/local/
omd restart apache
```

## Enable the status server

The plugin gets no data unless the status virtual server runs. In the
FreeRADIUS configuration directory (`/etc/freeradius/3.0` on Debian and
Ubuntu, `/etc/raddb` on RHEL):

1. In `radiusd.conf`, set `status_server = yes` in the `security` section.
2. Enable the site:

   ```sh
   cd /etc/freeradius/3.0/sites-enabled
   ln -s ../sites-available/status status
   ```

3. In `sites-available/status`, keep `ipaddr = 127.0.0.1` in the `listen`
   section and set your own `secret` in the `client admin` section. The
   shipped example secret is `adminsecret`.
4. Restart FreeRADIUS and check that it listens on UDP port 18121:

   ```sh
   systemctl restart freeradius
   ss -lun | grep 18121
   ```

## Configuration

### Agent bakery

1. Create a rule **FreeRADIUS status server (Linux)** under
   **Setup > Agents > Windows, Linux, Solaris, AIX > Agent rules**.
2. Enter the secret of the status server, typed in or from the password
   store. The other fields are optional:
   - **Status server address**: Default `127.0.0.1`.
   - **Status server port**: Default `18121`.
   - **Timeout per try**: Default 2 seconds.
   - **Retries**: Default 1.
   - **Run asynchronously**: Run the plugin at most once per interval (at
     least 60 seconds) and cache its output. Without it the plugin runs at
     every agent run.
3. Bake and deploy the agents.

The rule writes `/etc/check_mk/oposs_freeradius.json` on the host.

### Manual agent deployment

On the FreeRADIUS host:

```sh
cp oposs_freeradius /usr/lib/check_mk_agent/plugins/
chmod 755 /usr/lib/check_mk_agent/plugins/oposs_freeradius
install -m 0600 /dev/null /etc/check_mk/oposs_freeradius.json
cat > /etc/check_mk/oposs_freeradius.json <<'EOF'
{"host": "127.0.0.1", "port": 18121, "secret": "your-secret", "timeout": 2, "retries": 1}
EOF
```

The agent script is in the MKP under `agents/plugins/oposs_freeradius` (on
the site: `~/local/share/check_mk/agents/plugins/oposs_freeradius`).

### Configuration file

The plugin reads `$MK_CONFDIR/oposs_freeradius.json`
(`/etc/check_mk/oposs_freeradius.json` by default). Without the file it uses
the defaults. All keys are optional:

- `host`: Address of the status server. Default `127.0.0.1`.
- `port`: UDP port of the status server. Default `18121`.
- `secret`: Shared secret of the status server client. Default `adminsecret`.
- `timeout`: Seconds to wait for a reply per try. Default `2`.
- `retries`: Further tries after a try without reply. Default `1`.

The file holds the secret. On each run the plugin removes group and other
permissions from it (mode `0600` for a `0644` file), as long as the file
belongs to the user the agent runs as. This also covers the file the agent
bakery writes.

### Service discovery

Run a service discovery on the host and accept the `FreeRADIUS` service.

### Levels

The service has default levels on the counters that report trouble. Levels
on authentication, accounting and proxy counters are rates per second over
the check interval; levels on queues apply to the current value.

| Counter | WARN at | CRIT at |
|---|---|---|
| Dropped requests (auth, acct, proxy) | 0.1/s | 1/s |
| Malformed requests | 0.1/s | 1/s |
| Unknown packet types | 0.1/s | 1/s |
| Conflicts (auth, acct) | 0.1/s | 1/s |
| Duplicate requests | 1/s | 5/s |
| Invalid requests (unknown clients) | 1/s | 10/s |
| Queue length (internal, proxy, auth, acct) | 100 | 1000 |
| Queue use | 50 % | 80 % |
| Busy threads (active of max) | 80 % | 95 % |
| Uptime (lower level) | below 10 minutes | |
| Default secret `adminsecret` in use | WARN | |
| Auth reject ratio (rejects of auth responses) | 90 % | 97 % |
| Acct response ratio (answered acct requests, lower level) | below 80 % | below 50 % |

A single event in a one-minute check interval is 0.017/s and stays below the
rate levels. The two ratios use rates averaged over 10 minutes and apply only
from 0.3 auth requests or 0.2 acct requests per second; below that they are
shown without levels. Both are metrics in the graph
**FreeRADIUS response ratios**. The rates of requests, accepts and rejects
depend on the installation and have no default levels.

The rule **FreeRADIUS** under **Setup > Services > Service monitoring rules**
changes any of these levels, turns one off with "No levels", and sets upper
and lower levels on every other counter, for example an upper level on
authentication rejects per second. The uptime, busy threads and the state for
the default secret are in its **Server** group.

In its **Response ratios** group the same rule sets:

- `ratio_average_minutes` (Averaging horizon of the response ratios):
  Default 10 minutes.
- `auth_reject_ratio_upper` (Upper levels for the auth reject ratio): Default
  WARN at 90 %, CRIT at 97 %.
- `auth_reject_ratio_min_rate` (Minimum auth request rate for the reject
  ratio levels): Default 0.3/s.
- `acct_response_ratio_lower` (Lower levels for the acct response ratio):
  Default WARN below 80 %, CRIT below 50 %.
- `acct_response_ratio_min_rate` (Minimum acct request rate for the response
  ratio levels): Default 0.2/s.

Set a level to **No levels** to turn it off.

The auth reject ratio is auth rejects divided by auth responses. Dropped and
duplicate requests get no response and do not lower it. The acct response
ratio is acct responses divided by acct requests. The check averages each
rate exponentially before it divides them: the values of the horizon carry
half the weight, so a minute with little traffic counts less than a busy one.
Below the minimum request rate, also averaged, a ratio is shown without
levels.

From a reject ratio of 74 % a complete database outage reaches WARN after
about 14 minutes and CRIT after about 32 minutes. The acct response ratio
falls from 100 % and reaches WARN after about 4 minutes and CRIT after about
11 minutes. A shorter horizon alarms sooner.

## Service output

The summary of the `FreeRADIUS` service shows the start time of the server
in the local time of the site (`running since Dec 5 2026 06:45:46 CET`), the
thread counts and the rates of authentication requests, accepts and rejects
and of accounting requests. The details list the uptime, the last reload and
every other counter and the two response ratios. A counter or ratio that
breaches its levels also appears in the summary, and so does the uptime
while it is below its lower levels.

When the agent plugin reaches the status server with `adminsecret`, the
example secret of FreeRADIUS, the service shows
`status server uses the default secret` and is WARN. Set your own secret in
the `client admin` section of `sites-available/status` and in the agent rule.

Counters that grow are shown as rates per second. After a restart of
FreeRADIUS its counters start from zero; the check skips the rates once and
continues with the next run. Right after discovery the service shows
"Collecting data" for the first check run.

## Metrics and graphs

Every counter is a metric, and the uptime is one as well. Graphs:

- Traffic and errors for authentication, accounting, proxy authentication
  and proxy accounting.
- Queue lengths.
- Queue packets per second.
- Response ratios: auth reject ratio and acct response ratio in percent.

The perfometer shows authentication requests per second.

## Troubleshooting

Run the plugin on the host:

```sh
MK_CONFDIR=/etc/check_mk /usr/lib/check_mk_agent/plugins/oposs_freeradius
```

It prints `<<<oposs_freeradius:sep(0)>>>` and one JSON line with either the
attributes or an error. An error turns the service CRIT with the same text.

- `no reply from 127.0.0.1:18121 (status server not running or secret wrong)`:
  The status server does not run, listens elsewhere, or the secret is wrong.
  FreeRADIUS 3.2 drops a request with a wrong secret without an answer, so a
  wrong secret looks the same as a server that is not there. Check that
  FreeRADIUS listens on port 18121, then compare the secret in
  `/etc/check_mk/oposs_freeradius.json` with the `client admin` secret in
  `sites-available/status`. Running `freeradius -X` shows
  "Shared secret is incorrect" for such requests.
- `127.0.0.1:18121: Connection refused`: Nothing listens on that port.
- `cannot read config ...`: The JSON file is not readable or not valid.

## Development

### Unit tests

```sh
pip install -r requirements-dev.txt
taskset -c 0-3 python3 -m pytest
```

The first run fetches the Checkmk 2.4.0 plugin API from GitHub into
`.cmk-api/`, so it needs `git` and network access.

### Live tests

The live tests run the agent plugin against FreeRADIUS 3.2 in podman, with
Python 3.6 and a current Python. They need podman and do not run by default:

```sh
taskset -c 0-3 python3 -m pytest -m live tests/live -v
```

### File structure

```
local/lib/python3/cmk_addons/plugins/oposs_freeradius/
├── agent_based/oposs_freeradius.py   # Section parser and check
├── checkman/oposs_freeradius         # Check manual page
├── graphing/oposs_freeradius.py      # Metrics, graphs, perfometer
├── lib/counters.py                   # Counter table shared by check, rules, graphs
└── rulesets/
    ├── oposs_freeradius.py           # Levels rule "FreeRADIUS"
    └── bakery.py                     # Agent rule "FreeRADIUS status server (Linux)"
local/lib/python3/cmk/base/cee/plugins/bakery/oposs_freeradius.py  # Bakery plugin
local/share/check_mk/agents/plugins/oposs_freeradius               # Agent plugin
```

## License

GNU General Public License v2.0, see [LICENSE](LICENSE).

## Author

Manuel Oetiker <manuel@oetiker.ch>

## Support

Report problems at
[GitHub Issues](https://github.com/oposs/cmk-oposs_freeradius/issues).
