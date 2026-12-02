"""Credential resolver — determines which Smartbroker+ credential to operate on."""

from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential
from smartbroker_plus_sdk._cli._prompts import prompt_if_missing


def resolve_credential(ctx: CliContext, view: CacheView) -> Credential:
    """Resolve the credential using precedence: flags > env > active-pointer > prompt.

    Args:
        ctx: The CLI context with flags and env-derived values.
        view: The command's cache view, naming the active credential.

    Returns:
        The credential.
    """
    base_url = ctx.base_url
    client_id = ctx.client_id

    active = view.active() if not base_url or not client_id else None
    if active is not None:
        base_url = base_url or active.entry.base_url
        client_id = client_id or active.entry.client_id

    base_url = prompt_if_missing(base_url or None, "Base URL")
    client_id = prompt_if_missing(client_id or None, "Client ID")

    return Credential(base_url=base_url, client_id=client_id)
