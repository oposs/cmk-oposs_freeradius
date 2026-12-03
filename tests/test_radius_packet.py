import hashlib
import hmac
import struct

import pytest

from agent_plugin import load_agent
from radius_helpers import make_reply, vsa, vsa_int

SECRET = b"testing123"
AUTH = bytes(range(16))


@pytest.fixture(scope="module")
def agent():
    return load_agent()


@pytest.fixture
def request_packet(agent):
    return agent.build_status_request(SECRET, 7, AUTH)


def assert_no_secret(exc):
    assert SECRET.decode() not in str(exc)


def test_request_layout(request_packet):
    code, ident, length = struct.unpack("!BBH", request_packet[:4])
    assert (code, ident, length) == (12, 7, 50)
    assert len(request_packet) == 50
    assert request_packet[4:20] == AUTH
    assert request_packet[20:22] == b"\x50\x12"
    assert request_packet[38:50] == b"\x1a\x0c\x00\x00\x2c\x50\x7f\x06\x00\x00\x00\x1f"


def test_request_message_authenticator(request_packet):
    zeroed = request_packet[:22] + bytes(16) + request_packet[38:]
    assert hmac.new(SECRET, zeroed, hashlib.md5).digest() == request_packet[22:38]


def test_verify_accepts_valid_reply(agent, request_packet):
    reply = make_reply(request_packet, SECRET, vsa_int(128, 5))
    assert agent.verify_response(reply, request_packet, SECRET) is None


def test_verify_accepts_reply_without_message_authenticator(agent, request_packet):
    reply = make_reply(request_packet, SECRET, vsa_int(128, 5), with_ma=False)
    assert agent.verify_response(reply, request_packet, SECRET) is None


@pytest.mark.parametrize("kwargs", [
    {"identifier": 8},
    {"break_authenticator": True},
    {"break_ma": True},
], ids=["wrong_id", "bad_authenticator", "bad_message_authenticator"])
def test_verify_rejects_bad_reply(agent, request_packet, kwargs):
    reply = make_reply(request_packet, SECRET, vsa_int(128, 5), **kwargs)
    with pytest.raises(agent.RadiusError) as exc:
        agent.verify_response(reply, request_packet, SECRET)
    assert_no_secret(exc.value)


def test_verify_rejects_short_packet(agent, request_packet):
    with pytest.raises(agent.RadiusError) as exc:
        agent.verify_response(b"\x02\x07\x00", request_packet, SECRET)
    assert_no_secret(exc.value)


def test_verify_rejects_length_mismatch(agent, request_packet):
    reply = make_reply(request_packet, SECRET, vsa_int(128, 5)) + b"\x00\x00"
    with pytest.raises(agent.RadiusError):
        agent.verify_response(reply[:-6], request_packet, SECRET)


def test_verify_access_reject(agent, request_packet):
    reply = make_reply(request_packet, SECRET, code=3)
    with pytest.raises(agent.RadiusError) as exc:
        agent.verify_response(reply, request_packet, SECRET)
    assert "rejected" in str(exc.value)
    assert_no_secret(exc.value)


def test_decode_known_and_unknown(agent, request_packet):
    attrs = (
        vsa_int(128, 5)
        + vsa_int(176, 1700000000)
        + vsa_int(250, 9)
        + vsa(167, b"\x00\x00\x00\x00\x00\x00")
        + vsa_int(128, 1, vendor=9)
        + struct.pack("!BB", 18, 4) + b"hi"
    )
    reply = make_reply(request_packet, SECRET, attrs)
    assert agent.decode_attributes(reply) == {
        "FreeRADIUS-Total-Access-Requests": 5,
        "FreeRADIUS-Stats-Start-Time": 1700000000,
        "FreeRADIUS-Attr-250": 9,
    }


def test_decode_malformed_length(agent, request_packet):
    reply = make_reply(request_packet, SECRET, with_ma=False)
    broken = reply[:2] + struct.pack("!H", 26) + reply[4:] + b"\x1a\x20\x00\x00"
    with pytest.raises(agent.RadiusError) as exc:
        agent.decode_attributes(broken)
    assert "malformed" in str(exc.value)
