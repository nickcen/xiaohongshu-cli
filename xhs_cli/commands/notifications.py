"""Notification commands: unread counts and notification feeds."""

import click

from ..command_normalizers import normalize_unread_summary
from ..formatter import console, print_success, render_notifications
from ..formatter_normalizers import normalize_notifications
from ._common import handle_command, structured_output_options


@click.command()
@click.option(
    "--type", "notif_type",
    type=click.Choice(["mentions", "likes", "connections"]),
    default="mentions",
    help="Notification type: mentions (评论和@), likes (赞和收藏), connections (新增关注)",
)
@click.option("--cursor", default="", help="Pagination cursor")
@click.option("--num", default=20, help="Number of items per page")
@structured_output_options
@click.pass_context
def notifications(ctx, notif_type: str, cursor: str, num: int, as_json: bool, as_yaml: bool):
    """View notifications (mentions, likes, connections)."""
    def _load_notifications(client):
        if notif_type == "mentions":
            return client.get_notification_mentions(cursor=cursor, num=num)
        if notif_type == "likes":
            return client.get_notification_likes(cursor=cursor, num=num)
        return client.get_notification_connections(cursor=cursor, num=num)

    handle_command(
        ctx,
        action=_load_notifications,
        render=lambda data: render_notifications(data, notif_type),
        as_json=as_json,
        as_yaml=as_yaml,
    )


@click.command("reply-notification")
@click.argument("index", type=click.IntRange(min=1))
@click.option("--content", "-c", required=True, help="Reply content")
@click.option("--cursor", default="", help="Pagination cursor used when listing notifications")
@click.option("--num", default=20, type=click.IntRange(min=1), help="Page size used when listing notifications")
@structured_output_options
@click.pass_context
def reply_notification(ctx, index: int, content: str, cursor: str, num: int, as_json: bool, as_yaml: bool):
    """Reply to a comment in the current 评论和@ notification page by its 1-based index."""
    def _reply(client):
        messages = normalize_notifications(client.get_notification_mentions(cursor=cursor, num=num))
        if index > len(messages):
            raise click.ClickException(f"Notification #{index} is not on this page ({len(messages)} items)")
        target = messages[index - 1]
        note_id, comment_id = target["note_id"], target["comment_id"]
        if not note_id or not comment_id:
            raise click.ClickException(f"Notification #{index} is not a replyable comment")
        result = client.reply_comment(note_id, comment_id, content)
        return {"note_id": note_id, "comment_id": comment_id, "result": result}

    handle_command(ctx, action=_reply,
                   render=lambda data: print_success(f"Reply posted on comment {data['comment_id']}"),
                   as_json=as_json, as_yaml=as_yaml)


@click.command()
@structured_output_options
@click.pass_context
def unread(ctx, as_json: bool, as_yaml: bool):
    """Show unread notification counts."""
    def _render_unread(data):
        summary = normalize_unread_summary(data)
        console.print(f"📬 未读通知: [bold]{summary['unread_count']}[/bold]")
        console.print(f"   💬 评论和@: {summary['mentions']}")
        console.print(f"   ❤️ 赞和收藏: {summary['likes']}")
        console.print(f"   👥 新增关注: {summary['connections']}")

    handle_command(
        ctx,
        action=lambda client: client.get_unread_count(),
        render=_render_unread,
        as_json=as_json,
        as_yaml=as_yaml,
    )
