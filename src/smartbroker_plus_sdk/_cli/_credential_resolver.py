"""Credential resolver — determines which Smartbroker+ credential to operate on."""

from typing import Optional

from smartbroker_plus_sdk import (
    ActiveCredentialStore,
    FileTokenCache,
    resolve_cache_dir,
)
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferencesStore
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential
from smartbroker_plus_sdk._cli._prompts import prompt_if_missing


def build_file_cache(ctx: CliContext) -> FileTokenCache:
    """Build a FileTokenCache from the CLI context."""
    cache_dir = resolve_cache_dir(flag_value=ctx.cache_dir)
    return FileTokenCache(cache_dir)


def build_prefs_store(ctx: CliContext) -> CredentialPreferencesStore:
    """Build a CredentialPreferencesStore from the CLI context."""
    cache_dir = resolve_cache_dir(flag_value=ctx.cache_dir)
    return CredentialPreferencesStore(cache_dir)


def build_active_store(ctx: CliContext) -> ActiveCredentialStore:
    """Build an ActiveCredentialStore from the CLI context."""
    cache_dir = resolve_cache_dir(flag_value=ctx.cache_dir)
    return ActiveCredentialStore(cache_dir)


def resolve_credential(ctx: CliContext) -> Optional[Credential]:
    """Resolve the credential using precedence: flags > env > active-pointer > prompt.

    Args:
        ctx: The CLI context with flags and env-derived values.

    Returns:
        A Credential if one could be resolved, None otherwise.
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

    return Credential(base_url=base_url, client_id=client_id)
