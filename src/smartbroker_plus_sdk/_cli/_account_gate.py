"""Account gate — precondition checks for CLI commands."""

import logging

from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._account_resolver import (
    build_active_store,
    build_file_cache,
)
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError

logger = logging.getLogger(__name__)

_ZERO_ACCOUNT_MSG = "No account configured. Run 'sbplus auth login' to get started."
_INACTIVE_ACCOUNT_MSG = (
    "No active account. Run 'sbplus auth use <client_id>' to select one."
)
_AUTH_USE_ZERO_MSG = "No accounts to switch to. Run 'sbplus auth login' first."


def require_active_account(ctx: CliContext) -> FileTokenCache:
    """Raise NotConfiguredError if no active account is configured.

    Three-way branch:
      1. Active store non-empty → return the file cache for caller reuse.
      2. Active empty, cache empty → zero-account message.
      3. Active empty, cache non-empty → inactive-account message.
    """
    store = build_active_store(ctx)
    cache = build_file_cache(ctx)
    if store.load() is not None:
        return cache
    if cache.keys():
        logger.debug("gate: active store empty, cache non-empty → inactive account")
        raise NotConfiguredError(_INACTIVE_ACCOUNT_MSG)
    logger.debug("gate: active store empty, cache empty → zero accounts")
    raise NotConfiguredError(_ZERO_ACCOUNT_MSG)


def require_any_account(ctx: CliContext) -> None:
    """Raise NotConfiguredError if the multi-account cache is empty."""
    cache = build_file_cache(ctx)
    if cache.keys():
        return
    raise NotConfiguredError(_AUTH_USE_ZERO_MSG)
