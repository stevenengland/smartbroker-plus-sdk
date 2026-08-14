"""Authentication policy protocols for HTTP transport.

The ``AuthPolicy`` / ``AsyncAuthPolicy`` Protocols are hand-written: a
Protocol must exist on both the sync and async side for static analysis,
so it cannot live in a generated ``DO NOT EDIT`` twin. The concrete impl
classes are generated from ``_auth_policy_impls_async.py`` and re-exported
here so the existing import surface stays stable.
"""

from collections.abc import MutableMapping
from typing import Protocol

from smartbroker_plus_sdk._transport._auth_policy_impls import (
    ApiKeyBearerPolicy as ApiKeyBearerPolicy,
)
from smartbroker_plus_sdk._transport._auth_policy_impls import (
    BearerOnlyPolicy as BearerOnlyPolicy,
)
from smartbroker_plus_sdk._transport._auth_policy_impls import (
    NoAuthPolicy as NoAuthPolicy,
)
from smartbroker_plus_sdk._transport._auth_policy_impls_async import (
    AsyncApiKeyBearerPolicy as AsyncApiKeyBearerPolicy,
)
from smartbroker_plus_sdk._transport._auth_policy_impls_async import (
    AsyncBearerOnlyPolicy as AsyncBearerOnlyPolicy,
)
from smartbroker_plus_sdk._transport._auth_policy_impls_async import (
    AsyncNoAuthPolicy as AsyncNoAuthPolicy,
)


class AuthPolicy(Protocol):
    """Augments outbound request headers with authentication credentials.

    A policy that sets ``Authorization`` must leave an already-present one
    alone: a caller that supplied the header has credentials bound to it
    that the policy cannot see. See ``_apply_bearer`` in
    ``_auth_policy_impls_async.py`` for the pairing this protects.
    """

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject auth headers into the given mapping.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """


class AsyncAuthPolicy(Protocol):
    """Async variant of AuthPolicy for coroutine-based token sources.

    Carries the same pre-set ``Authorization`` contract as
    :class:`AuthPolicy`.
    """

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject auth headers asynchronously into the given mapping.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
