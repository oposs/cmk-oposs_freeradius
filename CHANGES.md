# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### New

### Changed

- The package title is now "OPOSS FreeRADIUS Status Server Monitoring", in line with the other OPOSS packages on the Checkmk Exchange.

### Fixed

## 1.0.3 - 2026-12-10

### Changed

- Every release now reaches the plugin's page oposs-freeradius on the Checkmk Exchange (exchange.checkmk.com) on its own; until now it was uploaded by hand and could lag behind GitHub. Checkmk reviews each upload before the Exchange shows it.

## 1.0.2 - 2026-12-08

### Changed

- The shared counter module is now `lib/oposs_freeradius_counters.py` instead of `lib/counters.py`, a name that says which plugin it belongs to.

## 1.0.1 - 2026-12-08

### New

- The `FreeRADIUS` service turns WARN when more than 90 % of the authentication responses are Access-Rejects and CRIT above 97 %, averaged over 5 minutes. The levels apply from 0.3 auth requests per second; the rule **FreeRADIUS** changes them or turns them off.
- The `FreeRADIUS` service turns WARN when fewer than 80 % of the accounting requests get a response and CRIT below 50 %, averaged over 5 minutes. The levels apply from 0.05 acct requests per second; the rule **FreeRADIUS** changes them or turns them off.
- Both ratios are metrics, drawn in the graph **FreeRADIUS response ratios**.
- The `FreeRADIUS` service goes WARN or CRIT on its own when requests are dropped, duplicated, malformed or invalid, on unknown packet types and conflicts, when a queue backs up and when most worker threads are busy. The README lists the default levels; the rule **FreeRADIUS** changes or turns them off.

## 1.0.0 - 2026-12-07

### New

- The `FreeRADIUS` service turns WARN for 10 minutes after FreeRADIUS restarted. The rule **FreeRADIUS** sets other lower levels for the uptime or none.
- The `FreeRADIUS` service turns WARN with `status server uses the default secret` when the status server accepts `adminsecret`. The rule **FreeRADIUS** sets another state. This needs the agent plugin of this release.

### Changed

- The start time in the summary reads `running since Dec 5 2026 06:45:46 CET` instead of `running since 2026-12-05 06:45:46`.

## 0.1.0 - 2026-12-03

### New

- Monitor FreeRADIUS through its status server with a standard-library-only agent plugin.
