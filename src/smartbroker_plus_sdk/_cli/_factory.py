"""Factory for CLI sub-group Typer instances."""

import typer


def make_group(help: str) -> typer.Typer:
    """Construct a sub-group Typer with auto-help on bare invocation."""
    return typer.Typer(help=help, no_args_is_help=True)
