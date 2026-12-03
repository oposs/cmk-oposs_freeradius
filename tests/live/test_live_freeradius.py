"""Run the agent plugin against a real FreeRADIUS 3.2 in podman.

Run with:  taskset -c 0-3 python3 -m pytest -m live tests/live -v

A pod holds two kinds of containers that share one network namespace, so
127.0.0.1 is the same for both:
- FreeRADIUS (docker.io/freeradius/freeradius-server:latest-3.2, 3.2.11 when
  written). Its config lives in /etc/freeradius (/etc/raddb is a symlink to it)
  and radiusd.conf already has "status_server = yes"; tests/live/status-site is
  mounted as /etc/freeradius/sites-enabled/status.
- The agent plugin, run by a stock Python image (3.6 and current).

Set OPOSS_FREERADIUS_RECORD=1 to rewrite tests/data/freeradius_all.json from
the success run.
"""

import json
import os
import pathlib
import shutil
import subprocess
import time
import uuid

import pytest

pytestmark = pytest.mark.live

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
SITE = ROOT / "tests" / "live" / "status-site"
PLUGIN_DIR = ROOT / "local" / "share" / "check_mk" / "agents" / "plugins"
FIXTURE = ROOT / "tests" / "data" / "freeradius_all.json"
FREERADIUS_IMAGE = "docker.io/freeradius/freeradius-server:latest-3.2"
PYTHON_IMAGES = ["docker.io/library/python:3.6-slim", "docker.io/library/python:3-slim"]
HEADER_LINE = "<<<oposs_freeradius:sep(0)>>>"


def podman(*args, check=True, timeout=120):
    return subprocess.run(["podman", *args], check=check, timeout=timeout,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True)


def ensure_image(image):
    if podman("image", "exists", image, check=False).returncode == 0:
        return
    if podman("pull", "-q", image, check=False, timeout=600).returncode != 0:
        pytest.skip("cannot pull {}".format(image))


def wait_ready(container, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        log = podman("logs", container, check=False).stdout
        if "Ready to process requests" in log:
            return
        time.sleep(0.5)
    raise AssertionError("FreeRADIUS did not start:\n" + log[-3000:])


def radclient(container, packet_type, port, attributes):
    """Send one request from inside the FreeRADIUS container (traffic for the counters)."""
    podman("exec", container, "sh", "-c",
           "printf '{}' | radclient -r 1 -t 2 127.0.0.1:{} {} testing123".format(
               attributes, port, packet_type),
           check=False)


@pytest.fixture(scope="module")
def pod():
    if shutil.which("podman") is None:
        pytest.skip("podman is not installed")
    ensure_image(FREERADIUS_IMAGE)
    name = "ofr-test-" + uuid.uuid4().hex[:8]
    podman("pod", "create", "--name", name)
    try:
        server = name + "-radius"
        podman("run", "-d", "--pod", name, "--name", server, "--cpus=4",
               "-v", "{}:/etc/freeradius/sites-enabled/status:ro,Z".format(SITE),
               FREERADIUS_IMAGE, "-X")
        wait_ready(server)
        # A little traffic so that some counters are not 0: two rejected
        # logins (unknown user) and one accounting request.
        for _ in range(2):
            radclient(server, "auth", 1812, "User-Name = nobody\\nUser-Password = x\\n")
        radclient(server, "acct", 1813,
                  "User-Name = nobody\\nAcct-Status-Type = Start\\nAcct-Session-Id = 1\\n")
        yield name
    finally:
        podman("pod", "rm", "-f", name, check=False)


def run_agent(pod, tmp_path, image, **config):
    ensure_image(image)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "oposs_freeradius.json").write_text(json.dumps(config))
    result = podman("run", "--rm", "--pod", pod, "--cpus=4",
                    "-e", "MK_CONFDIR=/cfg",
                    "-v", "{}:/cfg:ro,Z".format(cfg),
                    "-v", "{}:/plugin:ro,Z".format(PLUGIN_DIR),
                    image, "python3", "/plugin/oposs_freeradius")
    lines = result.stdout.splitlines()
    assert lines[0] == HEADER_LINE, result.stdout
    assert len(lines) == 2, result.stdout
    return result.stdout, json.loads(lines[1])


@pytest.mark.parametrize("image", PYTHON_IMAGES, ids=["python:3.6-slim", "python:3-slim"])
def test_live_success(pod, tmp_path, image):
    output, payload = run_agent(pod, tmp_path, image)
    assert "error" not in payload, payload
    attributes = payload["attributes"]
    for name in ("FreeRADIUS-Total-Access-Requests", "FreeRADIUS-Stats-Start-Time",
                 "FreeRADIUS-Queue-Len-Auth"):
        assert name in attributes
    assert "adminsecret" not in output
    if image.endswith("python:3-slim") and os.environ.get("OPOSS_FREERADIUS_RECORD") == "1":
        FIXTURE.write_text(json.dumps(attributes, indent=2, sort_keys=True) + "\n")


def test_live_wrong_secret(pod, tmp_path):
    output, payload = run_agent(pod, tmp_path, PYTHON_IMAGES[-1],
                                secret="wrong-secret-123", timeout=1, retries=0)
    # FreeRADIUS 3.2.11 drops the request silently; its debug log says:
    #   Dropping packet without response because of error: Received packet from
    #   127.0.0.1 with invalid Message-Authenticator!  (Shared secret is incorrect.)
    # So the agent sees a timeout, never an Access-Reject.
    assert "wrong-secret-123" not in output
    assert "attributes" not in payload
    assert payload["error"] == (
        "no reply from 127.0.0.1:18121 (status server not running or secret wrong)")


def test_live_server_down(pod, tmp_path):
    output, payload = run_agent(pod, tmp_path, PYTHON_IMAGES[-1], port=18122,
                                timeout=1, retries=0)
    assert "attributes" not in payload
    assert "no reply" in payload["error"] or "refused" in payload["error"]
