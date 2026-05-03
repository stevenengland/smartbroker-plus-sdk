"""Interactive prompt helpers for the CLI."""

import sys
from dataclasses import dataclass
from typing import Literal, Optional
from urllib.parse import urlparse

import typer


@dataclass
class AccountEntry:
    """Private CLI-layer record for a cached account shown in the picker."""

    cache_key: str
    base_url: str
    client_id: str
    alias: Optional[str]
    environment: Optional[str]
    auth_base_override: Optional[str]
    is_active: bool

    def display_label(self) -> str:
        """Return alias, hostname fallback, or cache key for display."""
        if self.alias:
            return self.alias
        if self.auth_base_override:
            return _hostname_from_url(self.auth_base_override)
        return self.cache_key


def _hostname_from_url(url: str) -> str:
    parsed = urlparse(url)
    hostname = parsed.hostname or url
    if parsed.port and parsed.port not in (80, 443):
        return f"{hostname}:{parsed.port}"
    return hostname


def select_account(accounts: list[AccountEntry]) -> AccountEntry | Literal["new"]:
    """Display a numbered account picker and return the selection or 'new'.

    Args:
        accounts: Cached accounts to display.

    Returns:
        The selected AccountEntry, or the literal ``"new"`` for Add new.
    """
    typer.echo("Accounts:")
    for pos, entry in enumerate(accounts, 1):
        prefix = "* " if entry.is_active else "  "
        typer.echo(f"  [{pos}] {prefix}{entry.display_label()}")
    count = len(accounts)
    typer.echo(f"  [{count + 1}] Add new")
    raw = typer.prompt("Select", default=str(count + 1))
    try:
        idx = int(raw)
    except ValueError:
        return "new"
    if 1 <= idx <= count:
        return accounts[idx - 1]
    return "new"


def prompt_if_missing(
    current: str | None,
    label: str,
    *,
    secret: bool = False,
) -> str:
    """Return *current* if truthy, else prompt interactively or raise.

    Args:
        current: The current value (flag or env).
        label: Human-readable label for the prompt.
        secret: Whether to hide input.

    Returns:
        The resolved non-empty string.

    Raises:
        typer.BadParameter: If non-TTY and value is missing.
    """
    if current:
        return current
    if sys.stdin.isatty():
        answer: str = typer.prompt(label, hide_input=secret)
        return answer
    raise typer.BadParameter(f"{label} is required (set via flag or env)")
