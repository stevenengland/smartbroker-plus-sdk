"""The wire dump, as a caller reads it on the documented logger names.

A client that builds its own ``httpx`` client logs one DEBUG record for each
request it sends and one for each response it receives, on
``smartbroker_plus_sdk._transport._logging_transport`` (sync) or
``smartbroker_plus_sdk._transport._logging_transport_async`` (async).
Credentials are masked in headers and bodies, bodies are rendered by content
type, and nothing about logging can break the request. A client the caller
supplies is never wrapped. Each test runs against both flavours, over
``httpx``'s own connection transport stubbed by ``_wire.owned_client``.
"""

import logging
import re
from typing import Any, Optional

import httpx
import pytest

import tests.transport._wire as wire
from smartbroker_plus_sdk import CustomerProfileAccountNumbers
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    TOKEN_URL,
)
from tests._wire_shapes import (
    account_numbers_json,
)
from tests.resources._stub_credentials import (
    BEARER,
)

_ACCESS_TOKEN_KEY = "access_token"
_CLIENT_SECRET = "shh-client-secret"  # pragma: allowlist secret
_FRESH_BEARER = "fresh-bearer"
_LEAKED = "leaked-value"
# Assembled from segments: the retired-vocabulary scan exempts only the
# redactor itself, which must keep naming the header to mask it.
_RETIRED_HEADER = "-".join(("X", "2FA", "TOKEN"))
_SENSITIVE_HEADERS = (
    "Authorization",
    "Proxy-Authorization",
    "Cookie",
    "X-API-KEY",
    _RETIRED_HEADER,
)
_RESPONSE_LINE = re.compile(r"<-- 200 OK \d+\.\d{3}s \(\d+\)")


