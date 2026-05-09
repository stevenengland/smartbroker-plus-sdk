"""Account gate — precondition checks for CLI commands."""

from smartbroker_plus_sdk._cli._account_resolver import (
    build_active_store,
    build_file_cache,
)
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError

_ZERO_ACCOUNT_MSG = "No account configured. Run 'sbplus auth login' to get started."
_INACTIVE_ACCOUNT_MSG = (
    "No active account. Run 'sbplus auth use <client_id>' to select one."
)
_AUTH_USE_ZERO_MSG = "No accounts to switch to. Run 'sbplus auth login' first."


def require_active_account(ctx: CliContext) -> None:
    """Raise NotConfiguredError if no active account is configured.

    Three-way branch:
      1. Active store non-empty → return silently.
      2. Active empty, cache empty → zero-account message.
      3. Active empty, cache non-empty → inactive-account message.
    """
    store = build_active_store(ctx)
    if store.load() is not None:
        return

    cache = build_file_cache(ctx)
    if cache.keys():
        raise NotConfiguredError(_INACTIVE_ACCOUNT_MSG)

    raise NotConfiguredError(_ZERO_ACCOUNT_MSG)


def require_any_account(ctx: CliContext) -> None:
    """Raise NotConfiguredError if the multi-account cache is empty."""
    cache = build_file_cache(ctx)
    if cache.keys():
        return
    raise NotConfiguredError(_AUTH_USE_ZERO_MSG)
