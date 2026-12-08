"""Wire format used by Xiaohongshu web chat's HTTP short link."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA

# Public key embedded in the Xiaohongshu web chat client (not a credential).
_PUBLIC_KEY_DER = (
    "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDTIVVdZ4E+rOAQ3CfnKrFIdqm2ccfVjTycIGTNYPfp95rTeZZXs1obdlTYJyVAinFUnVreEedLvx7Dm1Se0yEWr/1PawPyycRNkfhBV7FZqKIlFQkW4nFsyC3I/WI4XloByDt4TBOUYqHdRdR9luu09QaMQrPehZASOgNWWp5a7QIDAQAB"
)


def _varint(value: int) -> bytes:
    result = bytearray()
    while value > 127:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def _string(field: int, value: str) -> bytes:
    encoded = value.encode("utf-8")
    return _varint((field << 3) | 2) + _varint(len(encoded)) + encoded


def _number(field: int, value: int) -> bytes:
    return _varint(field << 3) + _varint(value)


def encode_chat_message(
    sender: str, receiver: str, content: str, content_type: int, *, mid: str | None = None, ts: int | None = None
) -> bytes:
    """Encode ChatOneMessage.chatSendMessage."""
    content_bean = json.dumps({
        "content": content,
        "contentType": content_type,
        "nickname": "",
        "notFrontChain": False,
        "notUnreadCount": False,
        "frontChain": "",
    }, ensure_ascii=False, separators=(",", ":"))
    message = b"".join((
        _string(1, mid or str(uuid.uuid4())),
        _number(2, ts if ts is not None else int(time.time() * 1000)),
        _string(3, ""),
        _string(4, sender),
        _string(5, receiver),
        _string(6, content_bean),
        _number(7, content_type),
        _string(8, ""),
        _number(9, 0),
        _string(11, ""),
        _number(12, 1),
    ))
    return _number(1, 1) + _varint(74) + _varint(len(message)) + message


def encode_text_message(
    sender: str, receiver: str, text: str, *, mid: str | None = None, ts: int | None = None
) -> bytes:
    return encode_chat_message(sender, receiver, text, 1, mid=mid, ts=ts)


def encode_note_message(
    sender: str, receiver: str, note: dict[str, Any], *, mid: str | None = None, ts: int | None = None
) -> bytes:
    """Encode a native TYPE_CARD note message (the card data lives in content)."""
    content = json.dumps(note, ensure_ascii=False, separators=(",", ":"))
    return encode_chat_message(sender, receiver, content, 3, mid=mid, ts=ts)


def encrypt_message(payload: bytes) -> str:
    """RSA PKCS#1 v1.5 encrypt 117-byte blocks; return browser-style binary string."""
    import base64

    cipher = PKCS1_v1_5.new(RSA.import_key(base64.b64decode(_PUBLIC_KEY_DER)))
    encrypted = b"".join(cipher.encrypt(payload[i:i + 117]) for i in range(0, len(payload), 117))
    return encrypted.decode("latin-1")


def _read_varint(data: bytes, offset: int) -> tuple[int, int]:
    value = shift = 0
    while offset < len(data):
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if not byte & 128:
            return value, offset
        shift += 7
    raise ValueError("Truncated chat acknowledgment")


def decode_chat_ack(value: str, *, wrapped: bool = False) -> dict[str, str | int]:
    """Read the message ID and business result from a short-link ChatACK."""
    data = value.encode("latin-1")
    if wrapped:
        fields = _decode_fields(data)
        data = fields.get(5, b"")
        if not isinstance(data, bytes) or not data:
            raise ValueError("Missing chat acknowledgment")
    fields = _decode_fields(data)
    if 5 not in fields and 6 not in fields:
        raise ValueError("Missing chat acknowledgment status")
    return {
        "mid": fields.get(1, b"").decode("utf-8"),
        "message_id": fields.get(2, b"").decode("utf-8"),
        "code": fields.get(5, 0),
        "msg": fields.get(6, b"").decode("utf-8"),
    }


def _decode_fields(data: bytes) -> dict[int, bytes | int]:
    fields: dict[int, bytes | int] = {}
    offset = 0
    while offset < len(data):
        tag, offset = _read_varint(data, offset)
        field, wire_type = tag >> 3, tag & 7
        if wire_type == 0:
            fields[field], offset = _read_varint(data, offset)
        elif wire_type == 2:
            length, offset = _read_varint(data, offset)
            fields[field] = data[offset:offset + length]
            offset += length
        else:
            raise ValueError(f"Unsupported chat acknowledgment wire type: {wire_type}")
    return fields
