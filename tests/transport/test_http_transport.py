"""Tests for HttpTransport and AsyncHttpTransport."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import asyncio
import logging
import re
import time
from typing import Any, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    RetryExhaustedError,
    ServerError,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
    AsyncBearerOnlyPolicy,
    AsyncNoAuthPolicy,
    BearerOnlyPolicy,
    NoAuthPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
    _SAFE_METHODS,
)
from smartbroker_plus_sdk._transport._retry import RetryPolicy
from tests.transport.conftest import SampleModel

_API_KEY = "test-api-key"
_BEARER = "test-bearer-token"
_URL = "/api/v1/test"
_ABSOLUTE_URL = "https://other.host/v1/resource"
_EXPECTED_B2B_HEADERS = {
    "Authorization": f"Bearer {_BEARER}",
    "X-API-KEY": _API_KEY,
}
_EXPECTED_BEARER_HEADERS = {"Authorization": f"Bearer {_BEARER}"}
_ERROR_CASES = [
    pytest.param(400, Exception, id="400"),
    pytest.param(401, AuthenticationError, id="401"),
    pytest.param(403, AuthorizationError, id="403"),
    pytest.param(404, NotFoundError, id="404"),
    pytest.param(500, ServerError, id="500"),
]


def _no_delay_policy(max_retries: int) -> RetryPolicy:
    return RetryPolicy(max_retries=max_retries, base_delay=0, max_delay=0)


_RETRY_LINE = re.compile(r"^retry \d+/\d+ after \d+ ms \(\w+\)$")


def _retry_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING
        and record.name == "smartbroker_plus_sdk._transport._http_transport"
        and record.getMessage().startswith("retry ")
        and not record.getMessage().startswith("retry exhausted")
    ]


def _exhausted_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING
        and record.name == "smartbroker_plus_sdk._transport._http_transport"
        and record.getMessage().startswith("retry exhausted")
    ]


def _make_sync_ok(data: dict[str, Any] | list[Any] | None = None) -> httpx.Response:
    if data is None:
        data = {"name": "test", "value": 42}
    return httpx.Response(200, json=data, request=httpx.Request("GET", _URL))


def _make_error(status: int) -> httpx.Response:
    return httpx.Response(
        status,
        json={"status": status, "title": "error"},
        request=httpx.Request("GET", _URL),
    )


def _b2b_transport(
    raw: httpx.Client, retry: RetryPolicy | None = None
) -> HttpTransport:
    return HttpTransport(
        client=raw,
        auth=ApiKeyBearerPolicy(_API_KEY, _BEARER),
        retry_policy=retry,
    )


def _bearer_transport(raw: httpx.Client) -> HttpTransport:
    return HttpTransport(client=raw, auth=BearerOnlyPolicy(_BEARER))


def _async_b2b_transport(
    raw: httpx.AsyncClient,
    retry: RetryPolicy | None = None,
) -> AsyncHttpTransport:
    return AsyncHttpTransport(
        client=raw,
        auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER),
        retry_policy=retry,
    )


def _async_bearer_transport(raw: httpx.AsyncClient) -> AsyncHttpTransport:
    return AsyncHttpTransport(client=raw, auth=AsyncBearerOnlyPolicy(_BEARER))


# ── Auth header injection ──────────────────────────────────────────────────────


class TestAuthHeaders:
    def test_b2b_policy_injects_both_headers(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _b2b_transport(raw).request("GET", _URL, response_model=SampleModel)
        verify(raw).request(
            "GET", _URL, headers=_EXPECTED_B2B_HEADERS, json=None, params=None
        )

    def test_bearer_only_policy_injects_one_header(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _bearer_transport(raw).request("GET", _URL, response_model=SampleModel)
        verify(raw).request(
            "GET", _URL, headers=_EXPECTED_BEARER_HEADERS, json=None, params=None
        )

    def test_policy_respects_caller_auth_header(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _b2b_transport(raw).request(
            "GET",
            _URL,
            response_model=SampleModel,
            headers={"Authorization": "Bearer injected-by-caller"},
        )
        verify(raw).request(
            "GET",
            _URL,
            headers={
                "Authorization": "Bearer injected-by-caller",
                "X-API-KEY": _API_KEY,
            },
            json=None,
            params=None,
        )

    def test_bearer_only_policy_respects_caller_auth_header(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _bearer_transport(raw).request(
            "GET",
            _URL,
            response_model=SampleModel,
            headers={"Authorization": "Bearer injected-by-caller"},
        )
        verify(raw).request(
            "GET",
            _URL,
            headers={"Authorization": "Bearer injected-by-caller"},
            json=None,
            params=None,
        )

    @pytest.mark.asyncio()
    async def test_async_bearer_only_policy_respects_caller_auth_header(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        await _async_bearer_transport(raw).request(
            "GET",
            _URL,
            response_model=SampleModel,
            headers={"Authorization": "Bearer injected-by-caller"},
        )
        verify(raw).request(
            "GET",
            _URL,
            headers={"Authorization": "Bearer injected-by-caller"},
            json=None,
            params=None,
        )

    def test_policy_respects_a_lowercased_caller_auth_header(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _bearer_transport(raw).request(
            "GET",
            _URL,
            response_model=SampleModel,
            headers={"authorization": "Bearer injected-by-caller"},
        )
        verify(raw).request(
            "GET",
            _URL,
            headers={"authorization": "Bearer injected-by-caller"},
            json=None,
            params=None,
        )

    @pytest.mark.asyncio()
    async def test_async_policy_respects_a_lowercased_caller_auth_header(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        await _async_bearer_transport(raw).request(
            "GET",
            _URL,
            response_model=SampleModel,
            headers={"authorization": "Bearer injected-by-caller"},
        )
        verify(raw).request(
            "GET",
            _URL,
            headers={"authorization": "Bearer injected-by-caller"},
            json=None,
            params=None,
        )

    @pytest.mark.asyncio()
    async def test_async_b2b_policy_injects_both_headers(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        await _async_b2b_transport(raw).request("GET", _URL, response_model=SampleModel)
        verify(raw).request(
            "GET", _URL, headers=_EXPECTED_B2B_HEADERS, json=None, params=None
        )

    @pytest.mark.asyncio()
    async def test_async_bearer_only_policy_injects_one_header(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        await _async_bearer_transport(raw).request(
            "GET", _URL, response_model=SampleModel
        )
        verify(raw).request(
            "GET", _URL, headers=_EXPECTED_BEARER_HEADERS, json=None, params=None
        )

    def test_b2b_policy_none_key_omits_x_api_key_header(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        HttpTransport(
            client=raw,
            auth=ApiKeyBearerPolicy(None, _BEARER),
        ).request("GET", _URL, response_model=SampleModel)
        verify(raw).request(
            "GET", _URL, headers=_EXPECTED_BEARER_HEADERS, json=None, params=None
        )

    @pytest.mark.asyncio()
    async def test_async_b2b_policy_none_key_omits_x_api_key_header(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        await AsyncHttpTransport(
            client=raw,
            auth=AsyncApiKeyBearerPolicy(None, _BEARER),
        ).request("GET", _URL, response_model=SampleModel)
        verify(raw).request(
            "GET", _URL, headers=_EXPECTED_BEARER_HEADERS, json=None, params=None
        )


# ── NoAuthPolicy ──────────────────────────────────────────────────────────────


class TestNoAuthPolicy:
    def test_no_auth_policy_sends_empty_headers(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        HttpTransport(client=raw, auth=NoAuthPolicy()).request(
            "GET", _URL, response_model=SampleModel
        )
        verify(raw).request("GET", _URL, headers={}, json=None, params=None)

    @pytest.mark.asyncio()
    async def test_async_no_auth_policy_sends_empty_headers(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        await AsyncHttpTransport(client=raw, auth=AsyncNoAuthPolicy()).request(
            "GET", _URL, response_model=SampleModel
        )
        verify(raw).request("GET", _URL, headers={}, json=None, params=None)


# ── Callable token source ─────────────────────────────────────────────────────


class TestCallableTokenSource:
    def test_callable_bearer_resolved_per_request(self) -> None:
        tokens = iter(["first", "second"])
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        transport = HttpTransport(
            client=raw, auth=ApiKeyBearerPolicy(_API_KEY, lambda: next(tokens))
        )
        transport.request("GET", _URL, response_model=SampleModel)
        verify(raw).request(
            "GET",
            _URL,
            headers={"Authorization": "Bearer first", "X-API-KEY": _API_KEY},
            json=None,
            params=None,
        )

    @pytest.mark.asyncio()
    async def test_async_callable_awaited_when_coroutine(self) -> None:
        async def async_token() -> str:
            return "async-tok"

        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        transport = AsyncHttpTransport(
            client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, async_token)
        )
        await transport.request("GET", _URL, response_model=SampleModel)
        verify(raw).request(
            "GET",
            _URL,
            headers={"Authorization": "Bearer async-tok", "X-API-KEY": _API_KEY},
            json=None,
            params=None,
        )


# ── request() deserialization ─────────────────────────────────────────────────


class TestRequestDeserialization:
    def test_returns_deserialized_model(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok({"name": "hello", "value": 7}))
        result = _b2b_transport(raw).request("GET", _URL, response_model=SampleModel)
        assert result.name == "hello"
        assert result.value == 7

    def test_passes_json_body(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _b2b_transport(raw).request(
            "POST", _URL, response_model=SampleModel, json_body={"key": "val"}
        )
        verify(raw).request(
            "POST",
            _URL,
            headers=_EXPECTED_B2B_HEADERS,
            json={"key": "val"},
            params=None,
        )

    def test_passes_query_params(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _b2b_transport(raw).request(
            "GET", _URL, response_model=SampleModel, query_params={"q": "1"}
        )
        verify(raw).request(
            "GET",
            _URL,
            headers=_EXPECTED_B2B_HEADERS,
            json=None,
            params={"q": "1"},
        )

    @pytest.mark.asyncio()
    async def test_async_returns_deserialized_model(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok({"name": "async", "value": 3}))
        result = await _async_b2b_transport(raw).request(
            "GET", _URL, response_model=SampleModel
        )
        assert result.name == "async"
        assert result.value == 3

    def test_absolute_url_passthrough(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        _b2b_transport(raw).request("GET", _ABSOLUTE_URL, response_model=SampleModel)
        verify(raw).request(
            "GET", _ABSOLUTE_URL, headers=_EXPECTED_B2B_HEADERS, json=None, params=None
        )

    @pytest.mark.asyncio()
    async def test_async_absolute_url_passthrough(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        await _async_b2b_transport(raw).request(
            "GET", _ABSOLUTE_URL, response_model=SampleModel
        )
        verify(raw).request(
            "GET", _ABSOLUTE_URL, headers=_EXPECTED_B2B_HEADERS, json=None, params=None
        )


# ── request_list() ────────────────────────────────────────────────────────────


class TestRequestList:
    def test_returns_list_of_models(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        data = [{"name": "a", "value": 1}, {"name": "b", "value": 2}]
        when(raw).request(...).thenReturn(
            httpx.Response(200, json=data, request=httpx.Request("GET", _URL))
        )
        result = _b2b_transport(raw).request_list(
            "GET", _URL, response_model=SampleModel
        )
        assert len(result) == 2
        assert result[0].name == "a"

    @pytest.mark.asyncio()
    async def test_async_returns_list_of_models(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        data = [{"name": "x", "value": 9}]
        when(raw).request(...).thenReturn(
            httpx.Response(200, json=data, request=httpx.Request("GET", _URL))
        )
        result = await _async_b2b_transport(raw).request_list(
            "GET", _URL, response_model=SampleModel
        )
        assert len(result) == 1
        assert result[0].name == "x"


# ── request_void() ────────────────────────────────────────────────────────────


class TestRequestVoid:
    def test_succeeds_on_2xx(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(
            httpx.Response(204, request=httpx.Request("DELETE", _URL))
        )
        _b2b_transport(raw).request_void("DELETE", _URL)
        verify(raw).request(
            "DELETE", _URL, headers=_EXPECTED_B2B_HEADERS, json=None, params=None
        )

    def test_raises_on_error(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(404))
        with pytest.raises(NotFoundError):
            _b2b_transport(raw).request_void("DELETE", _URL)

    @pytest.mark.asyncio()
    async def test_async_succeeds_on_2xx(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            httpx.Response(204, request=httpx.Request("DELETE", _URL))
        )
        await _async_b2b_transport(raw).request_void("DELETE", _URL)

    @pytest.mark.asyncio()
    async def test_async_raises_on_error(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(401))
        with pytest.raises(AuthenticationError):
            await _async_b2b_transport(raw).request_void("DELETE", _URL)

    def test_void_retries_get_on_server_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(
            _make_error(503),
            httpx.Response(204, request=httpx.Request("GET", _URL)),
        )
        policy = _no_delay_policy(2)
        with caplog.at_level(logging.WARNING):
            _b2b_transport(raw, retry=policy).request_void("GET", _URL)
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)

    @pytest.mark.asyncio()
    async def test_async_void_retries_get_on_server_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            _make_error(503),
            httpx.Response(204, request=httpx.Request("GET", _URL)),
        )
        policy = _no_delay_policy(2)
        with caplog.at_level(logging.WARNING):
            await _async_b2b_transport(raw, retry=policy).request_void("GET", _URL)
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)


# ── Error mapping ─────────────────────────────────────────────────────────────


class TestErrorMapping:
    @pytest.mark.parametrize(("status_code", "exc_class"), _ERROR_CASES)
    def test_raises_correct_exception(
        self, status_code: int, exc_class: type[Exception]
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(status_code))
        with pytest.raises(exc_class):
            # Use POST to bypass retry logic
            _b2b_transport(raw).request("POST", _URL, response_model=SampleModel)

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(("status_code", "exc_class"), _ERROR_CASES)
    async def test_async_raises_correct_exception(
        self, status_code: int, exc_class: type[Exception]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(status_code))
        with pytest.raises(exc_class):
            # Use POST to bypass retry logic
            await _async_b2b_transport(raw).request(
                "POST", _URL, response_model=SampleModel
            )


# ── Retry — safe methods ───────────────────────────────────────────────────────


class TestRetrySafeMethods:
    def test_retries_get_on_server_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(
            _make_error(500),
            _make_error(500),
            _make_sync_ok(),
        )
        policy = _no_delay_policy(3)
        with caplog.at_level(logging.WARNING):
            result = _b2b_transport(raw, retry=policy).request(
                "GET", _URL, response_model=SampleModel
            )
        assert result.name == "test"
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)

    def test_exhausts_retries_and_raises(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(2)
        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError):
                _b2b_transport(raw, retry=policy).request(
                    "GET", _URL, response_model=SampleModel
                )
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)

    def test_retry_only_for_safe_methods(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(3)
        with pytest.raises(ServerError):
            _b2b_transport(raw, retry=policy).request(
                "POST", _URL, response_model=SampleModel
            )

    def test_safe_methods_set_is_correct(self) -> None:
        assert _SAFE_METHODS == frozenset({"GET", "HEAD", "OPTIONS"})

    @pytest.mark.asyncio()
    async def test_async_retries_get_on_connect_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        call_count = [0]
        ok = _make_sync_ok()

        async def fake_request(*args, **kwargs):  # noqa: WPS110
            call_count[0] += 1
            if call_count[0] < 3:
                raise httpx.ConnectError("connect failed")
            return ok

        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenAnswer(fake_request)
        policy = _no_delay_policy(3)
        with caplog.at_level(logging.WARNING):
            result = await _async_b2b_transport(raw, retry=policy).request(
                "GET", _URL, response_model=SampleModel
            )
        assert result.name == "test"
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)

    @pytest.mark.asyncio()
    async def test_async_post_does_not_retry(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(3)
        with pytest.raises(ServerError):
            await _async_b2b_transport(raw, retry=policy).request(
                "POST", _URL, response_model=SampleModel
            )

    def test_retry_uses_backoff_delay(self, caplog: pytest.LogCaptureFixture) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(500), _make_sync_ok())
        policy = RetryPolicy(max_retries=2, base_delay=1.0, max_delay=60.0)
        slept: list[float] = []
        when(time).sleep(...).thenAnswer(lambda d: slept.append(d))
        with caplog.at_level(logging.WARNING):
            _b2b_transport(raw, retry=policy).request(
                "GET", _URL, response_model=SampleModel
            )
        assert len(slept) == 1
        assert slept[0] == 1
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)

    def test_retry_exhausted_error_has_cause(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(1)
        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                _b2b_transport(raw, retry=policy).request(
                    "GET", _URL, response_model=SampleModel
                )
        assert isinstance(exc_info.value.__cause__, ServerError)
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)

    @pytest.mark.asyncio()
    async def test_async_retry_exhausted_error_has_cause(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(1)
        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await _async_b2b_transport(raw, retry=policy).request(
                    "GET", _URL, response_model=SampleModel
                )
        assert isinstance(exc_info.value.__cause__, ServerError)
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)

    @pytest.mark.asyncio()
    async def test_async_retry_uses_backoff_delay(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            _make_error(500),
            _make_sync_ok(),
        )
        policy = RetryPolicy(max_retries=2, base_delay=1.0, max_delay=60.0)
        slept: list[float] = []

        async def mock_sleep(delay: float) -> None:
            slept.append(delay)

        when(asyncio).sleep(...).thenAnswer(mock_sleep)
        with caplog.at_level(logging.WARNING):
            await _async_b2b_transport(raw, retry=policy).request(
                "GET", _URL, response_model=SampleModel
            )
        assert len(slept) == 1
        assert slept[0] == 1
        assert all(_RETRY_LINE.match(line) for line in _retry_warnings(caplog))
        assert _retry_warnings(caplog)


# ── Retry logging — locked WARNING format (issue #302) ─────────────────────────


class TestRetryWarningLogging:
    def test_each_retry_attempt_emits_one_locked_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(
            _make_error(500),
            _make_error(500),
            _make_sync_ok(),
        )
        policy = _no_delay_policy(3)
        with caplog.at_level(logging.WARNING):
            _b2b_transport(raw, retry=policy).request(
                "GET", _URL, response_model=SampleModel
            )
        warnings = _retry_warnings(caplog)
        assert len(warnings) == 2
        assert warnings == [
            "retry 1/3 after 0 ms (ServerError)",
            "retry 2/3 after 0 ms (ServerError)",
        ]

    @pytest.mark.asyncio()
    async def test_async_each_retry_attempt_emits_one_locked_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            _make_error(500),
            _make_error(500),
            _make_sync_ok(),
        )
        policy = _no_delay_policy(3)
        with caplog.at_level(logging.WARNING):
            await _async_b2b_transport(raw, retry=policy).request(
                "GET", _URL, response_model=SampleModel
            )
        warnings = _retry_warnings(caplog)
        assert len(warnings) == 2
        assert warnings == [
            "retry 1/3 after 0 ms (ServerError)",
            "retry 2/3 after 0 ms (ServerError)",
        ]

    def test_retry_attempt_warning_uses_integer_milliseconds(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(500), _make_sync_ok())
        policy = RetryPolicy(max_retries=2, base_delay=1.5, max_delay=60.0)
        when(time).sleep(...).thenReturn(None)
        with caplog.at_level(logging.WARNING):
            _b2b_transport(raw, retry=policy).request(
                "GET", _URL, response_model=SampleModel
            )
        assert _retry_warnings(caplog) == ["retry 1/2 after 1500 ms (ServerError)"]

    def test_give_up_emits_one_retry_exhausted_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(2)
        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError):
                _b2b_transport(raw, retry=policy).request(
                    "GET", _URL, response_model=SampleModel
                )
        exhausted = _exhausted_warnings(caplog)
        assert len(exhausted) == 1
        assert exhausted[0].startswith("retry exhausted")
        assert "GET" in exhausted[0]
        assert _URL in exhausted[0]

    @pytest.mark.asyncio()
    async def test_async_give_up_emits_one_retry_exhausted_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(2)
        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError):
                await _async_b2b_transport(raw, retry=policy).request(
                    "GET", _URL, response_model=SampleModel
                )
        exhausted = _exhausted_warnings(caplog)
        assert len(exhausted) == 1
        assert exhausted[0].startswith("retry exhausted")
        assert "GET" in exhausted[0]
        assert _URL in exhausted[0]

    def test_retry_warnings_surface_at_default_root_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(1)
        with caplog.at_level(logging.WARNING, logger=""):
            with pytest.raises(RetryExhaustedError):
                _b2b_transport(raw, retry=policy).request(
                    "GET", _URL, response_model=SampleModel
                )
        assert _retry_warnings(caplog)
        assert _exhausted_warnings(caplog)

    @pytest.mark.asyncio()
    async def test_async_retry_warnings_surface_at_default_root_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(500))
        policy = _no_delay_policy(1)
        with caplog.at_level(logging.WARNING, logger=""):
            with pytest.raises(RetryExhaustedError):
                await _async_b2b_transport(raw, retry=policy).request(
                    "GET", _URL, response_model=SampleModel
                )
        assert _retry_warnings(caplog)
        assert _exhausted_warnings(caplog)
