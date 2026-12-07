"""Config handling, the UDP query and the section output of the agent plugin."""

import json
import os
import socket
import stat
import threading
import time

import pytest
from agent_plugin import load_agent
from radius_helpers import make_reply, vsa_int

HEADER_LINE = "<<<oposs_freeradius:sep(0)>>>"


@pytest.fixture(scope="module")
def agent():
    return load_agent()


class FakeStatusServer:
    """A UDP server on 127.0.0.1 that answers each request with `respond(request)`.

    `respond` returns a list of datagrams to send back (possibly empty).
    """

    def __init__(self, respond):
        self.respond = respond
        self.received = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            try:
                data, addr = self.sock.recvfrom(4096)
            except TimeoutError:
                continue
            self.received.append(data)
            for reply in self.respond(data):
                self.sock.sendto(reply, addr)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        self.sock.close()


def write_config(directory, **values):
    (directory / "oposs_freeradius.json").write_text(json.dumps(values))


def run_main(agent, capsys):
    assert agent.main() == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == HEADER_LINE
    assert len(lines) == 2
    return lines, json.loads(lines[1])


def test_main_success_prints_section(agent, capsys, tmp_path, monkeypatch):
    secret = "testing123"

    def respond(request):
        return [make_reply(request, secret.encode(), attrs=vsa_int(128, 5))]

    with FakeStatusServer(respond) as server:
        write_config(tmp_path, host="127.0.0.1", port=server.port, secret=secret,
                     timeout=1, retries=0)
        monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
        before = time.time()
        _lines, payload = run_main(agent, capsys)
        after = time.time()
    sample_time = payload.pop("time")
    assert isinstance(sample_time, float)
    assert before <= sample_time <= after
    assert payload == {"version": 1, "attributes": {"FreeRADIUS-Total-Access-Requests": 5},
                       "default_secret": False}


def test_main_timeout_hides_secret(agent, capsys, tmp_path, monkeypatch):
    with FakeStatusServer(lambda request: []) as server:
        write_config(tmp_path, host="127.0.0.1", port=server.port, secret="s3cr3t-xyz",
                     timeout=0.2, retries=1)
        monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
        start = time.monotonic()
        lines, payload = run_main(agent, capsys)
        elapsed = time.monotonic() - start
        time.sleep(0.1)  # let the server thread record the last datagram
        received = len(server.received)
    assert "attributes" not in payload
    assert "no reply from 127.0.0.1:" in payload["error"]
    assert "secret wrong" in payload["error"]
    assert all("s3cr3t-xyz" not in line for line in lines)
    assert received == 2
    assert elapsed < 1.0


def test_main_missing_config_uses_defaults(agent, capsys, tmp_path, monkeypatch):
    seen = []

    def fake_query(config):
        seen.append(config)
        return {}

    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    monkeypatch.setattr(agent, "query", fake_query)
    _lines, payload = run_main(agent, capsys)
    assert seen == [agent.DEFAULTS]
    assert isinstance(payload.pop("time"), float)
    assert payload == {"version": 1, "attributes": {}, "default_secret": True}


def test_load_config_overrides_and_ignores_unknown_keys(agent, tmp_path):
    write_config(tmp_path, port=1812, secret="x", bogus=1)
    config = agent.load_config(str(tmp_path / "oposs_freeradius.json"))
    expected = dict(agent.DEFAULTS, port=1812, secret="x")
    assert config == expected


def test_load_config_tightens_readable_config(agent, tmp_path):
    path = tmp_path / "oposs_freeradius.json"
    write_config(tmp_path, secret="x")
    os.chmod(str(path), 0o644)
    config = agent.load_config(str(path))
    assert config["secret"] == "x"
    assert stat.S_IMODE(os.stat(str(path)).st_mode) == 0o600


def test_load_config_keeps_private_config(agent, tmp_path, monkeypatch):
    path = tmp_path / "oposs_freeradius.json"
    write_config(tmp_path, secret="x")
    os.chmod(str(path), 0o600)
    calls = []
    monkeypatch.setattr(agent.os, "chmod", lambda *args: calls.append(args))
    assert agent.load_config(str(path))["secret"] == "x"
    assert calls == []
    assert stat.S_IMODE(os.stat(str(path)).st_mode) == 0o600


def test_load_config_ignores_chmod_failure(agent, tmp_path, monkeypatch):
    path = tmp_path / "oposs_freeradius.json"
    write_config(tmp_path, secret="x")
    os.chmod(str(path), 0o644)

    def refuse(*args):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(agent.os, "chmod", refuse)
    assert agent.load_config(str(path))["secret"] == "x"


def test_load_config_missing_file_yields_defaults(agent, tmp_path):
    assert agent.load_config(str(tmp_path / "oposs_freeradius.json")) == agent.DEFAULTS


def test_main_bad_config_json(agent, capsys, tmp_path, monkeypatch):
    (tmp_path / "oposs_freeradius.json").write_text("{not json")
    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    _lines, payload = run_main(agent, capsys)
    assert payload["version"] == 1
    assert payload["error"].startswith("cannot read config")


def test_query_ignores_wrong_id_then_accepts(agent):
    secret = b"testing123"

    def respond(request):
        wrong = make_reply(request, secret, attrs=vsa_int(128, 1),
                           identifier=(request[1] + 1) % 256)
        right = make_reply(request, secret, attrs=vsa_int(128, 9))
        return [wrong, right]

    with FakeStatusServer(respond) as server:
        attributes = agent.query(dict(agent.DEFAULTS, port=server.port,
                                      secret=secret.decode(), timeout=1, retries=0))
    assert attributes == {"FreeRADIUS-Total-Access-Requests": 9}


def test_query_bad_authenticator_is_an_error(agent):
    secret = b"testing123"

    def respond(request):
        return [make_reply(request, b"other-secret", attrs=vsa_int(128, 1))]

    with FakeStatusServer(respond) as server, pytest.raises(agent.RadiusError) as excinfo:
        agent.query(dict(agent.DEFAULTS, port=server.port,
                         secret=secret.decode(), timeout=1, retries=0))
    assert "does not verify" in str(excinfo.value)
    assert "testing123" not in str(excinfo.value)


def test_main_unexpected_exception(agent, capsys, tmp_path, monkeypatch):
    def fake_query(config):
        raise ValueError("s3cr3t")

    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    monkeypatch.setattr(agent, "query", fake_query)
    lines, payload = run_main(agent, capsys)
    assert payload == {"version": 1, "error": "internal error: ValueError"}
    assert all("s3cr3t" not in line for line in lines)


def test_main_reports_default_secret(agent, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    monkeypatch.setattr(agent, "query", lambda config: {})
    _lines, payload = run_main(agent, capsys)
    assert payload["default_secret"] is True


def test_main_reports_own_secret(agent, capsys, tmp_path, monkeypatch):
    write_config(tmp_path, secret="my-own-secret")
    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    monkeypatch.setattr(agent, "query", lambda config: {})
    lines, payload = run_main(agent, capsys)
    assert payload["default_secret"] is False
    assert all("my-own-secret" not in line for line in lines)


def test_error_payload_has_no_secret_flag(agent, capsys, tmp_path, monkeypatch):
    def fail(config):
        raise agent.RadiusError("no reply")

    monkeypatch.setenv("MK_CONFDIR", str(tmp_path))
    monkeypatch.setattr(agent, "query", fail)
    _lines, payload = run_main(agent, capsys)
    assert payload == {"version": 1, "error": "no reply"}
