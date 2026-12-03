# Checkmk FreeRADIUS status server plugin

Monitors FreeRADIUS 3.0 and 3.2 through its status virtual server. An agent
plugin on the FreeRADIUS host sends a RADIUS Status-Server request to
`127.0.0.1:18121` and passes the statistics to Checkmk. The plugin speaks
RADIUS itself and needs only the Python 3 standard library.

One service, `FreeRADIUS`, shows:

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

## Requirements

- Checkmk 2.4.0 or later.
- FreeRADIUS 3.0 or 3.2 with the status virtual server enabled.
- Python 3.6 or later on the FreeRADIUS host. No extra packages.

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

## Installation

Install the MKP on the Checkmk site:

```sh
mkp add oposs_freeradius-<version>.mkp
mkp enable oposs_freeradius <version>
```

### Agent bakery

Create a rule "FreeRADIUS status server (Linux)" under
Setup > Agents > Windows, Linux, Solaris, AIX > Agent rules, enter the secret
of the status server, then bake and deploy the agents. The rule writes
`/etc/check_mk/oposs_freeradius.json` on the host. The secret can come from
the Checkmk password store.

### Manual installation

On the FreeRADIUS host:

```sh
cp oposs_freeradius /usr/lib/check_mk_agent/plugins/
chmod 755 /usr/lib/check_mk_agent/plugins/oposs_freeradius
install -m 0600 /dev/null /etc/check_mk/oposs_freeradius.json
cat > /etc/check_mk/oposs_freeradius.json <<'EOF'
{"host": "127.0.0.1", "port": 18121, "secret": "your-secret", "timeout": 2, "retries": 1}
EOF
```

The agent script is in the MKP under
`agents/plugins/oposs_freeradius` (on the site:
`~/local/share/check_mk/agents/plugins/oposs_freeradius`).

Configuration keys, all optional:

- `host`: Address of the status server. Default `127.0.0.1`.
- `port`: UDP port of the status server. Default `18121`.
- `secret`: Shared secret of the status server client. Default `adminsecret`.
- `timeout`: Seconds to wait for a reply per try. Default `2`.
- `retries`: Further tries after a try without reply. Default `1`.

The file holds the secret. On each run the plugin removes group and other
permissions from it (mode `0600` for a `0644` file), as long as the file
belongs to the user the agent runs as. This also covers the file the agent
bakery writes.

Then run a service discovery on the host.

## Levels

All counters are informational by default. The rule "FreeRADIUS" under
Setup > Services > Service monitoring rules sets upper and lower levels for
any counter, for example an upper level on authentication rejects per second.

## Metrics and graphs

Every counter is a metric. Graphs show the traffic and the errors of each
authentication and accounting group, the queue lengths and the queue packet
rates. The perfometer shows authentication requests per second.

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

After a restart of FreeRADIUS its counters start from zero. The check skips
the rates once and continues with the next run. Right after discovery the
service shows "Collecting data" for the first check run.

## License

GNU General Public License v2.0, see [LICENSE](LICENSE).

## Author

Tobias Oetiker <tobi@oetiker.ch>
