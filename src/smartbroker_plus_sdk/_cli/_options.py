"""Shared CLI option factories.

Single source of truth for the name, type, help text, and environment-variable
binding of CLI options used across more than one command. Each factory returns
a fresh ``typer.Option`` so it can be used directly as a per-parameter default
without sharing mutable state between parameters.

Environment-variable names follow the project rule: the flag name, uppercased,
with a ``SMARTBROKER_`` prefix. When a variable is exported, the matching flag
becomes optional; an explicit flag still wins over the environment value.
"""

from typing import Any

import typer

_PORTFOLIO_HELP = "Portfolio ID."
_ACCOUNT_HELP = "Account ID."
_EXCHANGE_HELP = "Exchange short code."
_PAGE_SIZE_HELP = "Page size."


def portfolio_option(
    default: Any = ...,
    help: str = _PORTFOLIO_HELP,
) -> Any:
    """Build the ``--portfolio`` option, backed by ``SMARTBROKER_PORTFOLIO``."""
    return typer.Option(
        default,
        "--portfolio",
        help=help,
        envvar="SMARTBROKER_PORTFOLIO",
    )


def account_option(
    default: Any = None,
    help: str = _ACCOUNT_HELP,
) -> Any:
    """Build the ``--account`` option, backed by ``SMARTBROKER_ACCOUNT``."""
    return typer.Option(
        default,
        "--account",
        help=help,
        envvar="SMARTBROKER_ACCOUNT",
    )


def exchange_option(
    default: Any = ...,
    help: str = _EXCHANGE_HELP,
) -> Any:
    """Build the ``--exchange`` option, backed by ``SMARTBROKER_EXCHANGE``."""
    return typer.Option(
        default,
        "--exchange",
        help=help,
        envvar="SMARTBROKER_EXCHANGE",
    )


def page_size_option(
    default: int = 20,
    help: str = _PAGE_SIZE_HELP,
) -> Any:
    """Build the ``--page-size`` option, backed by ``SMARTBROKER_PAGE_SIZE``."""
    return typer.Option(
        default,
        "--page-size",
        help=help,
        envvar="SMARTBROKER_PAGE_SIZE",
    )