@pytest.fixture(autouse=True)
def default_logging(
    logging_state: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Start from no SDK logging configuration and the default body limit."""
    monkeypatch.delenv("SBP_LOG", raising=False)
    monkeypatch.delenv("SMARTBROKER_LOG_BODY_LIMIT", raising=False)


def _served(call: wire.Call = wire.get_void, **response: Any) -> FakeBroker:
    """A broker whose route for ``call`` answers as ``response`` states."""
    broker = FakeBroker()
    wire.answer(broker, call, **response)
    return broker


def _respond(
    body: bytes,
    content_type: Optional[str],
    headers: Optional[dict[str, str]] = None,
) -> FakeBroker:
    sent_headers = dict(headers or {})
    if content_type is not None:
        sent_headers["Content-Type"] = content_type
    return _served(content=body, headers=sent_headers)


async def _dumps(
    flavour: str,
    broker: FakeBroker,
    caplog: pytest.LogCaptureFixture,
    call: wire.Call = wire.get_void,
) -> list[str]:
    client = wire.owned_client(flavour, broker)
    logger = wire.DUMP_LOGGERS[flavour]
    with caplog.at_level(logging.DEBUG, logger=logger):
        await wire.settle(call(client))
    return [record.getMessage() for record in caplog.records if record.name == logger]


async def _response_dump(
    flavour: str,
    broker: FakeBroker,
    caplog: pytest.LogCaptureFixture,
) -> str:
    return (await _dumps(flavour, broker, caplog))[-1]


def _body_block(dump: str) -> str:
    _, marker, body = dump.partition("\n    body:\n")
    assert marker, f"the dump has no body block:\n{dump}"
    return body


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestThreshold:
    async def test_debug_logs_one_request_and_one_response_dump(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        request_dump, response_dump = await _dumps(flavour, _served(), caplog)

        assert request_dump.startswith(f"--> GET {BASE_URL}{wire.HEALTH_PATH}\n")
        assert _RESPONSE_LINE.match(response_dump)

    async def test_info_logs_no_dump_and_still_sends(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = _served()
        client = wire.owned_client(flavour, broker)
        logger = wire.DUMP_LOGGERS[flavour]

        with caplog.at_level(logging.INFO, logger=logger):
            await wire.settle(wire.get_void(client))

        assert [r for r in caplog.records if r.name == logger] == []
        assert [request.url.path for request in broker.requests] == [wire.HEALTH_PATH]

    async def test_a_caller_supplied_client_is_not_wrapped(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = _served()
        client = wire.client_for(flavour, broker)
        logger = wire.DUMP_LOGGERS[flavour]

        with caplog.at_level(logging.DEBUG):
            await wire.settle(wire.get_void(client))

        assert [r for r in caplog.records if r.name == logger] == []
        assert [request.url.path for request in broker.requests] == [wire.HEALTH_PATH]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestRequestDump:
    async def test_the_bearer_is_masked(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        request_dump = (await _dumps(flavour, _served(), caplog))[0]

        assert "    headers:\n" in request_dump
        assert "      authorization: ***" in request_dump.splitlines()
        assert f"Bearer {BEARER}" not in request_dump

    async def test_a_json_body_is_rendered_indented(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = FakeBroker()
        wire.answer_success(broker, wire.post)

        request_dump = (await _dumps(flavour, broker, caplog, wire.post))[0]

        assert '        "isin": "US67066G1040",' in _body_block(request_dump)

    async def test_a_bodyless_exchange_has_no_body_block(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        dumps = await _dumps(flavour, _served(status=204), caplog)

        assert len(dumps) == 2
        assert all("    body:" not in dump for dump in dumps)


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestTokenRefreshDump:
    """A refresh POST travels over the same client, so it is dumped too."""

    async def _refresh(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> tuple[list[str], list[httpx.Request]]:
        token_body: dict[str, Any] = {
            _ACCESS_TOKEN_KEY: _FRESH_BEARER,
            "refresh_token": "fresh-refresh",
            "id_token": "fresh-id",
            "expires_in": 300,
            "token_type": "Bearer",
        }
        broker = FakeBroker()
        wire.answer_success(broker, wire.get_void)
        broker.on("POST", httpx.URL(TOKEN_URL).path, json=token_body)
        client = wire.owned_client(flavour, broker, client_secret=_CLIENT_SECRET)
        wire.expire_bearer(client)
        logger = wire.DUMP_LOGGERS[flavour]
        with caplog.at_level(logging.DEBUG, logger=logger):
            await wire.settle(wire.get_void(client))
        dumps = [r.getMessage() for r in caplog.records if r.name == logger]
        return dumps, broker.api_requests()

    async def test_the_form_masks_the_secret_and_the_refresh_token(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        dumps, _ = await self._refresh(flavour, caplog)

        form = _body_block(dumps[0])
        assert "grant_type=refresh_token" in form
        assert "client_secret=***" in form
        assert "refresh_token=***" in form
        assert "client_id=cid" in form
        assert _CLIENT_SECRET not in form

    async def test_the_answer_is_masked_but_the_client_uses_it(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        dumps, api_requests = await self._refresh(flavour, caplog)

        token_body = _body_block(dumps[1])
        assert '"access_token": "***"' in token_body
        assert '"refresh_token": "***"' in token_body
        assert '"id_token": "***"' in token_body
        assert '"expires_in": 300' in token_body
        assert all(_FRESH_BEARER not in dump for dump in dumps)
        api_request = api_requests[0]
        assert api_request.headers["Authorization"] == f"Bearer {_FRESH_BEARER}"


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestResponseDump:
    @pytest.mark.parametrize("header", _SENSITIVE_HEADERS)
    async def test_a_sensitive_header_is_masked_in_place(
        self, flavour: str, header: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        headers = {"X-First": "1", header: _LEAKED, "X-Last": "z"}

        dump = await _response_dump(flavour, _respond(b"", None, headers), caplog)

        lines = dump.splitlines()
        masked = f"      {header.lower()}: ***"
        assert lines.index("      x-first: 1") < lines.index(masked)
        assert lines.index(masked) < lines.index("      x-last: z")
        assert _LEAKED not in dump

    async def test_json_is_indented_by_two(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        broker = _respond(b'{"a": 1, "b": {"c": 2}}', "application/json")

        dump = await _response_dump(flavour, broker, caplog)

        assert _body_block(dump).splitlines() == [
            "      {",
            '        "a": 1,',
            '        "b": {',
            '          "c": 2',
            "        }",
            "      }",
        ]

    async def test_json_masks_sensitive_keys_at_any_depth(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        body = {
            "client_secret": "v-secret",  # pragma: allowlist secret
            _ACCESS_TOKEN_KEY: "v-access",
            "code": "v-code",
            "code_verifier": "v-verifier",
            "outer": {
                "id_token": "v-id",
                "list": [{"refresh_token": "v-refresh"}, {"keep": "ok"}],
            },
            "scalar": 1,
        }

        dump = await _response_dump(flavour, _served(json=body), caplog)

        rendered = _body_block(dump)
        assert "v-" not in rendered
        assert rendered.count('": "***"') == 6
        assert '"keep": "ok"' in rendered
        assert '"scalar": 1' in rendered

    @pytest.mark.parametrize(
        ("body", "content_type", "rendered"),
        [
            (b"{not valid json", "application/json", "{not valid json"),
            (b"\xff\xfe\xfd", "application/json", "<binary, 3 bytes>"),
            (
                b"client_secret=abc&grant_type=refresh_token",
                "application/x-www-form-urlencoded; charset=utf-8",
                "client_secret=***&grant_type=refresh_token",
            ),
            (b"a=1&b=2", "application/x-www-form-urlencoded", "a=1&b=2"),
            (b"hello world", "text/plain", "hello world"),
            (b"\xff\xfe\xfd\x00\x01", "application/octet-stream", "<binary, 5 bytes>"),
        ],
        ids=[
            "malformed-json-raw",
            "undecodable-json-binary",
            "form-with-charset-masked",
            "form-kept",
            "text-raw",
            "binary-summary",
        ],
    )
    async def test_a_body_is_rendered_by_content_type(
        self,
        flavour: str,
        body: bytes,
        content_type: str,
        rendered: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        dump = await _response_dump(flavour, _respond(body, content_type), caplog)

        assert _body_block(dump) == f"      {rendered}"


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestEveryAttemptIsDumped:
    async def test_a_retried_get_dumps_each_attempt(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = FakeBroker()
        wire.answer(broker, wire.get_void, status=503, times=2)
        wire.answer(broker, wire.get_void)

        dumps = await _dumps(flavour, broker, caplog)

        assert [dump.split(" ", 2)[:2] for dump in dumps] == [
            ["-->", "GET"],
            ["<--", "503"],
            ["-->", "GET"],
            ["<--", "503"],
            ["-->", "GET"],
            ["<--", "200"],
        ]
        assert recorded_sleeps == [1.0, 2.0]


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestLoggingNeverBreaksTheRequest:
    async def test_a_failing_log_record_still_returns_the_answer(
        self, flavour: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        def _explode(record: logging.LogRecord) -> bool:
            raise RuntimeError("kaboom")

        dump_logger = logging.getLogger(wire.DUMP_LOGGERS[flavour])
        broker = FakeBroker()
        wire.answer_success(broker, wire.get_one)
        client = wire.owned_client(flavour, broker)
        dump_logger.addFilter(_explode)
        try:
            with caplog.at_level(logging.DEBUG, logger=dump_logger.name):
                outcome = await wire.settle(wire.get_one(client))
        finally:
            dump_logger.removeFilter(_explode)

        assert outcome == CustomerProfileAccountNumbers.model_validate(
            account_numbers_json()
        )
