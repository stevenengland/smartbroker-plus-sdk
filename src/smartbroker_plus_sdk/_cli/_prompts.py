"""Interactive prompt helpers for the CLI."""

import sys
from typing import Literal

import typer

from smartbroker_plus_sdk._cli._credential import CredentialEntry, display_label


def select_credential(
    credentials: list[CredentialEntry],
) -> CredentialEntry | Literal["new"]:
    """Display a numbered credential picker and return the selection or 'new'.

    Args:
        credentials: Cached credentials to display.

    Returns:
        The selected CredentialEntry, or the literal ``"new"`` for Add new.
    """
    typer.echo("Accounts:")
    for pos, entry in enumerate(credentials, 1):
        prefix = "* " if entry.is_active else "  "
        typer.echo(f"{prefix}[{pos}] {display_label(entry)}")
    count = len(credentials)
    typer.echo(f"  [{count + 1}] Add new")
    raw = typer.prompt("Select", default=str(count + 1))
    try:
        idx = int(raw)
    except ValueError:
        return "new"
    if 1 <= idx <= count:
        return credentials[idx - 1]
    return "new"


def stdin_is_tty() -> bool:
    """Return True when stdin is a real terminal.

    The one probe every CLI prompt path asks, so a test can stub it in a
    single place; ``CliRunner`` swaps ``sys.stdin`` and would otherwise hide
    the interactive branches.
    """
    return sys.stdin.isatty()


def prompt_if_missing(
    current: str | None,
    label: str,
    *,
    secret: bool = False,
    interactive: bool = True,
) -> str:
    """Return *current* if truthy, else prompt interactively or raise.

    Args:
        current: The current value (flag or env).
        label: Human-readable label for the prompt.
        secret: Whether to hide input.
        interactive: Whether the run allows prompting at all; ``False``
            raises on a missing value even on a TTY.

    Returns:
        The resolved non-empty string.

    Raises:
        typer.BadParameter: If the value is missing and no prompt is allowed.
    """
    if current:
        return current
    if interactive and stdin_is_tty():
        answer: str = typer.prompt(label, hide_input=secret)
        return answer
    raise typer.BadParameter(f"{label} is required (set via flag or env)")
