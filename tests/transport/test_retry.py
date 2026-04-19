"""Tests for the sync retry transport client."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import time

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    RetryExhaustedError,
    ServerError,
    ValidationError,
)
from smartbroker_plus_api._transport._http_client import HttpClient
from tests.transport.conftest import (
    SampleModel as _SampleModel,
    make_retry_client,
)


class TestPassThrough:
    def test_successful_request_passes_through(self) -> None:
        inner = mock(HttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenReturn(expected)

        client = make_retry_client(inner)
        result = client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected

    def test_list_valued_query_params_pass_through(self) -> None:
        inner = mock(HttpClient)
        expected = _SampleModel(name="ok", value=1)
        list_params = {"states": ["OPEN", "EXECUTED"]}
        when(inner).request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            json_body=None,
            query_params=list_params,
            headers=None,
        ).thenReturn(expected)

        client = make_retry_client(inner)
        result = client.request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            query_params=list_params,
        )

        assert result is expected
        verify(inner).request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            json_body=None,
            query_params=list_params,
            headers=None,
        )


class TestRetryOnServerError:
    def test_retries_on_server_error_then_succeeds(self) -> None:
        inner = mock(HttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenRaise(ServerError("HTTP 503")).thenReturn(expected)
        when(time).sleep(...).thenReturn(None)

        client = make_retry_client(inner)
        result = client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected


class TestNoRetryOnClientError:
    def test_does_not_retry_on_authentication_error(self) -> None:
        inner = mock(HttpClient)
        when(inner).request(...).thenRaise(AuthenticationError("HTTP 401"))

        client = make_retry_client(inner)
        with pytest.raises(AuthenticationError):
            client.request("GET", "/api/items", response_model=_SampleModel)

        verify(inner, times=1).request(...)

    def test_does_not_retry_on_validation_error(self) -> None:
        inner = mock(HttpClient)
        when(inner).request(...).thenRaise(ValidationError("HTTP 400"))

        client = make_retry_client(inner)
        with pytest.raises(ValidationError):
            client.request("POST", "/api/orders", response_model=_SampleModel)

        verify(inner, times=1).request(...)


class TestRetryOnConnectionErrors:
    def test_retries_on_connect_error(self) -> None:
        inner = mock(HttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenRaise(
            httpx.ConnectError("Connection refused")
        ).thenReturn(expected)
        when(time).sleep(...).thenReturn(None)

        client = make_retry_client(inner)
        result = client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected

    def test_retries_on_timeout(self) -> None:
        inner = mock(HttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenRaise(
            httpx.ReadTimeout("Read timed out")
        ).thenReturn(expected)
        when(time).sleep(...).thenReturn(None)

        client = make_retry_client(inner)
        result = client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected


class TestExponentialBackoff:
    def test_backoff_delays_increase_exponentially(self) -> None:
        inner = mock(HttpClient)
        when(inner).request(...).thenRaise(ServerError("HTTP 503")).thenRaise(
            ServerError("HTTP 503")
        ).thenRaise(ServerError("HTTP 503")).thenReturn(
            _SampleModel(name="ok", value=1)
        )
        when(time).sleep(...).thenReturn(None)

        client = make_retry_client(inner, base_delay=1.0, max_delay=60.0)
        client.request("GET", "/api/items", response_model=_SampleModel)

        verify(time).sleep(1.0)
        verify(time).sleep(2.0)
        verify(time).sleep(4.0)

    def test_backoff_is_capped_at_max_delay(self) -> None:
        inner = mock(HttpClient)
        when(inner).request(...).thenRaise(ServerError("HTTP 503")).thenRaise(
            ServerError("HTTP 503")
        ).thenRaise(ServerError("HTTP 503")).thenReturn(
            _SampleModel(name="ok", value=1)
        )
        when(time).sleep(...).thenReturn(None)

        client = make_retry_client(inner, base_delay=2.0, max_delay=5.0)
        client.request("GET", "/api/items", response_model=_SampleModel)

        verify(time).sleep(2.0)
        verify(time).sleep(4.0)
        verify(time).sleep(5.0)


class TestMaxRetriesExhausted:
    def test_raises_retry_exhausted_after_max_retries(self) -> None:
        inner = mock(HttpClient)
        when(inner).request(...).thenRaise(ServerError("HTTP 503"))
        when(time).sleep(...).thenReturn(None)

        client = make_retry_client(inner, max_retries=2)
        with pytest.raises(RetryExhaustedError):
            client.request("GET", "/api/items", response_model=_SampleModel)

        verify(inner, times=3).request(...)

    def test_retry_exhausted_wraps_last_exception(self) -> None:
        inner = mock(HttpClient)
        original = ServerError("HTTP 503")
        when(inner).request(...).thenRaise(original)
        when(time).sleep(...).thenReturn(None)

        client = make_retry_client(inner, max_retries=1)
        with pytest.raises(RetryExhaustedError) as exc_info:
            client.request("GET", "/api/items", response_model=_SampleModel)

        assert exc_info.value.__cause__ is original
