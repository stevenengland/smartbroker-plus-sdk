"""The HTTP transport as a caller meets it: through the public clients.

Every request a resource makes passes the same transport: it carries the
bearer, maps an error response to the exception hierarchy, keeps ``httpx``
failures out of the public surface, and replays a failed GET under the
default policy — three retries, backing off 1, 2 and 4 seconds — while a POST
or a DELETE is never replayed. ``tests/transport/_wire.py`` maps each
transport entry point to the resource call that reaches it.
"""

import json
import logging
import re
from typing import Any, Optional

import httpx
import pydantic
import pytest

import tests.transport._wire as wire
from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    CalculationResponse,
    CustomerProfileAccountNumbers,
    Portfolio,
    ResponseParseError,
    RetryExhaustedError,
    SmartbrokerApiError,
    SmartbrokerClient,
)
from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NetworkError,
    NotFoundError,
    ServerError,
    ValidationError,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    TOKEN_URL,
    signed_in,
)
from tests._recorded_requests import (
    json_of,
)
from tests._wire_shapes import (
    account_numbers_json,
    calculation_json,
    portfolio_json,
    problem_body,
)
from tests.resources._stub_credentials import (
    BEARER,
)

_DEFAULT_RETRIES = 3
_DEFAULT_ATTEMPTS = _DEFAULT_RETRIES + 1
_DEFAULT_BACKOFF = [1.0, 2.0, 4.0]
_EXHAUSTED_MESSAGE = f"All {_DEFAULT_RETRIES} retries exhausted"

_ERROR_CASES = [
    pytest.param(400, ValidationError, id="400"),
    pytest.param(401, AuthenticationError, id="401"),
    pytest.param(403, AuthorizationError, id="403"),
    pytest.param(404, NotFoundError, id="404"),
    pytest.param(500, ServerError, id="500"),
]

_EVERY_ENTRY_POINT = [
    pytest.param(wire.get_one, id="get-one"),
    pytest.param(wire.get_list, id="get-list"),
    pytest.param(wire.get_void, id="get-void"),
    pytest.param(wire.post, id="post"),
    pytest.param(wire.delete, id="delete"),
]

_GET_ENTRY_POINTS = [
    pytest.param(wire.get_one, id="get-one"),
    pytest.param(wire.get_list, id="get-list"),
    pytest.param(wire.get_void, id="get-void"),
]

# Client failures that a replay cannot fix: the request the SDK built,
# or the base URL it was given, is wrong.
_DETERMINISTIC_FAILURES = [
    pytest.param(httpx.UnsupportedProtocol("unsupported"), id="unsupported-protocol"),
    pytest.param(httpx.LocalProtocolError("bad request"), id="local-protocol"),
    pytest.param(httpx.TooManyRedirects("redirect loop"), id="too-many-redirects"),
    pytest.param(httpx.DecodingError("bad encoding"), id="decoding"),
]

_TRANSIENT_FAILURES = [
    pytest.param(httpx.ConnectError("connect failed"), id="connect"),
    pytest.param(httpx.ReadTimeout("read timed out"), id="read-timeout"),
    pytest.param(httpx.ConnectTimeout("connect timed out"), id="connect-timeout"),
]

# httpx.HTTPError is not the base of everything httpx raises: these
# descend from Exception and RuntimeError instead, so the dispatch
# boundary has to name them.
_NON_HTTPERROR_FAILURES = [
    pytest.param(httpx.InvalidURL("malformed base url"), id="invalid-url"),
    pytest.param(httpx.CookieConflict("duplicate cookie"), id="cookie-conflict"),
    pytest.param(httpx.StreamConsumed(), id="stream-consumed"),
]

_RETRY_LINE = re.compile(r"^retry (\d+)/(\d+) after (\d+) ms \((\w+)\)$")
_EXHAUSTED_LINE = re.compile(r"^retry exhausted for (\w+) (\S+) after (\d+) attempts$")


def _transport_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelno == logging.WARNING and record.name == wire.TRANSPORT_LOGGER
    ]


