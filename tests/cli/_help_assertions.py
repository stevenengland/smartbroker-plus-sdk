"""Case-tolerant assertions over CLI ``--help`` output.

Typer renders argument metavars in lowercase from 0.26 onward. Help
assertions pin that an argument or option is *documented*, never the
framework's casing or decoration, so they survive a rendering change.
"""

from __future__ import annotations


def help_documents(help_output: str, name: str) -> bool:
    """True if ``name`` appears in ``help_output``, ignoring case."""
    return name.casefold() in help_output.casefold()


def assert_help_documents(help_output: str, name: str) -> None:
    """Assert ``name`` is documented somewhere in ``help_output``."""
    assert help_documents(
        help_output, name
    ), f"{name!r} is not documented in the help output:\n{help_output}"


def assert_help_omits(help_output: str, name: str) -> None:
    """Assert ``name`` is absent from ``help_output``, ignoring case."""
    assert not help_documents(
        help_output, name
    ), f"{name!r} unexpectedly appears in the help output:\n{help_output}"
