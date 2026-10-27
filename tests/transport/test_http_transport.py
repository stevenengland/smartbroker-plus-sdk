"""Tests for HttpTransport and AsyncHttpTransport."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import asyncio
import logging
import re
import time
from collections.abc import Callable, MutableMapping
from typing import Any, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import (
    AuthenticationError,
    AuthorizationError,
    NetworkError,
    NotFoundError,
    ResponseParseError,
    RetryExhaustedError,
    ServerError,
    SmartbrokerApiError,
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
    _LOG_RESPONSE,
    _SAFE_METHODS,
)
from smartbroker_plus_sdk._transport._retry import RetryPolicy
from tests.transport.conftest import SampleModel

_API_KEY = "test-api-key"
_BEARER = "test-bearer-token"
_URL = "/api/v1/test"
_ABSOLUTE_URL = "https://other.host/v1/resource"
_PORTFOLIO_ID = "8904485001"
_ACCOUNT_NUMBER = "DE0001234567"  # pragma: allowlist secret
_IDENTIFIED_URL = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO_ID}/account/{_ACCOUNT_NUMBER}/positions"
)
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


# Fake-clock costs, chosen far apart so a duration names its source.
_AUTH_COST_SECONDS = 5.0
_ROUND_TRIP_SECONDS = 0.25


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


# An entry-point call, applied to either transport flavour. The sync
# call returns its result and the async one an awaitable, which is the
# only difference between the two — so one table drives both.
_EntryPointCall = Callable[[Any], Any]

_CONNECT_FAILED = httpx.ConnectError("connect failed")
_READ_TIMED_OUT = httpx.ReadTimeout("read timed out")

# Client failures that a replay cannot fix: the request the SDK built,
# or the base URL it was given, is wrong. Retrying one only delays the
# report and buries the cause under a retry-exhaustion message.
_DETERMINISTIC_FAILURES = [
    pytest.param(httpx.UnsupportedProtocol("unsupported"), id="unsupported-protocol"),
    pytest.param(httpx.LocalProtocolError("bad request"), id="local-protocol"),
    pytest.param(httpx.TooManyRedirects("redirect loop"), id="too-many-redirects"),
    pytest.param(httpx.DecodingError("bad encoding"), id="decoding"),
]


# httpx.HTTPError is not the base of everything httpx raises: these
# descend from Exception and RuntimeError instead, so the dispatch
# boundary has to name them.
_NON_HTTPERROR_FAILURES = [
    pytest.param(httpx.InvalidURL("malformed base url"), id="invalid-url"),
    pytest.param(httpx.CookieConflict("duplicate cookie"), id="cookie-conflict"),
    pytest.param(httpx.StreamConsumed(), id="stream-consumed"),
]


def _token_source_offline() -> str:
    """Stand in for a bearer refresh that cannot reach the token endpoint."""
    raise _CONNECT_FAILED


async def _async_token_source_offline() -> str:
    """Stand in for a bearer refresh that cannot reach the token endpoint."""
    raise _CONNECT_FAILED


_TRANSIENT_FAILURES = [
    pytest.param(_CONNECT_FAILED, id="connect"),
    pytest.param(_READ_TIMED_OUT, id="read-timeout"),
    pytest.param(httpx.ConnectTimeout("connect timed out"), id="connect-timeout"),
]

# Entry points that reach the network without passing through the retry
# wrapper: the non-safe methods, plus request_raw on any method.
_UNRETRIED_CASES = [
    pytest.param(
        lambda transport: transport.request("POST", _URL, response_model=SampleModel),
        _CONNECT_FAILED,
        id="request-post-connect",
    ),
    pytest.param(
        lambda transport: transport.request_list(
            "POST", _URL, response_model=SampleModel
        ),
        _READ_TIMED_OUT,
        id="request_list-post-timeout",
    ),
    pytest.param(
        lambda transport: transport.request_void("DELETE", _URL),
        _CONNECT_FAILED,
        id="request_void-delete-connect",
    ),
    pytest.param(
        lambda transport: transport.request_raw("POST", _URL),
        _CONNECT_FAILED,
        id="request_raw-post-connect",
    ),
    pytest.param(
        lambda transport: transport.request_raw("GET", _URL),
        _READ_TIMED_OUT,
        id="request_raw-get-timeout",
    ),
]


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


# ── Transport failure translation ─────────────────────────────────────────────


class TestTransportFailureTranslation:
    """Failures that never produced a response leave as ``NetworkError``.

    Every entry point below skips the retry wrapper — the non-safe
    methods because they are deliberately not retried, ``request_raw``
    because it never retries at all. Before the dispatch boundary
    translated, each of these handed the caller a raw ``httpx``
    exception.
    """

    @pytest.mark.parametrize(("call", "raised"), _UNRETRIED_CASES)
    def test_leaves_as_network_error(
        self, call: _EntryPointCall, raised: httpx.HTTPError
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(raised)

        with pytest.raises(NetworkError) as exc_info:
            call(_b2b_transport(raw))

        assert exc_info.value.__cause__ is raised

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(("call", "raised"), _UNRETRIED_CASES)
    async def test_async_leaves_as_network_error(
        self, call: _EntryPointCall, raised: httpx.HTTPError
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(raised)

        with pytest.raises(NetworkError) as exc_info:
            await call(_async_b2b_transport(raw))

        assert exc_info.value.__cause__ is raised

    @pytest.mark.parametrize("raised", _NON_HTTPERROR_FAILURES)
    def test_translates_a_failure_outside_the_httperror_tree(
        self, raised: Exception
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(raised)

        with pytest.raises(NetworkError) as exc_info:
            _b2b_transport(raw).request_raw("POST", _URL)

        assert exc_info.value.__cause__ is raised

    @pytest.mark.asyncio()
    @pytest.mark.parametrize("raised", _NON_HTTPERROR_FAILURES)
    async def test_async_translates_a_failure_outside_the_httperror_tree(
        self, raised: Exception
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(raised)

        with pytest.raises(NetworkError) as exc_info:
            await _async_b2b_transport(raw).request_raw("POST", _URL)

        assert exc_info.value.__cause__ is raised

    def test_an_unparseable_path_does_not_replace_the_failure(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_CONNECT_FAILED)

        with pytest.raises(NetworkError) as exc_info:
            _b2b_transport(raw).request_raw("POST", "http://[::1")

        assert exc_info.value.__cause__ is _CONNECT_FAILED

    def test_translates_a_failure_raised_while_applying_auth(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))

        with pytest.raises(NetworkError) as exc_info:
            HttpTransport(
                client=raw, auth=BearerOnlyPolicy(_token_source_offline)
            ).request("POST", _URL, response_model=SampleModel)

        assert exc_info.value.__cause__ is _CONNECT_FAILED
        verify(raw, times=0).request(...)

    @pytest.mark.asyncio()
    async def test_async_translates_a_failure_raised_while_applying_auth(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))

        with pytest.raises(NetworkError) as exc_info:
            await AsyncHttpTransport(
                client=raw, auth=AsyncBearerOnlyPolicy(_async_token_source_offline)
            ).request("POST", _URL, response_model=SampleModel)

        assert exc_info.value.__cause__ is _CONNECT_FAILED
        verify(raw, times=0).request(...)

    def test_message_redacts_identifier_segments(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_CONNECT_FAILED)

        with pytest.raises(NetworkError) as exc_info:
            _b2b_transport(raw).request_raw("POST", _IDENTIFIED_URL)

        message = str(exc_info.value)
        assert _PORTFOLIO_ID not in message
        assert _ACCOUNT_NUMBER not in message
        assert "/b2b/api/v1/portfolios/{id}/account/{id}/positions" in message

    @pytest.mark.asyncio()
    async def test_async_message_redacts_identifier_segments(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(_CONNECT_FAILED)

        with pytest.raises(NetworkError) as exc_info:
            await _async_b2b_transport(raw).request_raw("POST", _IDENTIFIED_URL)

        message = str(exc_info.value)
        assert _PORTFOLIO_ID not in message
        assert _ACCOUNT_NUMBER not in message

    def test_non_safe_method_is_still_not_retried(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(httpx.ConnectError("connect failed"))

        with pytest.raises(NetworkError):
            _b2b_transport(raw, retry=_no_delay_policy(3)).request(
                "POST", _URL, response_model=SampleModel
            )

        verify(raw, times=1).request(...)

    @pytest.mark.asyncio()
    async def test_async_non_safe_method_is_still_not_retried(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(httpx.ConnectError("connect failed"))

        with pytest.raises(NetworkError):
            await _async_b2b_transport(raw, retry=_no_delay_policy(3)).request(
                "POST", _URL, response_model=SampleModel
            )

        verify(raw, times=1).request(...)

    @pytest.mark.parametrize("raised", _DETERMINISTIC_FAILURES)
    def test_safe_method_does_not_retry_a_deterministic_failure(
        self, raised: httpx.HTTPError
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(raised)

        with pytest.raises(NetworkError):
            _b2b_transport(raw, retry=_no_delay_policy(2)).request(
                "GET", _URL, response_model=SampleModel
            )

        verify(raw, times=1).request(...)

    @pytest.mark.asyncio()
    @pytest.mark.parametrize("raised", _DETERMINISTIC_FAILURES)
    async def test_async_safe_method_does_not_retry_a_deterministic_failure(
        self, raised: httpx.HTTPError
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(raised)

        with pytest.raises(NetworkError):
            await _async_b2b_transport(raw, retry=_no_delay_policy(2)).request(
                "GET", _URL, response_model=SampleModel
            )

        verify(raw, times=1).request(...)

    @pytest.mark.parametrize("raised", _TRANSIENT_FAILURES)
    def test_safe_method_retries_a_transient_failure(
        self, raised: httpx.HTTPError, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(raised)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError):
                _b2b_transport(raw, retry=_no_delay_policy(2)).request(
                    "GET", _URL, response_model=SampleModel
                )

        verify(raw, times=3).request(...)
        assert len(_retry_warnings(caplog)) == 2
        assert _exhausted_warnings(caplog)

    def test_safe_method_still_retries_and_exhausts(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(httpx.ConnectError("connect failed"))

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                _b2b_transport(raw, retry=_no_delay_policy(2)).request(
                    "GET", _URL, response_model=SampleModel
                )

        assert isinstance(exc_info.value.__cause__, NetworkError)
        verify(raw, times=3).request(...)
        assert len(_retry_warnings(caplog)) == 2
        assert _exhausted_warnings(caplog)

    @pytest.mark.asyncio()
    async def test_async_safe_method_still_retries_and_exhausts(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(httpx.ConnectError("connect failed"))

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await _async_b2b_transport(raw, retry=_no_delay_policy(2)).request(
                    "GET", _URL, response_model=SampleModel
                )

        assert isinstance(exc_info.value.__cause__, NetworkError)
        verify(raw, times=3).request(...)
        assert len(_retry_warnings(caplog)) == 2
        assert _exhausted_warnings(caplog)


# ── Client errors that carry a response ───────────────────────────────────────


def _status_error(status: int) -> httpx.HTTPStatusError:
    response = _make_error(status)
    return httpx.HTTPStatusError(
        f"{status} raised by hook",
        request=response.request,
        response=response,
    )


def _unread_status_error(status: int) -> httpx.HTTPStatusError:
    """Build the error in the state httpx actually hands over.

    A response hook runs before the body is read, and httpx closes the
    response on its way out of the failing hook. The body is therefore
    gone by the time the error is caught — reading it raises, and so
    does asking it for JSON.
    """
    request = httpx.Request("GET", _URL)
    response = httpx.Response(
        status,
        content=iter([b'{"status": %d, "title": "error"}' % status]),
        request=request,
    )
    response.close()
    return httpx.HTTPStatusError(
        f"{status} raised by hook",
        request=request,
        response=response,
    )


class TestResponseBearingClientError:
    """A caller-supplied client may raise an error that carries a response.

    ``httpx_client=`` is part of the public constructor, and a client
    configured with a ``raise_for_status`` response hook raises
    ``HTTPStatusError`` out of ``request`` — a sibling of the transport
    failures under ``httpx.HTTPError``, but one holding the very
    response the status mapping needs. It maps by status like any other
    error response instead of being flattened into a retryable
    ``NetworkError``.
    """

    @pytest.mark.parametrize(("status", "expected"), _ERROR_CASES)
    def test_maps_by_status(self, status: int, expected: type[Exception]) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_status_error(status))

        with pytest.raises(expected):
            _b2b_transport(raw, retry=_no_delay_policy(0)).request(
                "POST", _URL, response_model=SampleModel
            )

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(("status", "expected"), _ERROR_CASES)
    async def test_async_maps_by_status(
        self, status: int, expected: type[Exception]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(_status_error(status))

        with pytest.raises(expected):
            await _async_b2b_transport(raw, retry=_no_delay_policy(0)).request(
                "POST", _URL, response_model=SampleModel
            )

    def test_safe_method_does_not_retry_a_client_error(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_status_error(404))

        with pytest.raises(NotFoundError):
            _b2b_transport(raw, retry=_no_delay_policy(2)).request(
                "GET", _URL, response_model=SampleModel
            )

        verify(raw, times=1).request(...)

    @pytest.mark.asyncio()
    async def test_async_safe_method_does_not_retry_a_client_error(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(_status_error(404))

        with pytest.raises(NotFoundError):
            await _async_b2b_transport(raw, retry=_no_delay_policy(2)).request(
                "GET", _URL, response_model=SampleModel
            )

        verify(raw, times=1).request(...)

    def test_safe_method_still_retries_a_server_error(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_status_error(500))

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                _b2b_transport(raw, retry=_no_delay_policy(2)).request(
                    "GET", _URL, response_model=SampleModel
                )

        assert isinstance(exc_info.value.__cause__, ServerError)
        verify(raw, times=3).request(...)
        assert len(_retry_warnings(caplog)) == 2
        assert _exhausted_warnings(caplog)

    @pytest.mark.parametrize(("status", "expected"), _ERROR_CASES)
    def test_maps_an_unread_response_by_status(
        self, status: int, expected: type[Exception]
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_unread_status_error(status))

        with pytest.raises(expected):
            _b2b_transport(raw, retry=_no_delay_policy(0)).request(
                "POST", _URL, response_model=SampleModel
            )

    @pytest.mark.asyncio()
    async def test_async_maps_an_unread_response_by_status(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenRaise(_unread_status_error(404))

        with pytest.raises(NotFoundError):
            await _async_b2b_transport(raw, retry=_no_delay_policy(0)).request(
                "POST", _URL, response_model=SampleModel
            )

    def test_unread_response_carries_no_problem_detail(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_unread_status_error(404))

        with pytest.raises(NotFoundError) as exc_info:
            _b2b_transport(raw).request_raw("GET", _URL)

        assert exc_info.value.problem_detail is None

    def test_request_raw_maps_by_status(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenRaise(_status_error(401))

        with pytest.raises(AuthenticationError):
            _b2b_transport(raw).request_raw("GET", _URL)


# ── Unusable success bodies ───────────────────────────────────────────────────


_NOT_JSON_BODY = "<html><body>502 Bad Gateway</body></html>"
_WRONG_SHAPE_BODY = '{"name": "test", "value": "not-a-number"}'
_WRONG_SHAPE_ENTRY = '["not-an-object"]'


def _make_body(body: str) -> httpx.Response:
    return httpx.Response(200, text=body, request=httpx.Request("GET", _URL))


class TestUnusableSuccessBody:
    """A 200 carrying a body the SDK cannot use leaves as ``ResponseParseError``.

    Two distinct shapes reach here: a body that is not JSON at all — a
    proxy error page standing in for the API's answer — and a body that
    is valid JSON but does not satisfy the model. Both used to surface
    as the parser's own exception type.
    """

    @pytest.mark.parametrize(
        "body",
        [_NOT_JSON_BODY, _WRONG_SHAPE_BODY],
        ids=["not-json", "wrong-shape"],
    )
    def test_single_model_body_leaves_as_parse_error(self, body: str) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_body(body))

        with pytest.raises(ResponseParseError) as exc_info:
            _b2b_transport(raw).request("POST", _URL, response_model=SampleModel)

        assert exc_info.value.status_code == 200
        assert exc_info.value.__cause__ is not None

    @pytest.mark.parametrize(
        "body",
        [_NOT_JSON_BODY, _WRONG_SHAPE_ENTRY],
        ids=["not-json", "wrong-shape"],
    )
    def test_list_body_leaves_as_parse_error(self, body: str) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_body(body))

        with pytest.raises(ResponseParseError) as exc_info:
            _b2b_transport(raw).request_list("POST", _URL, response_model=SampleModel)

        assert exc_info.value.status_code == 200
        assert exc_info.value.__cause__ is not None

    def test_object_body_is_rejected_where_a_list_is_expected(self) -> None:
        """A JSON object iterates as its keys, which silently yielded ``[]``."""
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_body("{}"))

        with pytest.raises(ResponseParseError) as exc_info:
            _b2b_transport(raw).request_list("POST", _URL, response_model=SampleModel)

        assert exc_info.value.status_code == 200

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        "body",
        [_NOT_JSON_BODY, _WRONG_SHAPE_BODY],
        ids=["not-json", "wrong-shape"],
    )
    async def test_async_single_model_body_leaves_as_parse_error(
        self, body: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_body(body))

        with pytest.raises(ResponseParseError) as exc_info:
            await _async_b2b_transport(raw).request(
                "POST", _URL, response_model=SampleModel
            )

        assert exc_info.value.status_code == 200
        assert exc_info.value.__cause__ is not None

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        "body",
        [_NOT_JSON_BODY, _WRONG_SHAPE_ENTRY],
        ids=["not-json", "wrong-shape"],
    )
    async def test_async_list_body_leaves_as_parse_error(self, body: str) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_body(body))

        with pytest.raises(ResponseParseError) as exc_info:
            await _async_b2b_transport(raw).request_list(
                "POST", _URL, response_model=SampleModel
            )

        assert exc_info.value.status_code == 200
        assert exc_info.value.__cause__ is not None

    @pytest.mark.asyncio()
    async def test_async_object_body_is_rejected_where_a_list_is_expected(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_body("{}"))

        with pytest.raises(ResponseParseError) as exc_info:
            await _async_b2b_transport(raw).request_list(
                "POST", _URL, response_model=SampleModel
            )

        assert exc_info.value.status_code == 200

    def test_parse_failure_is_not_retried_into_exhaustion(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_body(_NOT_JSON_BODY))

        with pytest.raises(ResponseParseError):
            _b2b_transport(raw, retry=_no_delay_policy(3)).request(
                "GET", _URL, response_model=SampleModel
            )

        verify(raw, times=1).request(...)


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


class TestPathsThatAreNeverRetried:
    """What ends a request without spending the retry budget keeps its shape.

    A non-safe method raises the response's own error on the first
    attempt, and a transport failure a replay cannot fix is raised as
    itself on whichever attempt meets it. Neither is wrapped in
    ``RetryExhaustedError``.
    """

    def test_non_safe_method_raises_its_server_error_with_the_status(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(503))

        with pytest.raises(ServerError) as exc_info:
            _b2b_transport(raw, retry=_no_delay_policy(3)).request(
                "POST", _URL, response_model=SampleModel
            )

        assert exc_info.value.status_code == 503
        verify(raw, times=1).request(...)

    @pytest.mark.asyncio()
    async def test_async_non_safe_method_raises_its_server_error_with_the_status(
        self,
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(503))

        with pytest.raises(ServerError) as exc_info:
            await _async_b2b_transport(raw, retry=_no_delay_policy(3)).request(
                "POST", _URL, response_model=SampleModel
            )

        assert exc_info.value.status_code == 503
        verify(raw, times=1).request(...)

    def test_deterministic_failure_on_the_final_attempt_is_raised_unwrapped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        unsupported = httpx.UnsupportedProtocol("unsupported protocol")
        when(raw).request(...).thenRaise(
            httpx.ConnectError("connect failed")
        ).thenRaise(unsupported)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(NetworkError) as exc_info:
                _b2b_transport(raw, retry=_no_delay_policy(1)).request(
                    "GET", _URL, response_model=SampleModel
                )

        assert exc_info.value.retryable is False
        assert exc_info.value.__cause__ is unsupported
        verify(raw, times=2).request(...)

    @pytest.mark.asyncio()
    async def test_async_deterministic_failure_on_the_final_attempt_is_raised_unwrapped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        unsupported = httpx.UnsupportedProtocol("unsupported protocol")
        when(raw).request(...).thenRaise(
            httpx.ConnectError("connect failed")
        ).thenRaise(unsupported)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(NetworkError) as exc_info:
                await _async_b2b_transport(raw, retry=_no_delay_policy(1)).request(
                    "GET", _URL, response_model=SampleModel
                )

        assert exc_info.value.retryable is False
        assert exc_info.value.__cause__ is unsupported
        verify(raw, times=2).request(...)


class TestSuccessOnTheLastPermittedAttempt:
    """A request that recovers on its final attempt returns its result.

    With two retries there are three attempts. Two fail, the third
    succeeds: the result comes back, after one pause per retry.
    """

    def test_result_of_the_final_attempt_is_returned(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(
            _make_error(500), _make_error(502), _make_sync_ok()
        )
        pauses: list[float] = []
        when(time).sleep(...).thenAnswer(lambda delay: pauses.append(delay))

        with caplog.at_level(logging.WARNING):
            result = _b2b_transport(raw, retry=_no_delay_policy(2)).request(
                "GET", _URL, response_model=SampleModel
            )

        assert result.name == "test"
        verify(raw, times=3).request(...)
        assert len(pauses) == 2

    @pytest.mark.asyncio()
    async def test_async_result_of_the_final_attempt_is_returned(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            _make_error(500), _make_error(502), _make_sync_ok()
        )
        pauses: list[float] = []

        async def record_pause(delay: float) -> None:
            pauses.append(delay)

        when(asyncio).sleep(...).thenAnswer(record_pause)

        with caplog.at_level(logging.WARNING):
            result = await _async_b2b_transport(raw, retry=_no_delay_policy(2)).request(
                "GET", _URL, response_model=SampleModel
            )

        assert result.name == "test"
        verify(raw, times=3).request(...)
        assert len(pauses) == 2


# How every attempt of a doomed safe request ends. mockito stubs the sync
# and the async client the same way, so one table drives both transports.
_StubAttempts = Callable[[Any], None]


def _ends_on_a_503(raw: Any) -> None:
    when(raw).request(...).thenReturn(_make_error(503))


def _never_answers(raw: Any) -> None:
    when(raw).request(...).thenRaise(httpx.ConnectError("connect failed"))


def _faults_then_times_out(raw: Any) -> None:
    when(raw).request(...).thenReturn(_make_error(503)).thenRaise(
        httpx.ReadTimeout("read timed out")
    )


def _times_out_then_faults(raw: Any) -> None:
    when(raw).request(...).thenRaise(
        httpx.ReadTimeout("read timed out"), httpx.ReadTimeout("read timed out")
    ).thenReturn(_make_error(503))


def _faults_with_rising_statuses(raw: Any) -> None:
    when(raw).request(...).thenReturn(
        _make_error(500), _make_error(502), _make_error(503)
    )


# (how the attempts end, retries allowed, class and status of the final error)
_FINAL_ATTEMPT_CASES = [
    pytest.param(_ends_on_a_503, 2, ServerError, 503, id="5xx"),
    pytest.param(_never_answers, 2, NetworkError, None, id="transport-failure"),
    pytest.param(_faults_then_times_out, 2, NetworkError, None, id="5xx-then-timeouts"),
    pytest.param(_times_out_then_faults, 2, ServerError, 503, id="timeouts-then-5xx"),
    pytest.param(_faults_with_rising_statuses, 2, ServerError, 503, id="500-502-503"),
    pytest.param(_ends_on_a_503, 0, ServerError, 503, id="zero-retries"),
]


class TestExhaustionExposesTheFinalAttempt:
    """``last_error`` is the final attempt's error and the exception's cause.

    Earlier attempts leave no trace: a run that met a ``5xx`` and then
    only timeouts reports the timeout, and a run of ``500``, ``502``,
    ``503`` reports the ``503``. Every run makes one attempt more than
    it has retries and pauses once per retry — so none at all when no
    retry is allowed.
    """

    @pytest.mark.parametrize(
        ("stub_attempts", "max_retries", "final_class", "final_status"),
        _FINAL_ATTEMPT_CASES,
    )
    def test_last_error_is_the_final_attempts_error(
        self,
        caplog: pytest.LogCaptureFixture,
        stub_attempts: _StubAttempts,
        max_retries: int,
        final_class: type[SmartbrokerApiError],
        final_status: int | None,
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        stub_attempts(raw)
        pauses: list[float] = []
        when(time).sleep(...).thenAnswer(lambda delay: pauses.append(delay))

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                _b2b_transport(raw, retry=_no_delay_policy(max_retries)).request(
                    "GET", _URL, response_model=SampleModel
                )

        final = exc_info.value.last_error
        assert isinstance(final, final_class)
        assert final.status_code == final_status
        assert final is exc_info.value.__cause__
        assert str(exc_info.value) == f"All {max_retries} retries exhausted"
        verify(raw, times=max_retries + 1).request(...)
        assert len(pauses) == max_retries

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        ("stub_attempts", "max_retries", "final_class", "final_status"),
        _FINAL_ATTEMPT_CASES,
    )
    async def test_async_last_error_is_the_final_attempts_error(
        self,
        caplog: pytest.LogCaptureFixture,
        stub_attempts: _StubAttempts,
        max_retries: int,
        final_class: type[SmartbrokerApiError],
        final_status: int | None,
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        stub_attempts(raw)
        pauses: list[float] = []

        async def record_pause(delay: float) -> None:
            pauses.append(delay)

        when(asyncio).sleep(...).thenAnswer(record_pause)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await _async_b2b_transport(
                    raw, retry=_no_delay_policy(max_retries)
                ).request("GET", _URL, response_model=SampleModel)

        final = exc_info.value.last_error
        assert isinstance(final, final_class)
        assert final.status_code == final_status
        assert final is exc_info.value.__cause__
        assert str(exc_info.value) == f"All {max_retries} retries exhausted"
        verify(raw, times=max_retries + 1).request(...)
        assert len(pauses) == max_retries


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


class _FakeClock:
    """A ``perf_counter`` stand-in that advances only when told to."""

    def __init__(self) -> None:
        self.seconds: float = 0

    def read(self) -> float:
        return self.seconds

    def advance(self, seconds: float) -> None:
        self.seconds += seconds


class _CostlyAuth:
    """An auth policy whose bearer resolution costs time, as a refresh does."""

    def __init__(self, clock: _FakeClock) -> None:
        self._clock = clock

    def apply(self, headers: MutableMapping[str, str]) -> None:
        self._clock.advance(_AUTH_COST_SECONDS)
        headers["Authorization"] = f"Bearer {_BEARER}"


class _AsyncCostlyAuth:
    """Async twin of :class:`_CostlyAuth`."""

    def __init__(self, clock: _FakeClock) -> None:
        self._clock = clock

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        self._clock.advance(_AUTH_COST_SECONDS)
        headers["Authorization"] = f"Bearer {_BEARER}"


def _on_fake_clock() -> _FakeClock:
    clock = _FakeClock()
    when(time).perf_counter().thenAnswer(clock.read)
    return clock


def _response_log_ms(caplog: pytest.LogCaptureFixture) -> int:
    logged = [
        record
        for record in caplog.records
        if record.name == "smartbroker_plus_sdk._transport._http_transport"
        and record.msg == _LOG_RESPONSE
    ]
    assert len(logged) == 1
    return cast(int, cast(tuple[Any, ...], logged[0].args)[3])


class TestResponseTimingLog:
    """The response line reports the round trip, not the work before it.

    Resolving a bearer can reach the token endpoint, so folding it into
    the measurement would report a token refresh as the latency of the
    request that triggered it.
    """

    def test_excludes_bearer_resolution(self, caplog: pytest.LogCaptureFixture) -> None:
        clock = _on_fake_clock()
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_sync_ok())
        transport = HttpTransport(client=raw, auth=_CostlyAuth(clock))

        with caplog.at_level(logging.DEBUG):
            transport.request("GET", _URL, response_model=SampleModel)

        assert _response_log_ms(caplog) == 0

    @pytest.mark.asyncio()
    async def test_async_excludes_bearer_resolution(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        clock = _on_fake_clock()
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_sync_ok())
        transport = AsyncHttpTransport(client=raw, auth=_AsyncCostlyAuth(clock))

        with caplog.at_level(logging.DEBUG):
            await transport.request("GET", _URL, response_model=SampleModel)

        assert _response_log_ms(caplog) == 0

    def test_counts_the_round_trip_itself(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Guards the pair above against passing because nothing is measured."""
        clock = _on_fake_clock()
        raw = cast(httpx.Client, mock(httpx.Client))

        def _slow_request(*args: Any, **kwargs: Any) -> httpx.Response:
            clock.advance(_ROUND_TRIP_SECONDS)
            return _make_sync_ok()

        when(raw).request(...).thenAnswer(_slow_request)

        with caplog.at_level(logging.DEBUG):
            _bearer_transport(raw).request("GET", _URL, response_model=SampleModel)

        assert _response_log_ms(caplog) == round(_ROUND_TRIP_SECONDS * 1000)