def _retry_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [line for line in _transport_warnings(caplog) if _RETRY_LINE.match(line)]


def _exhausted_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [line for line in _transport_warnings(caplog) if _EXHAUSTED_LINE.match(line)]


_TOKEN_PATH = httpx.URL(TOKEN_URL).path


def _problem(status: int) -> dict[str, Any]:
    """Route keywords answering with a problem body of ``status``."""
    return {"status": status, "json": problem_body("test.problem", status)}


def _broker(call: wire.Call, **response: Any) -> FakeBroker:
    """A broker whose route for ``call`` answers as ``response`` states."""
    broker = FakeBroker()
    wire.answer(broker, call, **response)
    return broker


def _succeeding(call: wire.Call) -> FakeBroker:
    broker = FakeBroker()
    wire.answer_success(broker, call)
    return broker


def _in_turn(broker: FakeBroker, call: wire.Call, *responses: dict[str, Any]) -> None:
    """Answer successive requests to the call's endpoint with ``responses``."""
    for response in responses:
        wire.answer(broker, call, times=1, **response)


def _token_requests(broker: FakeBroker) -> list[httpx.Request]:
    return [request for request in broker.requests if broker.oauth.handles(request)]


# ── Auth header ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestBearerHeader:
    """Every request carries the bearer, and nothing else to authenticate it."""

    @pytest.mark.parametrize("call", _EVERY_ENTRY_POINT)
    async def test_every_entry_point_sends_the_bearer(
        self, flavour: str, call: wire.Call
    ) -> None:
        broker = _succeeding(call)
        await wire.drive(flavour, broker, call)

        assert len(broker.requests) == 1
        assert broker.requests[0].headers["Authorization"] == f"Bearer {BEARER}"


# ── Successful responses ───────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestSuccessfulResponses:
    """A 2xx body is deserialised into the resource's model."""

    async def test_one_model(self, flavour: str) -> None:
        result = await wire.drive(flavour, _succeeding(wire.get_one), wire.get_one)

        assert result == CustomerProfileAccountNumbers.model_validate(
            account_numbers_json()
        )

    async def test_a_list_of_models(self, flavour: str) -> None:
        body = [portfolio_json(), portfolio_json(id="P-200")]

        result = await wire.drive(
            flavour, _broker(wire.get_list, json=body), wire.get_list
        )

        assert result == [Portfolio.model_validate(entry) for entry in body]

    async def test_a_post_sends_its_body_and_parses_the_answer(
        self, flavour: str
    ) -> None:
        broker = _succeeding(wire.post)

        result = await wire.drive(flavour, broker, wire.post)

        assert result == CalculationResponse.model_validate(calculation_json())
        assert broker.requests[0].method == "POST"
        assert json_of(broker.requests[0]) == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 1.0,
        }

    async def test_no_body(self, flavour: str) -> None:
        broker = _broker(wire.delete, status=204)
        await wire.drive(flavour, broker, wire.delete)

        assert [request.method for request in broker.requests] == ["DELETE"]


# ── Error mapping ──────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestErrorMapping:
    """An error response maps by status, on every entry point."""

    @pytest.mark.parametrize(("status", "expected"), _ERROR_CASES)
    async def test_post_maps_by_status(
        self, flavour: str, status: int, expected: type[Exception]
    ) -> None:
        with pytest.raises(expected):
            await wire.drive(flavour, _broker(wire.post, **_problem(status)), wire.post)

    @pytest.mark.parametrize(
        ("call", "status", "expected"),
        [
            pytest.param(wire.get_one, 404, NotFoundError, id="get-one"),
            pytest.param(wire.get_list, 404, NotFoundError, id="get-list"),
            pytest.param(wire.get_void, 403, AuthorizationError, id="get-void"),
            pytest.param(wire.delete, 404, NotFoundError, id="delete"),
            pytest.param(wire.delete, 401, AuthenticationError, id="delete-401"),
        ],
    )
    async def test_every_entry_point_maps_a_client_error(
        self, flavour: str, call: wire.Call, status: int, expected: type[Exception]
    ) -> None:
        with pytest.raises(expected):
            await wire.drive(flavour, _broker(call, **_problem(status)), call)


