"""Build RADIUS replies for tests, independently of the agent plugin code."""

import hashlib
import hmac
import struct

VENDOR = 11344


def vsa(vendor_type, value_bytes, vendor=VENDOR):
    inner = struct.pack("!BB", vendor_type, 2 + len(value_bytes)) + value_bytes
    return struct.pack("!BBI", 26, 6 + len(inner), vendor) + inner


def vsa_int(vendor_type, value, vendor=VENDOR):
    return vsa(vendor_type, struct.pack("!I", value), vendor=vendor)


def make_reply(request, secret, attrs=b"", code=2, with_ma=True, identifier=None,
               break_authenticator=False, break_ma=False):
    """Reply to `request` the way a RADIUS server does (RFC 2865, RFC 3579)."""
    req_id = request[1] if identifier is None else identifier
    req_auth = request[4:20]
    if with_ma:
        attrs = attrs + struct.pack("!BB", 80, 18) + bytes(16)
    length = 20 + len(attrs)
    if with_ma:
        ma_offset = 20 + len(attrs) - 16
        draft = struct.pack("!BBH", code, req_id, length) + req_auth + attrs
        ma = hmac.new(secret, draft, hashlib.md5).digest()
        if break_ma:
            ma = bytes(16)
        attrs = attrs[: ma_offset - 20] + ma
    resp_auth = hashlib.md5(
        struct.pack("!BBH", code, req_id, length) + req_auth + attrs + secret
    ).digest()
    if break_authenticator:
        resp_auth = bytes(16)
    return struct.pack("!BBH", code, req_id, length) + resp_auth + attrs
