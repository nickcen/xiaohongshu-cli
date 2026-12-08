"""Text private message encoding and CLI routing."""

import json

from click.testing import CliRunner

from xhs_cli.chat_wire import encode_note_message, encode_text_message, encrypt_message
from xhs_cli.cli import cli
from xhs_cli.client import XhsClient
from xhs_cli.exceptions import XhsApiError


def _fields(payload):
    fields = {}
    pos = 0

    def read_varint():
        nonlocal pos
        result = shift = 0
        while True:
            byte = payload[pos]
            pos += 1
            result |= (byte & 127) << shift
            if not byte & 128:
                return result
            shift += 7

    while pos < len(payload):
        tag = read_varint()
        if tag & 7 == 2:
            size = read_varint()
            fields[tag >> 3] = payload[pos:pos + size]
            pos += size
        else:
            fields[tag >> 3] = read_varint()
    return fields


def test_chat_wire_encodes_text_and_encrypts_all_blocks():
    wire = encode_text_message("sender", "receiver", "你好" * 100,
                               mid="fixed-mid", ts=123456789)
    outer = _fields(wire)
    inner = _fields(outer[9])
    assert outer[1] == 1
    assert inner[1] == b"fixed-mid"
    assert inner[2] == 123456789
    assert inner[4] == b"sender"
    assert inner[5] == b"receiver"
    assert json.loads(inner[6])["content"] == "你好" * 100
    assert inner[7] == 1
    assert len(encrypt_message(wire)) % 128 == 0


def test_note_card_uses_native_card_type():
    card = {"type": "note", "id": "note-1", "title": "A note", "cover": "https://example.com/a.jpg"}
    inner = _fields(_fields(encode_note_message("sender", "receiver", card, mid="fixed", ts=1))[9])
    assert inner[7] == 3
    assert json.loads(json.loads(inner[6])["content"]) == card


def test_send_message_command_accepts_open_uid(monkeypatch):
    class Client:
        def send_chat_text(self, receiver_id, content):
            assert (receiver_id, content) == ("user-1", "你好")
            return {"receiver_id": receiver_id, "response": {"messageId": "mid-1"}}

    monkeypatch.setattr("xhs_cli.commands._common.run_client_action", lambda ctx, action: action(Client()))
    result = CliRunner().invoke(cli, ["send-message", "user-1", "-c", "你好", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["data"]["receiver_id"] == "user-1"


def test_send_message_rejects_full_chat_url():
    result = CliRunner().invoke(cli, ["send-message", "https://www.xiaohongshu.com/chat?openUid=user-1",
                                      "-c", "你好"])
    assert result.exit_code != 0
    assert "Pass only the openUid" in result.output


def test_send_note_command_uses_note_url(monkeypatch):
    class Client:
        def send_chat_note(self, receiver_id, note_id, **kwargs):
            assert (receiver_id, note_id) == ("user-1", "note-1")
            assert kwargs == {"xsec_token": "token-1", "xsec_source": "pc_feed"}
            return {"receiver_id": receiver_id, "note_id": note_id}

    monkeypatch.setattr("xhs_cli.commands._common.run_client_action", lambda ctx, action: action(Client()))
    result = CliRunner().invoke(cli, ["send-note", "user-1",
                                      "https://www.xiaohongshu.com/explore/note-1?xsec_token=token-1&xsec_source=pc_feed",
                                      "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["data"]["note_id"] == "note-1"


def test_send_chat_note_builds_card_from_note_detail(monkeypatch):
    client = XhsClient({"a1": "test"})
    monkeypatch.setattr(client, "get_note_detail", lambda *args, **kwargs: {"items": [{"note_card": {
        "title": "A note", "type": "normal", "image_list": [{"url_default": "https://example.com/cover.jpg"}],
        "user": {"nickname": "Author", "image": "https://example.com/avatar.jpg"},
    }}]})
    monkeypatch.setattr(client, "get_self_info", lambda: {"user_id": "sender"})
    captured = {}

    def fake_send(receiver_id, wire):
        captured.update(receiver_id=receiver_id, wire=wire)
        return {"receiver_id": receiver_id}

    monkeypatch.setattr(client, "_send_chat_message", fake_send)
    result = client.send_chat_note("recipient", "note-1", xsec_token="token-1", xsec_source="pc_feed")
    client.close()
    inner = _fields(_fields(captured["wire"])[9])
    card = json.loads(json.loads(inner[6])["content"])
    assert result["note_id"] == "note-1"
    assert inner[7] == 3
    assert card["type"] == "note"
    assert card["title"] == "A note"
    assert card["cover"] == "https://example.com/cover.jpg"
    assert card["link"].startswith("https://www.xiaohongshu.com/explore/note-1?")


def test_send_chat_note_uses_creator_listing_when_detail_unavailable(monkeypatch):
    client = XhsClient({"a1": "test"})
    monkeypatch.setattr(client, "get_self_info", lambda: {"user_id": "sender", "nickname": "Author"})

    def missing_detail(*args, **kwargs):
        raise XhsApiError("unavailable")

    monkeypatch.setattr(client, "get_note_detail", missing_detail)
    monkeypatch.setattr(client, "get_creator_note_list", lambda **kwargs: {"notes": [{
        "id": "note-1", "display_title": "Own note", "images_list": [{"url": "https://example.com/cover.jpg"}],
        "xsec_token": "creator-token", "xsec_source": "pc_creatormng",
    }]})
    wire_messages = []
    monkeypatch.setattr(client, "_send_chat_message", lambda receiver, wire: (wire_messages.append(wire), {})[1])
    client.send_chat_note("recipient", "note-1")
    client.close()
    card = json.loads(json.loads(_fields(_fields(wire_messages[0])[9])[6])["content"])
    assert card["title"] == "Own note"
    assert card["user"]["nickname"] == "Author"
    assert "creator-token" in card["link"]


def test_chat_transport_posts_signed_encrypted_payload_once(monkeypatch):
    class Response:
        def json(self):
            return {"code": 0, "data": {"messageId": "mid-1"}}

    calls = []
    client = XhsClient({"a1": "test"})
    monkeypatch.setattr(client, "get_self_info", lambda: {"user_id": "sender"})
    monkeypatch.setattr("xhs_cli.signing.sign_main_api", lambda *args, **kwargs: {"x-s": "signed"})
    monkeypatch.setattr(client._http, "request", lambda *args, **kwargs: (calls.append((args, kwargs)), Response())[1])
    result = client.send_chat_text("receiver", "hello")
    client.close()
    assert result["receiver_id"] == "receiver"
    assert len(calls) == 1
    assert calls[0][0] == ("POST", "https://edith.xiaohongshu.com/api/im/web/short_link/send_message")
    assert calls[0][1]["headers"]["x-s"] == "signed"
    assert calls[0][1]["headers"]["referer"] == "https://www.xiaohongshu.com/chat?openUid=receiver"
    assert len(calls[0][1]["json"]["message"]) % 128 == 0
