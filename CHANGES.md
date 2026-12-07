# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### New

### Changed

### Fixed

## 1.0.0 - 2026-12-07

### New

- The `FreeRADIUS` service turns WARN for 10 minutes after FreeRADIUS restarted. The rule **FreeRADIUS** sets other lower levels for the uptime or none.
- The `FreeRADIUS` service turns WARN with `status server uses the default secret` when the status server accepts `adminsecret`. The rule **FreeRADIUS** sets another state. This needs the agent plugin of this release.

### Changed

- The start time in the summary reads `running since Dec 5 2026 06:45:46 CET` instead of `running since 2026-12-05 06:45:46`.

## 0.1.0 - 2026-12-03

### New

- Monitor FreeRADIUS through its status server with a standard-library-only agent plugin.
