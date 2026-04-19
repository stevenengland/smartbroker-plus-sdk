"""Tests for BearerHttpClient and AsyncBearerHttpClient."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

from types import MappingProxyType
from typing import Final, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    ValidationError,
)
from smartbroker_plus_api._transport._bearer_http_client import (
    AsyncBearerHttpClient,
    BearerHttpClient,
)
from tests.transport.conftest import SampleModel, async_future

_ABSOLUTE_URL = "https://api.example.com/transaction-service/api/v1/transactions/me"
_AUTH_HEADER: Final = MappingProxyType({"Authorization": "Bearer tok"})


class _SyncAdapter:
    def __init__(self) -> None:
        self.raw = mock(httpx.Client)
        self.client = BearerHttpClient(client=self.raw, bearer_token="tok")

    def setup_response(self, response: httpx.Response) -> None:
        when(self.raw).request(...).thenReturn(response)


class _AsyncAdapter:
    def __init__(self) -> None:
        self.raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        self.client = AsyncBearerHttpClient(client=self.raw, bearer_token="tok")

    def setup_response(self, response: httpx.Response) -> None:
        when(self.raw).request(...).thenReturn(async_future(response))


def _make_response(status: int = 200, body: object = None) -> httpx.Response:
    return httpx.Response(
        status,
        json=body or {"name": "x", "value": 1},
        request=httpx.Request("GET", _ABSOLUTE_URL),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestBearerHttpClientHeaders:
    """BearerHttpClient sends only Authorization header (no X-API-KEY)."""

    async def test_request_injects_bearer_header(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        adapter.setup_response(_make_response())

        if isinstance(adapter, _SyncAdapter):
            adapter.client.request("GET", _ABSOLUTE_URL, response_model=SampleModel)
        else:
            await adapter.client.request(
                "GET", _ABSOLUTE_URL, response_model=SampleModel
            )

        verify(adapter.raw).request(
            "GET",
            _ABSOLUTE_URL,
            headers=_AUTH_HEADER,
            params=None,
        )

    async def test_request_merges_extra_headers(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        adapter.setup_response(_make_response())

        extra = {"X-2FA-TOKEN": "twofaval"}
        expected_headers = {**_AUTH_HEADER, **extra}

        if isinstance(adapter, _SyncAdapter):
            adapter.client.request(
                "GET",
                _ABSOLUTE_URL,
                response_model=SampleModel,
                headers=extra,
            )
        else:
            await adapter.client.request(
                "GET",
                _ABSOLUTE_URL,
                response_model=SampleModel,
                headers=extra,
            )

        verify(adapter.raw).request(
            "GET",
            _ABSOLUTE_URL,
            headers=expected_headers,
            params=None,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestBearerHttpClientDeserialization:
    async def test_request_returns_deserialized_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        adapter.setup_response(_make_response(body={"name": "item", "value": 42}))

        if isinstance(adapter, _SyncAdapter):
            result = adapter.client.request(
                "GET", _ABSOLUTE_URL, response_model=SampleModel
            )
        else:
            result = await adapter.client.request(
                "GET", _ABSOLUTE_URL, response_model=SampleModel
            )

        assert isinstance(result, SampleModel)
        assert result.name == "item"
        assert result.value == 42

    async def test_request_list_returns_list_of_models(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        body = [{"name": "a", "value": 1}, {"name": "b", "value": 2}]
        response = httpx.Response(
            200,
            json=body,
            request=httpx.Request("GET", _ABSOLUTE_URL),
        )
        adapter.setup_response(response)

        if isinstance(adapter, _SyncAdapter):
            result = adapter.client.request_list(
                "GET", _ABSOLUTE_URL, response_model=SampleModel
            )
        else:
            result = await adapter.client.request_list(
                "GET", _ABSOLUTE_URL, response_model=SampleModel
            )

        assert len(result) == 2
        assert result[0].name == "a"
        assert result[1].name == "b"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestBearerHttpClientErrorMapping:
    @pytest.mark.parametrize(
        ("status_code", "expected_exception"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
            (404, NotFoundError),
            (400, ValidationError),
            (500, ServerError),
        ],
    )
    async def test_raises_mapped_exception_for_error_status(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
        status_code: int,
        expected_exception: type,
    ) -> None:
        adapter = make_adapter()
        adapter.setup_response(
            httpx.Response(
                status_code,
                json={"status": status_code, "title": "error"},
                request=httpx.Request("GET", _ABSOLUTE_URL),
            )
        )

        with pytest.raises(expected_exception):
            if isinstance(adapter, _SyncAdapter):
                adapter.client.request("GET", _ABSOLUTE_URL, response_model=SampleModel)
            else:
                await adapter.client.request(
                    "GET", _ABSOLUTE_URL, response_model=SampleModel
                )


class TestBearerHttpClientCallableToken:
    def test_resolves_callable_bearer_token(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response())
        client = BearerHttpClient(client=raw, bearer_token=lambda: "dynamic-token")

        client.request("GET", _ABSOLUTE_URL, response_model=SampleModel)

        verify(raw).request(
            "GET",
            _ABSOLUTE_URL,
            headers={"Authorization": "Bearer dynamic-token"},
            params=None,
        )
