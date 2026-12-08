"""Notification reply command behavior."""

import json

from click.testing import CliRunner

from xhs_cli.cli import cli
from xhs_cli.formatter_normalizers import normalize_notifications

NOTIFICATIONS = {"message_list": [
    {"title": "评论了你的笔记", "user_info": {"nickname": "A"},
     "item_info": {"id": "note-1", "content": "A note"},
     "comment_info": {"id": "comment-1", "content": "Hello"}},
]}


def test_normalize_notification_comment_fields():
    assert normalize_notifications(NOTIFICATIONS)[0] == {
        "nickname": "A", "title": "评论了你的笔记", "note_content": "A note",
        "comment_content": "Hello", "note_id": "note-1", "comment_id": "comment-1",
        "time": 0,
    }


def test_reply_notification_uses_note_and_comment_ids(monkeypatch):
    class Client:
        def get_notification_mentions(self, **kwargs):
            assert kwargs == {"cursor": "", "num": 20}
            return NOTIFICATIONS

        def reply_comment(self, note_id, comment_id, content):
            assert (note_id, comment_id, content) == ("note-1", "comment-1", "Thanks")
            return {"id": "reply-1"}

    monkeypatch.setattr("xhs_cli.commands._common.run_client_action", lambda ctx, action: action(Client()))
    result = CliRunner().invoke(cli, ["reply-notification", "1", "-c", "Thanks", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["data"]["comment_id"] == "comment-1"


def test_reply_notification_rejects_non_comment(monkeypatch):
    monkeypatch.setattr("xhs_cli.commands._common.run_client_action", lambda ctx, action: action(
        type("Client", (), {"get_notification_mentions": lambda self, **kwargs: {"message_list": [{}]}})()
    ))
    result = CliRunner().invoke(cli, ["reply-notification", "1", "-c", "Thanks"])
    assert result.exit_code != 0
    assert "not a replyable comment" in result.output
