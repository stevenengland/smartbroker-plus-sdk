"""One builder for an account-transactions resource over a mocked httpx client.

Every account-transactions test needs the same three-layer construction —
mocked client, transport, resource — differing only in the JSON body the
client is stubbed to answer with. Building it here keeps a change to
``HttpTransport``'s construction or to the auth policies a one-file change.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import NamedTuple, cast

import httpx
from mockito import mock, when

from smartbroker_plus_sdk._resources._account_transactions import (
    AccountTransactions as AccountTransactionsResource,
)
from smartbroker_plus_sdk._resources._account_transactions_async import (
    AsyncAccountTransactions as AsyncAccountTransactionsResource,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from tests.resources._stub_credentials import (  # private-import-allow: test-suite-internal helper
    API_KEY,
    BEARER,
)


class SyncStub(NamedTuple):
    """A sync resource and the mocked client underneath it, for verification."""

    resource: AccountTransactionsResource
    raw_client: httpx.Client


class AsyncStub(NamedTuple):
    """An async resource and the mocked client underneath it, for verification."""

    resource: AsyncAccountTransactionsResource
    raw_client: httpx.AsyncClient


def _stubbed_response(json_body: object) -> httpx.Response:
    """Build the 200 the mocked client answers with."""
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def sync_stub(json_body: object) -> SyncStub:
    """Build a sync resource whose transport always answers with ``json_body``."""
    raw = mock(httpx.Client)
    when(raw).request(...).thenReturn(_stubbed_response(json_body))
    resource = AccountTransactionsResource(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy(API_KEY, BEARER)),
    )
    return SyncStub(resource, cast(httpx.Client, raw))


def async_stub(json_body: object) -> AsyncStub:
    """Build an async resource whose transport always answers with ``json_body``."""
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw).request(...).thenReturn(_stubbed_response(json_body))
    resource = AsyncAccountTransactionsResource(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(API_KEY, BEARER)),
    )
    return AsyncStub(resource, raw)
