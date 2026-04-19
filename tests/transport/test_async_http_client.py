"""Tests for the async HTTP transport client."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import httpx
import pytest
from mockito import any as any_arg
from mockito import mock, verify, when

from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    BuyingPowerExceededError,
    NotFoundError,
    ServerError,
)
from smartbroker_plus_api._transport._http_client import AsyncHttpClient
from tests.transport.conftest import (
    SampleModel as _SampleModel,
    async_future,
    mock_async_client,
)


@pytest.mark.asyncio
class TestAsyncHeaderInjection:
    async def test_injects_authorization_and_api_key_headers(self) -> None:
        response = httpx.Response(
            200,
            json={"name": "test", "value": 42},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock(httpx.AsyncClient)
        when(raw_client).request(
            "GET",
            "/api/items",
            headers=any_arg(),
            json=None,
            params=None,
        ).thenReturn(async_future(response))

        client = AsyncHttpClient(
            client=raw_client,
            api_key="my-api-key",
            bearer_token="my-token",
        )
        await client.request("GET", "/api/items", response_model=_SampleModel)

        verify(raw_client).request(
            "GET",
            "/api/items",
            headers={
                "Authorization": "Bearer my-token",
                "X-API-KEY": "my-api-key",
            },
            json=None,
            params=None,
        )


@pytest.mark.asyncio
class TestAsyncDeserialization:
    async def test_deserializes_json_into_pydantic_model(self) -> None:
        response = httpx.Response(
            200,
            json={"name": "widget", "value": 7},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="key", bearer_token="token")
        result = await client.request("GET", "/api/items", response_model=_SampleModel)

        assert isinstance(result, _SampleModel)
        assert result.name == "widget"
        assert result.value == 7


@pytest.mark.asyncio
class TestAsyncErrorMapping:
    async def test_raises_authentication_error_on_401(self) -> None:
        response = httpx.Response(
            401,
            json={"status": 401, "title": "Unauthorized"},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(AuthenticationError):
            await client.request("GET", "/api/items", response_model=_SampleModel)

    async def test_raises_server_error_on_5xx(self) -> None:
        response = httpx.Response(
            503,
            json={"status": 503, "title": "Service Unavailable"},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(ServerError):
            await client.request("GET", "/api/items", response_model=_SampleModel)

    async def test_maps_message_key_to_specific_exception(self) -> None:
        response = httpx.Response(
            400,
            json={
                "status": 400,
                "title": "Order abgelehnt",
                "properties": {"messageKey": "BUYINGPOWER_EXCEEDED"},
            },
            request=httpx.Request("POST", "http://test/api/orders"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(BuyingPowerExceededError):
            await client.request("POST", "/api/orders", response_model=_SampleModel)

    async def test_raises_generic_error_for_non_json_body(self) -> None:
        response = httpx.Response(
            500,
            text="Internal Server Error",
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(ServerError):
            await client.request("GET", "/api/items", response_model=_SampleModel)


@pytest.mark.asyncio
class TestAsyncRequestParameters:
    async def test_merges_extra_headers(self) -> None:
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("POST", "http://test/api/items"),
        )
        raw_client = mock(httpx.AsyncClient)
        when(raw_client).request(...).thenReturn(async_future(response))

        client = AsyncHttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        await client.request(
            "POST",
            "/api/items",
            response_model=_SampleModel,
            headers={"X-2FA-TOKEN": "2fa-id"},
        )

        verify(raw_client).request(
            "POST",
            "/api/items",
            headers={
                "Authorization": "Bearer my-token",
                "X-API-KEY": "my-key",
                "X-2FA-TOKEN": "2fa-id",
            },
            json=None,
            params=None,
        )

    async def test_passes_list_valued_query_params(self) -> None:
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock(httpx.AsyncClient)
        when(raw_client).request(...).thenReturn(async_future(response))

        list_params = {"status": ["OPEN", "EXECUTED"], "tag": ["a", "b"]}
        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        await client.request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            query_params=list_params,
        )

        verify(raw_client).request(
            "GET",
            "/api/items",
            headers=any_arg(),
            json=None,
            params=list_params,
        )


@pytest.mark.asyncio
class TestAsyncRequestVoid:
    """AsyncHttpClient.request_void sends request without deserializing."""

    @pytest.mark.parametrize(
        "status_code",
        [pytest.param(200, id="200-ok"), pytest.param(204, id="204-no-content")],
    )
    async def test_succeeds_on_2xx(self, status_code: int) -> None:
        response = httpx.Response(
            status_code,
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        raw_client = mock(httpx.AsyncClient)
        when(raw_client).request(...).thenReturn(async_future(response))

        client = AsyncHttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        await client.request_void("DELETE", "/api/items/1")

    async def test_sends_request_with_headers(self) -> None:
        response = httpx.Response(
            200,
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        raw_client = mock(httpx.AsyncClient)
        when(raw_client).request(
            "DELETE",
            "/api/items/1",
            headers={
                "Authorization": "Bearer my-token",
                "X-API-KEY": "my-key",
            },
            json=None,
            params=None,
        ).thenReturn(async_future(response))

        client = AsyncHttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        await client.request_void("DELETE", "/api/items/1")

        verify(raw_client).request(
            "DELETE",
            "/api/items/1",
            headers={
                "Authorization": "Bearer my-token",
                "X-API-KEY": "my-key",
            },
            json=None,
            params=None,
        )

    async def test_raises_error_on_failure(self) -> None:
        response = httpx.Response(
            404,
            json={"status": 404, "title": "Not Found"},
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(NotFoundError):
            await client.request_void("DELETE", "/api/items/1")

    async def test_merges_extra_headers(self) -> None:
        response = httpx.Response(
            200,
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        raw_client = mock(httpx.AsyncClient)
        when(raw_client).request(...).thenReturn(async_future(response))

        client = AsyncHttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        await client.request_void(
            "DELETE",
            "/api/items/1",
            headers={"X-2FA-TOKEN": "2fa-id"},
        )

        verify(raw_client).request(
            "DELETE",
            "/api/items/1",
            headers={
                "Authorization": "Bearer my-token",
                "X-API-KEY": "my-key",
                "X-2FA-TOKEN": "2fa-id",
            },
            json=None,
            params=None,
        )


@pytest.mark.asyncio
class TestAsyncRequestList:
    """AsyncHttpClient.request_list deserializes JSON arrays."""

    async def test_returns_list_of_models(self) -> None:
        response = httpx.Response(
            200,
            json=[
                {"name": "first", "value": 1},
                {"name": "second", "value": 2},
            ],
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        items = await client.request_list(
            "GET",
            "/api/items",
            response_model=_SampleModel,
        )

        assert len(items) == 2
        assert items[0].name == "first"
        assert items[1].value == 2

    async def test_returns_empty_list_for_empty_array(self) -> None:
        response = httpx.Response(
            200,
            json=[],
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        items = await client.request_list(
            "GET",
            "/api/items",
            response_model=_SampleModel,
        )

        assert items == []

    async def test_raises_error_on_http_failure(self) -> None:
        response = httpx.Response(
            401,
            json={"status": 401, "title": "Unauthorized"},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        raw_client = mock_async_client(response)

        client = AsyncHttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(AuthenticationError):
            await client.request_list(
                "GET",
                "/api/items",
                response_model=_SampleModel,
            )
