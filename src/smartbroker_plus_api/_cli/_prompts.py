"""Interactive prompt helpers for the CLI."""

import sys

import typer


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