# ── Transport failure translation ──────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestTransportFailureTranslation:
    """Failures that never produced a response leave as ``NetworkError``."""

    @pytest.mark.parametrize(
        ("call", "raised"),
        [
            pytest.param(
                wire.post, httpx.ConnectError("connect failed"), id="post-connect"
            ),
            pytest.param(
                wire.post, httpx.ReadTimeout("read timed out"), id="post-timeout"
            ),
            pytest.param(
                wire.delete, httpx.ConnectError("connect failed"), id="delete-connect"
            ),
        ],
    )
    async def test_an_unreplayed_method_fails_once_as_network_error(
        self,
        flavour: str,
        call: wire.Call,
        raised: httpx.HTTPError,
        recorded_sleeps: list[float],
    ) -> None:
        broker = _broker(call, raises=raised)

        with pytest.raises(NetworkError) as exc_info:
            await wire.drive(flavour, broker, call)

        assert exc_info.value.__cause__ is raised
        assert len(broker.requests) == 1
        assert recorded_sleeps == []

    @pytest.mark.parametrize("raised", _NON_HTTPERROR_FAILURES)
    async def test_translates_a_failure_outside_the_httperror_tree(
        self, flavour: str, raised: Exception
    ) -> None:
        with pytest.raises(NetworkError) as exc_info:
            await wire.drive(flavour, _broker(wire.post, raises=raised), wire.post)

        assert exc_info.value.__cause__ is raised

    async def test_translates_a_failure_raised_while_resolving_the_bearer(
        self, flavour: str
    ) -> None:
        offline = httpx.ConnectError("connect failed")
        broker = _succeeding(wire.post)
        broker.on("POST", _TOKEN_PATH, raises=offline)
        client = wire.client_for(flavour, broker)
        wire.expire_bearer(client)

        with pytest.raises(NetworkError) as exc_info:
            await wire.settle(wire.post(client))

        assert exc_info.value.__cause__ is offline
        assert len(_token_requests(broker)) == 1
        assert broker.api_requests() == []

    @pytest.mark.parametrize("raised", _DETERMINISTIC_FAILURES)
    async def test_a_get_does_not_replay_a_deterministic_failure(
        self, flavour: str, raised: httpx.HTTPError, recorded_sleeps: list[float]
    ) -> None:
        broker = _broker(wire.get_one, raises=raised)

        with pytest.raises(NetworkError) as exc_info:
            await wire.drive(flavour, broker, wire.get_one)

        assert exc_info.value.retryable is False
        assert len(broker.requests) == 1
        assert recorded_sleeps == []

    @pytest.mark.parametrize("raised", _TRANSIENT_FAILURES)
    async def test_a_get_replays_a_transient_failure(
        self,
        flavour: str,
        raised: httpx.HTTPError,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = _broker(wire.get_one, raises=raised)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await wire.drive(flavour, broker, wire.get_one)

        assert isinstance(exc_info.value.__cause__, NetworkError)
        assert len(broker.requests) == _DEFAULT_ATTEMPTS
        assert len(_retry_warnings(caplog)) == _DEFAULT_RETRIES
        assert len(_exhausted_warnings(caplog)) == 1


# ── Client errors that carry a response ────────────────────────────────


def _raise_for_status(response: httpx.Response) -> None:
    response.raise_for_status()


async def _araise_for_status(response: httpx.Response) -> None:
    response.raise_for_status()


def _hooked_client(
    flavour: str, broker: FakeBroker
) -> SmartbrokerClient | AsyncSmartbrokerClient:
    """A client over an ``httpx`` client that raises for every error status."""
    transport = httpx.MockTransport(broker)
    if flavour == wire.SYNC:
        raw = httpx.Client(
            base_url=BASE_URL,
            transport=transport,
            event_hooks={"response": [_raise_for_status]},
        )
        return signed_in(SmartbrokerClient, raw)
    async_raw = httpx.AsyncClient(
        base_url=BASE_URL,
        transport=transport,
        event_hooks={"response": [_araise_for_status]},
    )
    return signed_in(AsyncSmartbrokerClient, async_raw)


def _unread(status: int) -> dict[str, Any]:
    """Route keywords answering with a streamed body, unread when the hook raises.

    httpx closes the response on its way out of a failing hook, so the
    body is gone by the time the error is caught.
    """
    content = b'{"status": %d, "title": "error"}' % status

    def _streamed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, stream=httpx.ByteStream(content))

    return {"answer": _streamed}


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestResponseBearingClientError:
    """A caller's client may raise for an error status; that still maps by status.

    ``httpx_client=`` is part of the public constructor, and a client
    configured with a ``raise_for_status`` response hook raises
    ``HTTPStatusError`` — a sibling of the transport failures under
    ``httpx.HTTPError``, but one holding the very response the status
    mapping needs. It is not flattened into a retryable ``NetworkError``.
    """

    @pytest.mark.parametrize(("status", "expected"), _ERROR_CASES)
    async def test_maps_by_status(
        self, flavour: str, status: int, expected: type[Exception]
    ) -> None:
        client = _hooked_client(flavour, _broker(wire.post, **_problem(status)))

        with pytest.raises(expected):
            await wire.settle(wire.post(client))

    @pytest.mark.parametrize(("status", "expected"), _ERROR_CASES)
    async def test_maps_an_unread_response_by_status(
        self, flavour: str, status: int, expected: type[Exception]
    ) -> None:
        client = _hooked_client(flavour, _broker(wire.post, **_unread(status)))

        with pytest.raises(expected):
            await wire.settle(wire.post(client))

    async def test_an_unread_response_carries_no_problem_detail(
        self, flavour: str
    ) -> None:
        client = _hooked_client(flavour, _broker(wire.get_one, **_unread(404)))

        with pytest.raises(NotFoundError) as exc_info:
            await wire.settle(wire.get_one(client))

        assert exc_info.value.problem_detail is None

    async def test_a_get_does_not_replay_a_client_error(
        self, flavour: str, recorded_sleeps: list[float]
    ) -> None:
        broker = _broker(wire.get_one, **_problem(404))

        with pytest.raises(NotFoundError):
            await wire.settle(wire.get_one(_hooked_client(flavour, broker)))

        assert len(broker.requests) == 1
        assert recorded_sleeps == []

    async def test_a_get_still_replays_a_server_error(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = _broker(wire.get_one, **_problem(500))

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await wire.settle(wire.get_one(_hooked_client(flavour, broker)))

        assert isinstance(exc_info.value.__cause__, ServerError)
        assert len(broker.requests) == _DEFAULT_ATTEMPTS
        assert len(_retry_warnings(caplog)) == _DEFAULT_RETRIES


# ── Unusable success bodies ────────────────────────────────────────────


_NOT_JSON_BODY = "<html><body>502 Bad Gateway</body></html>"
_NOT_JSON = "response body is not valid JSON"
_NOT_A_LIST = "response body is not a JSON array"

CauseType = Optional[type[Exception]]

# Each kind of unusable body, the reason the error states, and the parser
# failure it keeps as its cause. A JSON object handed to a list call has no
# parser failure: it iterated as its keys, which silently yielded [].
_UNUSABLE_BODIES = [
    pytest.param(
        wire.get_one, _NOT_JSON_BODY, _NOT_JSON, json.JSONDecodeError, id="one-not-json"
    ),
    pytest.param(
        wire.get_one,
        '{"accountNumber": 7}',
        "response body does not match CustomerProfileAccountNumbers",
        pydantic.ValidationError,
        id="one-wrong-shape",
    ),
    pytest.param(
        wire.post, _NOT_JSON_BODY, _NOT_JSON, json.JSONDecodeError, id="post-not-json"
    ),
    pytest.param(
        wire.get_list,
        _NOT_JSON_BODY,
        _NOT_JSON,
        json.JSONDecodeError,
        id="list-not-json",
    ),
    pytest.param(
        wire.get_list,
        '["not-an-object"]',
        "response body does not match Portfolio",
        pydantic.ValidationError,
        id="list-wrong-shape",
    ),
    pytest.param(wire.get_list, "{}", _NOT_A_LIST, None, id="list-given-an-object"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestUnusableSuccessBody:
    """A 200 carrying a body the SDK cannot use leaves as ``ResponseParseError``.

    Two shapes reach here: a body that is not JSON at all — a proxy error
    page standing in for the API's answer — and valid JSON that does not
    satisfy the model. Neither is replayed: the same body comes back.
    """

    @pytest.mark.parametrize(("call", "body", "reason", "cause"), _UNUSABLE_BODIES)
    async def test_leaves_as_parse_error_after_one_attempt(
        self,
        flavour: str,
        call: wire.Call,
        body: str,
        reason: str,
        cause: CauseType,
        recorded_sleeps: list[float],
    ) -> None:
        broker = _broker(call, content=body.encode("utf-8"))

        with pytest.raises(ResponseParseError) as exc_info:
            await wire.drive(flavour, broker, call)

        assert str(exc_info.value) == reason
        assert exc_info.value.status_code == 200
        assert len(broker.requests) == 1
        assert recorded_sleeps == []

    @pytest.mark.parametrize(("call", "body", "reason", "cause"), _UNUSABLE_BODIES)
    async def test_keeps_the_parser_failure_as_its_cause(
        self, flavour: str, call: wire.Call, body: str, reason: str, cause: CauseType
    ) -> None:
        with pytest.raises(ResponseParseError) as exc_info:
            await wire.drive(flavour, _broker(call, content=body.encode("utf-8")), call)

        if cause is None:
            assert exc_info.value.__cause__ is None
        else:
            assert isinstance(exc_info.value.__cause__, cause)


# ── Retry ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestRetry:
    """A GET is replayed on a 5xx or a transient failure; nothing else is."""

    @pytest.mark.parametrize("call", _GET_ENTRY_POINTS)
    async def test_a_get_recovers_after_a_server_error(
        self,
        flavour: str,
        call: wire.Call,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = FakeBroker()
        wire.answer(broker, call, times=1, **_problem(503))
        wire.answer_success(broker, call)

        with caplog.at_level(logging.WARNING):
            await wire.drive(flavour, broker, call)

        assert len(broker.requests) == 2
        assert recorded_sleeps == [1.0]
        assert _retry_warnings(caplog) == ["retry 1/3 after 1000 ms (ServerError)"]

    async def test_a_get_recovers_after_a_transient_failure(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        offline = {"raises": httpx.ConnectError("connect failed")}
        broker = FakeBroker()
        _in_turn(broker, wire.get_one, offline, offline)
        wire.answer_success(broker, wire.get_one)

        with caplog.at_level(logging.WARNING):
            result = await wire.drive(flavour, broker, wire.get_one)

        assert isinstance(result, CustomerProfileAccountNumbers)
        assert _retry_warnings(caplog) == [
            "retry 1/3 after 1000 ms (NetworkError)",
            "retry 2/3 after 2000 ms (NetworkError)",
        ]

    async def test_the_final_permitted_attempt_returns_its_result(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = FakeBroker()
        _in_turn(broker, wire.get_one, _problem(500), _problem(502), _problem(503))
        wire.answer_success(broker, wire.get_one)

        with caplog.at_level(logging.WARNING):
            result = await wire.drive(flavour, broker, wire.get_one)

        assert isinstance(result, CustomerProfileAccountNumbers)
        assert len(broker.requests) == _DEFAULT_ATTEMPTS
        assert recorded_sleeps == _DEFAULT_BACKOFF
        assert _retry_warnings(caplog) == [
            "retry 1/3 after 1000 ms (ServerError)",
            "retry 2/3 after 2000 ms (ServerError)",
            "retry 3/3 after 4000 ms (ServerError)",
        ]

    @pytest.mark.parametrize("call", [wire.post, wire.delete], ids=["post", "delete"])
    async def test_an_unsafe_method_raises_its_server_error_at_once(
        self, flavour: str, call: wire.Call, recorded_sleeps: list[float]
    ) -> None:
        broker = _broker(call, **_problem(503))

        with pytest.raises(ServerError) as exc_info:
            await wire.drive(flavour, broker, call)

        assert exc_info.value.status_code == 503
        assert len(broker.requests) == 1
        assert recorded_sleeps == []

    async def test_a_deterministic_failure_on_the_final_attempt_is_raised_unwrapped(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        unsupported = httpx.UnsupportedProtocol("unsupported protocol")
        offline = {"raises": httpx.ConnectError("connect failed")}
        broker = FakeBroker()
        _in_turn(
            broker, wire.get_one, offline, offline, offline, {"raises": unsupported}
        )

        with caplog.at_level(logging.WARNING):
            with pytest.raises(NetworkError) as exc_info:
                await wire.drive(flavour, broker, wire.get_one)

        assert exc_info.value.retryable is False
        assert exc_info.value.__cause__ is unsupported
        assert len(broker.requests) == _DEFAULT_ATTEMPTS
        assert _exhausted_warnings(caplog) == []


def _fail_with(*statuses_or_failures: int | Exception) -> FakeBroker:
    broker = FakeBroker()
    _in_turn(
        broker,
        wire.get_one,
        *(
            {"raises": outcome} if isinstance(outcome, Exception) else _problem(outcome)
            for outcome in statuses_or_failures
        ),
    )
    return broker


_TIMED_OUT = httpx.ReadTimeout("read timed out")

# (how the four attempts end, class and status of the final error)
_FINAL_ATTEMPT_CASES = [
    pytest.param((503, 503, 503, 503), ServerError, 503, id="5xx"),
    pytest.param(
        (httpx.ConnectError("connect failed"),) * 4,
        NetworkError,
        None,
        id="transport-failure",
    ),
    pytest.param(
        (503, _TIMED_OUT, _TIMED_OUT, _TIMED_OUT),
        NetworkError,
        None,
        id="5xx-then-timeouts",
    ),
    pytest.param(
        (_TIMED_OUT, _TIMED_OUT, _TIMED_OUT, 503),
        ServerError,
        503,
        id="timeouts-then-5xx",
    ),
    pytest.param((500, 502, 503, 504), ServerError, 504, id="rising-statuses"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestExhaustionExposesTheFinalAttempt:
    """``last_error`` is the final attempt's error and the exception's cause.

    Earlier attempts leave no trace: a run that met a ``5xx`` and then only
    timeouts reports the timeout, and a run of ``500`` … ``504`` reports the
    ``504``. Every run makes four attempts and pauses 1, 2 and 4 seconds.
    """

    @pytest.mark.parametrize(
        ("outcomes", "final_class", "final_status"), _FINAL_ATTEMPT_CASES
    )
    async def test_last_error_is_the_final_attempts_error(
        self,
        flavour: str,
        outcomes: tuple[int | Exception, ...],
        final_class: type[SmartbrokerApiError],
        final_status: int | None,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = _fail_with(*outcomes)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await wire.drive(flavour, broker, wire.get_one)

        final = exc_info.value.last_error
        assert isinstance(final, final_class)
        assert final.status_code == final_status
        assert final is exc_info.value.__cause__
        assert str(exc_info.value) == _EXHAUSTED_MESSAGE
        assert len(broker.requests) == _DEFAULT_ATTEMPTS
        assert recorded_sleeps == _DEFAULT_BACKOFF


# ── Retry logging — locked WARNING format (issue #302) ─────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestRetryWarningLogging:
    """Each pause logs one locked line; giving up logs one more."""

    async def test_each_retry_and_the_give_up_log_one_line_each(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError):
                await wire.drive(
                    flavour, _broker(wire.get_one, **_problem(500)), wire.get_one
                )

        assert _transport_warnings(caplog) == [
            "retry 1/3 after 1000 ms (ServerError)",
            "retry 2/3 after 2000 ms (ServerError)",
            "retry 3/3 after 4000 ms (ServerError)",
            f"retry exhausted for GET {wire.PROFILE_PATH} after 4 attempts",
        ]

    async def test_retry_warnings_surface_at_the_default_root_level(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=""):
            with pytest.raises(RetryExhaustedError):
                await wire.drive(
                    flavour, _broker(wire.get_one, **_problem(500)), wire.get_one
                )

        assert len(_retry_warnings(caplog)) == _DEFAULT_RETRIES
        assert len(_exhausted_warnings(caplog)) == 1


# ── The auth step is not replayed ──────────────────────────────────────


_AUTH_STEP_FAILURES = [
    pytest.param(_problem(503), ServerError, id="token-endpoint-5xx"),
    pytest.param(
        {"raises": httpx.ReadTimeout("token endpoint timed out")},
        NetworkError,
        id="token-endpoint-timeout",
    ),
]


def _bearers(broker: FakeBroker) -> list[str]:
    return [request.headers["Authorization"] for request in broker.api_requests()]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestAuthStepIsNotReplayed:
    """The retry loop replays the request it judged safe, never the auth step.

    Resolving the bearer can reach the token endpoint: a refresh. Replaying
    the attempt would replay that POST too, which nobody judged safe, so
    whatever the refresh raises propagates once. The bearer is resolved
    afresh for every attempt the loop does replay.
    """

    @pytest.mark.parametrize(("token_answer", "expected"), _AUTH_STEP_FAILURES)
    @pytest.mark.parametrize("call", _GET_ENTRY_POINTS)
    async def test_a_failed_refresh_propagates_once(
        self,
        flavour: str,
        call: wire.Call,
        token_answer: dict[str, Any],
        expected: type[SmartbrokerApiError],
        recorded_sleeps: list[float],
    ) -> None:
        broker = _succeeding(call)
        broker.on("POST", _TOKEN_PATH, **token_answer)
        client = wire.client_for(flavour, broker)
        wire.expire_bearer(client)

        with pytest.raises(expected) as exc_info:
            await wire.settle(call(client))

        assert getattr(exc_info.value, "retryable", True) is True
        assert len(_token_requests(broker)) == 1
        assert broker.api_requests() == []
        assert recorded_sleeps == []

    async def test_each_replayed_attempt_resolves_its_own_bearer(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = _broker(wire.get_one, **_problem(503))
        broker.oauth.expires_in = 0
        client = wire.client_for(flavour, broker)
        wire.expire_bearer(client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await wire.settle(wire.get_one(client))

        assert _bearers(broker) == [
            f"Bearer {tokens.access_token}" for tokens in broker.oauth.issued
        ]
        assert len(broker.oauth.issued) == _DEFAULT_ATTEMPTS
        assert len(_token_requests(broker)) == _DEFAULT_ATTEMPTS
        assert isinstance(exc_info.value.last_error, ServerError)
        assert exc_info.value.last_error.status_code == 503

    @pytest.mark.parametrize(
        "sends_before_failure",
        [
            pytest.param(1, id="inside-the-retry-loop"),
            pytest.param(_DEFAULT_RETRIES, id="on-the-final-attempt"),
        ],
    )
    async def test_a_refresh_failure_after_a_failed_send_propagates_unwrapped(
        self,
        flavour: str,
        sends_before_failure: int,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = _broker(wire.get_one, **_problem(502))
        broker.oauth.expires_in = 0
        broker.on(
            "POST", _TOKEN_PATH, answer=broker.oauth.answer, times=sends_before_failure
        )
        broker.on("POST", _TOKEN_PATH, **_problem(503))
        client = wire.client_for(flavour, broker)
        wire.expire_bearer(client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(ServerError) as exc_info:
                await wire.settle(wire.get_one(client))

        assert exc_info.value.status_code == 503
        assert len(_retry_warnings(caplog)) == sends_before_failure
        assert _exhausted_warnings(caplog) == []
        assert len(broker.api_requests()) == sends_before_failure
        assert len(_token_requests(broker)) == sends_before_failure + 1
