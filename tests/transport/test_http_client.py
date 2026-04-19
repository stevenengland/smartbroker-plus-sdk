"""Tests for the sync HTTP transport client."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import httpx
import pytest
from mockito import any as any_arg
from mockito import mock, verify, when

from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    SmartbrokerApiError,
    ValidationError,
)
from smartbroker_plus_api._transport._http_client import HttpClient
from tests.transport.conftest import SampleModel as _SampleModel


class TestHeaderInjection:
    def test_injects_authorization_and_api_key_headers(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json={"name": "test", "value": 42},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(
            "GET",
            "/api/items",
            headers=any_arg(),
            json=None,
            params=None,
        ).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="my-api-key",
            bearer_token="my-token",
        )
        client.request("GET", "/api/items", response_model=_SampleModel)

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


class TestDeserialization:
    def test_deserializes_json_into_pydantic_model(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json={"name": "widget", "value": 7},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="key",
            bearer_token="token",
        )
        result = client.request("GET", "/api/items", response_model=_SampleModel)

        assert isinstance(result, _SampleModel)
        assert result.name == "widget"
        assert result.value == 7


class TestErrorMapping:
    @pytest.mark.parametrize(
        ("status_code", "title", "expected_exception"),
        [
            pytest.param(401, "Unauthorized", AuthenticationError, id="401"),
            pytest.param(403, "Forbidden", AuthorizationError, id="403"),
            pytest.param(404, "Not Found", NotFoundError, id="404"),
            pytest.param(400, "Bad Request", ValidationError, id="400"),
            pytest.param(412, "Precondition Failed", ValidationError, id="412"),
            pytest.param(502, "Bad Gateway", ServerError, id="5xx"),
        ],
    )
    def test_raises_mapped_exception_for_status_code(
        self,
        status_code: int,
        title: str,
        expected_exception: type,
    ) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            status_code,
            json={"status": status_code, "title": title},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(expected_exception):
            client.request("GET", "/api/items", response_model=_SampleModel)

    def test_error_carries_problem_detail(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            401,
            json={
                "type": "about:blank",
                "title": "Unauthorized",
                "status": 401,
            },
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="key",
            bearer_token="bad-token",
        )
        with pytest.raises(AuthenticationError) as exc_info:
            client.request("GET", "/api/items", response_model=_SampleModel)

        assert exc_info.value.problem_detail is not None
        assert exc_info.value.problem_detail.status == 401


class TestProblemDetailMapping:
    def test_maps_message_key_to_specific_exception(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            400,
            json={
                "type": "about:blank",
                "title": "Order abgelehnt",
                "status": 400,
                "detail": "Kontostand nicht ausreichend",
                "properties": {"messageKey": "BUYINGPOWER_EXCEEDED"},
            },
            request=httpx.Request("POST", "http://test/api/orders"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        from smartbroker_plus_api.exceptions import BuyingPowerExceededError

        with pytest.raises(BuyingPowerExceededError) as exc_info:
            client.request("POST", "/api/orders", response_model=_SampleModel)

        assert exc_info.value.problem_detail is not None
        assert exc_info.value.problem_detail.message_key == "BUYINGPOWER_EXCEEDED"

    def test_falls_back_to_status_code_when_no_message_key(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            400,
            json={
                "status": 400,
                "title": "Invalid request",
                "detail": "limit must be null",
            },
            request=httpx.Request("POST", "http://test/api/orders"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(ValidationError):
            client.request("POST", "/api/orders", response_model=_SampleModel)


class TestErrorWithoutProblemDetail:
    def test_raises_generic_exception_for_non_json_error(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            500,
            text="Internal Server Error",
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(ServerError):
            client.request("GET", "/api/items", response_model=_SampleModel)

    def test_raises_base_error_for_unknown_status_code(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            418,
            json={"status": 418, "title": "I'm a teapot"},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(SmartbrokerApiError):
            client.request("GET", "/api/items", response_model=_SampleModel)


class TestRequestParameters:
    def test_passes_json_body(self) -> None:
        raw_client = mock(httpx.Client)
        body = {"name": "test", "value": 1}
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("POST", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        client.request(
            "POST",
            "/api/items",
            response_model=_SampleModel,
            json_body=body,
        )

        verify(raw_client).request(
            "POST",
            "/api/items",
            headers=any_arg(),
            json=body,
            params=None,
        )

    def test_passes_query_params(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        client.request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            query_params={"page": "1"},
        )

        verify(raw_client).request(
            "GET",
            "/api/items",
            headers=any_arg(),
            json=None,
            params={"page": "1"},
        )

    def test_passes_list_valued_query_params(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        list_params = {"status": ["OPEN", "EXECUTED"], "tag": ["a", "b"]}
        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        client.request(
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

    def test_merges_extra_headers(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("POST", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        client.request(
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


class TestRequestList:
    """HttpClient.request_list deserializes JSON arrays."""

    def test_returns_list_of_models(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json=[
                {"name": "first", "value": 1},
                {"name": "second", "value": 2},
            ],
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        items = client.request_list(
            "GET",
            "/api/items",
            response_model=_SampleModel,
        )

        assert len(items) == 2
        assert items[0].name == "first"
        assert items[1].value == 2

    def test_returns_empty_list_for_empty_array(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json=[],
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        items = client.request_list(
            "GET",
            "/api/items",
            response_model=_SampleModel,
        )

        assert items == []

    def test_raises_error_on_http_failure(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            401,
            json={"status": 401, "title": "Unauthorized"},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(AuthenticationError):
            client.request_list(
                "GET",
                "/api/items",
                response_model=_SampleModel,
            )


class TestRequestVoid:
    """HttpClient.request_void sends request without deserializing."""

    @pytest.mark.parametrize(
        "status_code",
        [pytest.param(200, id="200-ok"), pytest.param(204, id="204-no-content")],
    )
    def test_succeeds_on_2xx(self, status_code: int) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            status_code,
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        client.request_void("DELETE", "/api/items/1")

    def test_sends_request_with_headers(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        when(raw_client).request(
            "DELETE",
            "/api/items/1",
            headers={
                "Authorization": "Bearer my-token",
                "X-API-KEY": "my-key",
            },
            json=None,
            params=None,
        ).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        client.request_void("DELETE", "/api/items/1")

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

    def test_raises_error_on_failure(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            404,
            json={"status": 404, "title": "Not Found"},
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(client=raw_client, api_key="k", bearer_token="t")
        with pytest.raises(NotFoundError):
            client.request_void("DELETE", "/api/items/1")

    def test_merges_extra_headers(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            request=httpx.Request("DELETE", "http://test/api/items/1"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="my-key",
            bearer_token="my-token",
        )
        client.request_void(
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


class TestBearerTokenCallable:
    """HttpClient resolves callable bearer tokens dynamically."""

    def test_resolves_callable_bearer_token(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(
            "GET",
            "/api/items",
            headers=any_arg(),
            json=None,
            params=None,
        ).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="key",
            bearer_token=lambda: "dynamic-token",
        )
        client.request("GET", "/api/items", response_model=_SampleModel)

        verify(raw_client).request(
            "GET",
            "/api/items",
            headers={
                "Authorization": "Bearer dynamic-token",
                "X-API-KEY": "key",
            },
            json=None,
            params=None,
        )

    def test_static_string_still_works(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json={"name": "test", "value": 1},
            request=httpx.Request("GET", "http://test/api/items"),
        )
        when(raw_client).request(...).thenReturn(response)

        client = HttpClient(
            client=raw_client,
            api_key="key",
            bearer_token="static-token",
        )
        client.request("GET", "/api/items", response_model=_SampleModel)

        verify(raw_client).request(
            "GET",
            "/api/items",
            headers={
                "Authorization": "Bearer static-token",
                "X-API-KEY": "key",
            },
            json=None,
            params=None,
        )
