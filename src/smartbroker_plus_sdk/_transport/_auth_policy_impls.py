# GENERATED FROM _auth_policy_impls_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Concrete authentication policy implementations for HTTP transport."""

from collections.abc import MutableMapping

from smartbroker_plus_sdk._transport._bearer_token_source import (
    BearerTokenSource,
)

_AUTH_HEADER = "Authorization"


class BearerOnlyPolicy:
    """Adds the Authorization (Bearer) header, the only credential the API takes."""

    def __init__(self, bearer_source: BearerTokenSource) -> None:
        self._bearer_source = bearer_source

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization header only.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        token = self._bearer_source()
        headers[_AUTH_HEADER] = f"Bearer {token}"
