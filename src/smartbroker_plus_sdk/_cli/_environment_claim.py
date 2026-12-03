"""The one-credential-per-environment rule a login is judged by."""

from typing import Collection, Optional

from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential_cache import open_credential_cache
from smartbroker_plus_sdk._cli._login_destination import LoginDestination
from smartbroker_plus_sdk._cli._output import exit_with_error

_ENVIRONMENT_HELD = (
    "A {environment!r} credential already exists (key {holder!r})."
    " Only one credential per environment is allowed."
)


def require_environment_free(
    view: CacheView, environment: Optional[str], keys: Collection[str]
) -> None:
    """Exit 1 unless the login may hold ``environment`` under one of ``keys``.

    Args:
        view: The cache view the rule is judged on.
        environment: The named environment the login claims, or ``None``.
        keys: The cache keys the login may hold it under, left unread.
    """
    if environment is None:
        return
    holder = view.environment_holder(environment, keys)
    if holder is not None:
        exit_with_error(
            _ENVIRONMENT_HELD.format(environment=environment, holder=holder)
        )


def require_still_free(cli_ctx: CliContext, destination: LoginDestination) -> None:
    """Judge the rule again for ``destination`` on the cache as it is now.

    Runs right before a browser login writes its row. Another credential
    may have claimed the environment while the browser was open, including
    one the login replaced and that was logged in to again meanwhile, so
    only the key the login writes under is left out; the login still acts
    on its one read of its own row. Nothing is locked between this check
    and the write, so two logins of different credentials for one
    environment that both pass it in that instant can both succeed.

    Args:
        cli_ctx: The CLI context, locating the cache.
        destination: Where the login is about to write, and the environment
            it claims there.
    """
    fresh = open_credential_cache(cli_ctx).read()
    require_environment_free(
        fresh, destination.environment, {destination.snapshot.cache_key}
    )