def _get_one(transport: Any) -> Any:
    return transport.request("GET", _URL, response_model=SampleModel)


def _get_list(transport: Any) -> Any:
    return transport.request_list("GET", _URL, response_model=SampleModel)


def _get_void(transport: Any) -> Any:
    return transport.request_void("GET", _URL)


_SAFE_METHOD_CALLS = [
    pytest.param(_get_one, id="request"),
    pytest.param(_get_list, id="request_list"),
    pytest.param(_get_void, id="request_void"),
]


class TestAuthStepIsNotReplayed:
    """The retry loop replays the request it judged safe, never the auth step.

    Resolving auth can reach the token endpoint (a lazy bearer refresh).
    Replaying the attempt would replay that POST too, which nobody judged
    safe, so whatever the auth step raises propagates once.
    """

    @pytest.mark.parametrize("call", _SAFE_METHOD_CALLS)
    def test_auth_step_server_error_propagates_once(self, call: Any) -> None:
        auth_calls: list[int] = []

        def token_source() -> str:
            auth_calls.append(1)
            raise ServerError("HTTP 503", status_code=503)

        raw = cast(httpx.Client, mock(httpx.Client))
        transport = HttpTransport(
            client=raw,
            auth=BearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(3),
        )

        with pytest.raises(ServerError) as caught:
            call(transport)

        assert caught.value.status_code == 503
        assert len(auth_calls) == 1
        verify(raw, times=0).request(...)

    @pytest.mark.asyncio()
    @pytest.mark.parametrize("call", _SAFE_METHOD_CALLS)
    async def test_async_auth_step_server_error_propagates_once(
        self, call: Any
    ) -> None:
        auth_calls: list[int] = []

        async def token_source() -> str:
            auth_calls.append(1)
            raise ServerError("HTTP 503", status_code=503)

        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        transport = AsyncHttpTransport(
            client=raw,
            auth=AsyncBearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(3),
        )

        with pytest.raises(ServerError) as caught:
            await call(transport)

        assert caught.value.status_code == 503
        assert len(auth_calls) == 1
        verify(raw, times=0).request(...)

    def test_auth_step_timeout_propagates_once(self) -> None:
        auth_calls: list[int] = []

        def token_source() -> str:
            auth_calls.append(1)
            raise httpx.ReadTimeout("token endpoint timed out")

        raw = cast(httpx.Client, mock(httpx.Client))
        transport = HttpTransport(
            client=raw,
            auth=BearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(3),
        )

        with pytest.raises(NetworkError) as caught:
            transport.request("GET", _URL, response_model=SampleModel)

        assert caught.value.retryable is True
        assert isinstance(caught.value.__cause__, httpx.ReadTimeout)
        assert len(auth_calls) == 1
        verify(raw, times=0).request(...)

    @pytest.mark.asyncio()
    async def test_async_auth_step_timeout_propagates_once(self) -> None:
        auth_calls: list[int] = []

        async def token_source() -> str:
            auth_calls.append(1)
            raise httpx.ReadTimeout("token endpoint timed out")

        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        transport = AsyncHttpTransport(
            client=raw,
            auth=AsyncBearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(3),
        )

        with pytest.raises(NetworkError) as caught:
            await transport.request("GET", _URL, response_model=SampleModel)

        assert caught.value.retryable is True
        assert isinstance(caught.value.__cause__, httpx.ReadTimeout)
        assert len(auth_calls) == 1
        verify(raw, times=0).request(...)

    def test_request_failure_is_still_replayed_with_auth_per_attempt(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        auth_calls: list[int] = []
        bearers = iter(["tok-1", "tok-2", "tok-3"])

        def token_source() -> str:
            auth_calls.append(1)
            return next(bearers)

        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(503))
        transport = HttpTransport(
            client=raw,
            auth=BearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(2),
        )

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as caught:
                transport.request("GET", _URL, response_model=SampleModel)

        assert len(auth_calls) == 3
        verify(raw, times=3).request(...)
        for bearer in ("tok-1", "tok-2", "tok-3"):
            verify(raw, times=1).request(
                "GET",
                _URL,
                headers={"Authorization": f"Bearer {bearer}"},
                json=None,
                params=None,
            )
        assert isinstance(caught.value.last_error, ServerError)
        assert caught.value.last_error.status_code == 503

    @pytest.mark.asyncio()
    async def test_async_request_failure_is_still_replayed_with_auth_per_attempt(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        auth_calls: list[int] = []
        bearers = iter(["tok-1", "tok-2", "tok-3"])

        async def token_source() -> str:
            auth_calls.append(1)
            return next(bearers)

        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(503))
        transport = AsyncHttpTransport(
            client=raw,
            auth=AsyncBearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(2),
        )

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as caught:
                await transport.request("GET", _URL, response_model=SampleModel)

        assert len(auth_calls) == 3
        verify(raw, times=3).request(...)
        for bearer in ("tok-1", "tok-2", "tok-3"):
            verify(raw, times=1).request(
                "GET",
                _URL,
                headers={"Authorization": f"Bearer {bearer}"},
                json=None,
                params=None,
            )
        assert isinstance(caught.value.last_error, ServerError)
        assert caught.value.last_error.status_code == 503

    @pytest.mark.parametrize(
        "max_retries",
        [
            pytest.param(1, id="on-the-final-attempt"),
            pytest.param(3, id="inside-the-retry-loop"),
        ],
    )
    def test_auth_failure_after_a_failed_send_propagates_unwrapped(
        self, max_retries: int, caplog: pytest.LogCaptureFixture
    ) -> None:
        auth_calls: list[int] = []

        def token_source() -> str:
            auth_calls.append(1)
            if len(auth_calls) > 1:
                raise ServerError("HTTP 503", status_code=503)
            return "tok-1"

        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenReturn(_make_error(502))
        transport = HttpTransport(
            client=raw,
            auth=BearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(max_retries),
        )

        with caplog.at_level(logging.WARNING):
            with pytest.raises(ServerError) as caught:
                transport.request("GET", _URL, response_model=SampleModel)

        assert caught.value.status_code == 503
        assert len(auth_calls) == 2
        verify(raw, times=1).request(...)

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        "max_retries",
        [
            pytest.param(1, id="on-the-final-attempt"),
            pytest.param(3, id="inside-the-retry-loop"),
        ],
    )
    async def test_async_auth_failure_after_a_failed_send_propagates_unwrapped(
        self, max_retries: int, caplog: pytest.LogCaptureFixture
    ) -> None:
        auth_calls: list[int] = []

        async def token_source() -> str:
            auth_calls.append(1)
            if len(auth_calls) > 1:
                raise ServerError("HTTP 503", status_code=503)
            return "tok-1"

        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(_make_error(502))
        transport = AsyncHttpTransport(
            client=raw,
            auth=AsyncBearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(max_retries),
        )

        with caplog.at_level(logging.WARNING):
            with pytest.raises(ServerError) as caught:
                await transport.request("GET", _URL, response_model=SampleModel)

        assert caught.value.status_code == 503
        assert len(auth_calls) == 2
        verify(raw, times=1).request(...)

    def test_auth_failure_with_no_retries_propagates_unwrapped(self) -> None:
        def token_source() -> str:
            raise ServerError("HTTP 503", status_code=503)

        raw = cast(httpx.Client, mock(httpx.Client))
        transport = HttpTransport(
            client=raw,
            auth=BearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(0),
        )

        with pytest.raises(ServerError) as caught:
            transport.request("GET", _URL, response_model=SampleModel)

        assert caught.value.status_code == 503
        verify(raw, times=0).request(...)

    @pytest.mark.asyncio()
    async def test_async_auth_failure_with_no_retries_propagates_unwrapped(
        self,
    ) -> None:
        async def token_source() -> str:
            raise ServerError("HTTP 503", status_code=503)

        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        transport = AsyncHttpTransport(
            client=raw,
            auth=AsyncBearerOnlyPolicy(token_source),
            retry_policy=_no_delay_policy(0),
        )

        with pytest.raises(ServerError) as caught:
            await transport.request("GET", _URL, response_model=SampleModel)

        assert caught.value.status_code == 503
        verify(raw, times=0).request(...)
