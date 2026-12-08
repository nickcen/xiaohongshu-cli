"""Private chat commands."""

import click

from ..formatter import print_success
from ..note_refs import resolve_note_reference
from ._common import handle_command, structured_output_options


@click.command("send-message")
@click.argument("open_uid")
@click.option("--content", "-c", required=True, help="Text to send as a private message")
@structured_output_options
@click.pass_context
def send_message(ctx, open_uid: str, content: str, as_json: bool, as_yaml: bool):
    """Send a text private message to an openUid."""
    if any(char in open_uid for char in "/?&# "):
        raise click.BadParameter("Pass only the openUid value, not a chat URL", param_hint="open_uid")
    if not content.strip():
        raise click.BadParameter("Message text cannot be empty", param_hint="--content")
    handle_command(ctx, action=lambda client: client.send_chat_text(open_uid, content),
                   render=lambda _data: print_success(f"Message sent to {open_uid}"),
                   as_json=as_json, as_yaml=as_yaml)


@click.command("send-note")
@click.argument("open_uid")
@click.argument("note_id_or_url")
@structured_output_options
@click.pass_context
def send_note(ctx, open_uid: str, note_id_or_url: str, as_json: bool, as_yaml: bool):
    """Send a note card to an openUid instead of a plain text link."""
    if any(char in open_uid for char in "/?&# "):
        raise click.BadParameter("Pass only the openUid value, not a chat URL", param_hint="open_uid")
    note_id, token, source = resolve_note_reference(note_id_or_url)
    handle_command(ctx,
                   action=lambda client: client.send_chat_note(open_uid, note_id, xsec_token=token, xsec_source=source),
                   render=lambda _data: print_success(f"Note {note_id} sent to {open_uid}"),
                   as_json=as_json, as_yaml=as_yaml)
