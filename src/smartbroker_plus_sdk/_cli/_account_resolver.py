"""Account resolver — determines which Smartbroker+ account to operate on."""

from dataclasses import dataclass
from typing import Optional

from smartbroker_plus_sdk import ActiveAccountStore, FileTokenCache, resolve_cache_dir
from smartbroker_plus_sdk._auth._account_prefs import AccountPreferencesStore
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._prompts import prompt_if_missing


@dataclass(frozen=True)
class ResolvedAccount:
    """Resolved account configuration."""

    base_url: str
    client_id: str


def cache_key_for(account: ResolvedAccount) -> str:
    """Build the cache key for a resolved account."""
    return f"{account.base_url}|{account.client_id}"


def build_file_cache(ctx: CliContext) -> FileTokenCache:
    """Build a FileTokenCache from the CLI context."""
    cache_dir = resolve_cache_dir(flag_value=ctx.cache_dir)
    return FileTokenCache(cache_dir)


def build_prefs_store(ctx: CliContext) -> AccountPreferencesStore:
    """Build an AccountPreferencesStore from the CLI context."""
    cache_dir = resolve_cache_dir(flag_value=ctx.cache_dir)
    return AccountPreferencesStore(cache_dir)


def build_active_store(ctx: CliContext) -> ActiveAccountStore:
    """Build an ActiveAccountStore from the CLI context."""
    cache_dir = resolve_cache_dir(flag_value=ctx.cache_dir)
    return ActiveAccountStore(cache_dir)


def resolve_account(ctx: CliContext) -> Optional[ResolvedAccount]:
    """Resolve the account using precedence: flags > env > active-pointer > prompt.

    Args:
        ctx: The CLI context with flags and env-derived values.

    Returns:
        A ResolvedAccount if one could be resolved, None otherwise.
    """
    base_url = ctx.base_url
    client_id = ctx.client_id

    if not base_url or not client_id:
        store = build_active_store(ctx)
        active = store.load()
        if active:
            base_url = base_url or active.base_url
            client_id = client_id or active.client_id

    base_url = prompt_if_missing(base_url or None, "Base URL")
    client_id = prompt_if_missing(client_id or None, "Client ID")

    return ResolvedAccount(base_url=base_url, client_id=client_id)
