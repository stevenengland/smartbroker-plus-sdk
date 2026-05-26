"""Credential gate — precondition checks for CLI commands."""

import logging

import typer

from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential_resolver import (
    build_active_store,
    build_file_cache,
)
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk._cli._output import print_error

logger = logging.getLogger(__name__)

_ZERO_CREDENTIAL_MSG = (
    "No credential configured. Run 'sbplus auth login' to get started."
)
_INACTIVE_CREDENTIAL_MSG = (
    "No active credential. Run 'sbplus auth use <client_id>' to select one."
)
_AUTH_USE_ZERO_MSG = "No credentials to switch to. Run 'sbplus auth login' first."

LOGIN_GLOBALS_REJECTED_MSG = (
    "--base-url and --client-id are only accepted on 'auth login'. "
    "Pass the credential alias as a positional: "
    "'sbplus auth <subcommand> <alias>'."
)


def require_active_credential(ctx: CliContext) -> FileTokenCache:
    """Raise NotConfiguredError if no active credential is configured.

    Three-way branch:
      1. Active store non-empty → return the file cache for caller reuse.
      2. Active empty, cache empty → zero-credential message.
      3. Active empty, cache non-empty → inactive-credential message.
    """
    store = build_active_store(ctx)
    cache = build_file_cache(ctx)
    if store.load() is not None:
        return cache
    if cache.keys():
        logger.debug("gate: active store empty, cache non-empty → inactive credential")
        raise NotConfiguredError(_INACTIVE_CREDENTIAL_MSG)
    logger.debug("gate: active store empty, cache empty → zero credentials")
    raise NotConfiguredError(_ZERO_CREDENTIAL_MSG)


def require_any_credential(ctx: CliContext) -> None:
    """Raise NotConfiguredError if the multi-credential cache is empty."""
    cache = build_file_cache(ctx)
    if cache.keys():
        return
    raise NotConfiguredError(_AUTH_USE_ZERO_MSG)


def reject_login_globals(ctx: CliContext) -> None:
    """Hard-break the selector globals on non-login auth subcommands.

    ``--base-url`` and ``--client-id`` parameterise a *new* credential on
    ``auth login`` only. On ``refresh`` / ``logout`` / ``status`` the
    positional ``[<alias>]`` is the sole selector — either global being
    set is the user violation, exits 2 with the shared usage message.
    """
    if not ctx.base_url and not ctx.client_id:
        return
    print_error(LOGIN_GLOBALS_REJECTED_MSG)
    raise typer.Exit(2)
