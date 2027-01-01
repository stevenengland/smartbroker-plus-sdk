"""What an error response that is no problem document leaves on the exception.

A caller reads ``response_content_type`` and ``response_excerpt`` off the
exception a resource call raised, on either client flavour.
"""

import json
import logging
from typing import Any, Optional

import httpx
import pytest

import tests.transport._wire as wire
from smartbroker_plus_sdk import (
    ResponseParseError,
    RetryExhaustedError,
    SmartbrokerApiError,
)
from smartbroker_plus_sdk.exceptions import (
    OrderRejectedError,
    ServerError,
    ValidationError,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._wire_shapes import (
    problem_body,
)

_PROBLEM_JSON = "application/problem+json"
_PLAIN_JSON = "application/json"
_HTML = "text/html"
_HTML_PAGE = b"<html><body>502 Bad Gateway</body></html>"
_TITLELESS_PROBLEM = {"status": 400}
_TIMESTAMP = "2026-12-09T10:00:00.000+00:00"
_HOLDER_NAME = "Erika Mustermann"
_VENDOR_FIELDS = (
    "message",
    "detail",
    "title",
    "type",
    "instance",
    "code",
    "errorCode",
    "messageKey",
    "properties",
    "errors",
    "error_description",
    "reason",
    "exception",
    "trace",
    "requestId",
    "request_id",
    "traceId",
    "correlationId",
)


def _answering(
    status: int, content: bytes, content_type: Optional[str]
) -> dict[str, Any]:
    """Route keywords answering with ``content``, labelled ``content_type``."""
    headers = {} if content_type is None else {"content-type": content_type}
    return {"status": status, "content": content, "headers": headers}


def _answering_json(
    status: int, body: object, content_type: str = _PLAIN_JSON
) -> dict[str, Any]:
    return _answering(status, json.dumps(body).encode(), content_type)


async def _excerpt_of(flavour: str, body: object) -> str:
    """The excerpt of a POST refused with ``body`` as ``application/json``."""
    refusal = await _refusal(flavour, _answering_json(400, body))
    assert refusal.response_excerpt is not None
    return refusal.response_excerpt


async def _refusal(flavour: str, response: dict[str, Any]) -> SmartbrokerApiError:
    """The exception a POST raises when the server answers ``response``."""
    broker = FakeBroker()
    wire.answer(broker, wire.post, **response)
    with pytest.raises(SmartbrokerApiError) as exc_info:
        await wire.drive(flavour, broker, wire.post)
    return exc_info.value


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestBodyKind:
    """A body that is no JSON object shows only its kind and size."""

    async def test_a_gateway_page_shows_kind_and_size(self, flavour: str) -> None:
        response = _answering(502, _HTML_PAGE, _HTML)

        refusal = await _refusal(flavour, response)

        assert isinstance(refusal, ServerError)
        assert str(refusal) == "HTTP 502 (text/html)"
        assert refusal.response_content_type == _HTML
        assert refusal.response_excerpt == f"<not JSON, {len(_HTML_PAGE)} bytes>"

    @pytest.mark.parametrize("body", [b"[1, 2]", b'"refused"', b"42", b"null"])
    async def test_other_json_values_show_kind_and_size(
        self, flavour: str, body: bytes
    ) -> None:
        response = _answering(400, body, _PLAIN_JSON)

        refusal = await _refusal(flavour, response)

        assert refusal.response_excerpt == f"<JSON, not an object, {len(body)} bytes>"


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestProblemDocuments:
    """Only a genuine problem document leaves both facts empty."""

    @pytest.mark.parametrize(
        "content_type",
        [
            _PROBLEM_JSON,
            "application/problem+json; charset=utf-8",
            "Application/Problem+JSON",
        ],
    )
    async def test_a_genuine_problem_document_leaves_no_facts(
        self, flavour: str, content_type: str
    ) -> None:
        response = _answering_json(400, _TITLELESS_PROBLEM, content_type)

        refusal = await _refusal(flavour, response)

        assert str(refusal) == "HTTP 400"
        assert refusal.response_content_type is None
        assert refusal.response_excerpt is None

    async def test_the_same_body_as_plain_json_fills_both_facts(
        self, flavour: str
    ) -> None:
        response = _answering_json(400, _TITLELESS_PROBLEM)

        refusal = await _refusal(flavour, response)

        assert str(refusal) == "HTTP 400 (application/json)"
        assert refusal.response_content_type == _PLAIN_JSON
        assert refusal.response_excerpt is not None

    @pytest.mark.parametrize(
        "body",
        [{"title": "no status"}, {"status": "no number"}],
        ids=["no-status", "invalid-field"],
    )
    async def test_a_mislabelled_problem_document_fills_both_facts(
        self, flavour: str, body: dict[str, str]
    ) -> None:
        response = _answering_json(400, body, _PROBLEM_JSON)

        refusal = await _refusal(flavour, response)

        assert str(refusal) == "HTTP 400 (application/problem+json)"
        assert refusal.problem_detail is None
        assert refusal.response_content_type == _PROBLEM_JSON
        assert refusal.response_excerpt is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestContentType:
    """The content type is the bare media type, and only a bare message gains it."""

    @pytest.mark.parametrize(
        "header",
        ["text/html", "Text/HTML; charset=UTF-8", "text/html ;q=1"],
    )
    async def test_is_the_lower_case_type_without_parameters(
        self, flavour: str, header: str
    ) -> None:
        response = _answering(400, _HTML_PAGE, header)

        refusal = await _refusal(flavour, response)

        assert refusal.response_content_type == _HTML

    async def test_of_127_characters_is_kept(self, flavour: str) -> None:
        longest = f"text/{'a' * 122}"
        response = _answering(400, _HTML_PAGE, longest)

        refusal = await _refusal(flavour, response)

        assert refusal.response_content_type == longest

    @pytest.mark.parametrize(
        "header",
        [
            None,
            "",
            "html",
            "text/",
            "/html",
            "text/html/more",
            "text /html",
            "text/html, application/json",
            f"text/{'a' * 123}",
        ],
    )
    async def test_missing_or_malformed_leaves_the_message_bare(
        self, flavour: str, header: Optional[str]
    ) -> None:
        response = _answering(400, _HTML_PAGE, header)

        refusal = await _refusal(flavour, response)

        assert refusal.response_content_type is None
        assert str(refusal) == "HTTP 400"

    async def test_without_one_the_excerpt_is_still_filled(self, flavour: str) -> None:
        response = _answering(400, _HTML_PAGE, None)

        refusal = await _refusal(flavour, response)

        assert refusal.response_excerpt == f"<not JSON, {len(_HTML_PAGE)} bytes>"

    async def test_vendor_wording_stays(self, flavour: str) -> None:
        body = {"status": 400, "title": "Refused", "detail": "not today"}
        response = _answering_json(400, body)

        refusal = await _refusal(flavour, response)

        assert str(refusal) == "Refused: not today"
        assert refusal.response_content_type == _PLAIN_JSON

    async def test_a_keyed_refusal_keeps_class_and_message(self, flavour: str) -> None:
        response = _answering_json(400, problem_body("ORDER_REJECTED", 400))

        refusal = await _refusal(flavour, response)

        assert isinstance(refusal, OrderRejectedError)
        assert str(refusal) == "Problem: ORDER_REJECTED raised by the test server."
        assert refusal.response_excerpt is not None

    async def test_a_message_with_violations_is_not_bare(self, flavour: str) -> None:
        violations = [{"attribute": "units", "message": "too few"}]
        body = {"status": 400, "properties": {"violations": violations}}

        refusal = await _refusal(flavour, _answering_json(400, body))

        assert str(refusal) == "HTTP 400; violations: units=too few"

    async def test_the_bare_message_keeps_the_status_the_body_claims(
        self, flavour: str
    ) -> None:
        response = _answering_json(502, _TITLELESS_PROBLEM)

        refusal = await _refusal(flavour, response)

        assert str(refusal) == "HTTP 400 (application/json)"


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestAbsentBody:
    """With no body to show there is no excerpt; the content type still stands."""

    async def test_an_empty_body_has_no_excerpt(self, flavour: str) -> None:
        response = _answering(400, b"", _HTML)

        refusal = await _refusal(flavour, response)

        assert str(refusal) == "HTTP 400 (text/html)"
        assert refusal.response_content_type == _HTML
        assert refusal.response_excerpt is None

    async def test_a_never_read_body_has_no_excerpt(self, flavour: str) -> None:
        def _streamed(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                stream=httpx.ByteStream(_HTML_PAGE),
                headers={"content-type": _HTML},
            )

        broker = FakeBroker()
        wire.answer(broker, wire.post, answer=_streamed)
        client = wire.raising_client(flavour, broker)

        with pytest.raises(ValidationError) as exc_info:
            await wire.settle(wire.post(client))

        assert exc_info.value.response_content_type == _HTML
        assert exc_info.value.response_excerpt is None


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestWrappingExceptions:
    """Exceptions that are no error response themselves carry no facts."""

    async def test_an_exhausted_retry_keeps_the_facts_on_its_last_error(
        self,
        flavour: str,
        caplog: pytest.LogCaptureFixture,
        recorded_sleeps: list[float],
    ) -> None:
        broker = FakeBroker()
        wire.answer(broker, wire.get_one, **_answering(503, _HTML_PAGE, _HTML))

        with caplog.at_level(logging.WARNING):
            with pytest.raises(RetryExhaustedError) as exc_info:
                await wire.drive(flavour, broker, wire.get_one)

        assert exc_info.value.response_content_type is None
        assert exc_info.value.response_excerpt is None
        assert exc_info.value.last_error.response_content_type == _HTML
        assert exc_info.value.last_error.response_excerpt is not None

    async def test_an_unusable_success_body_carries_no_facts(
        self, flavour: str
    ) -> None:
        broker = FakeBroker()
        wire.answer(broker, wire.post, **_answering(200, _HTML_PAGE, _HTML))

        with pytest.raises(ResponseParseError) as exc_info:
            await wire.drive(flavour, broker, wire.post)

        assert exc_info.value.response_content_type is None
        assert exc_info.value.response_excerpt is None


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestKnownSafeFields:
    """A JSON object shows what is known to be safe, and masks the rest."""

    async def test_a_framework_default_body_shows_its_four_fields(
        self, flavour: str
    ) -> None:
        body = {
            "timestamp": _TIMESTAMP,
            "status": 400,
            "error": "Bad Request",
            "path": wire.CANCEL_PATH,
        }
        shown = dict(body, path="/b2b/api/v1/portfolios/{id}/orders/{id}")

        refusal = await _refusal(flavour, _answering_json(400, body))

        assert isinstance(refusal, ValidationError)
        assert str(refusal) == "HTTP 400 (application/json)"
        assert refusal.problem_detail is not None
        assert refusal.problem_detail.status == 400
        assert refusal.response_content_type == _PLAIN_JSON
        assert refusal.response_excerpt == json.dumps(shown)

    async def test_vendor_fields_show_by_name_only(self, flavour: str) -> None:
        identifying = f"{_HOLDER_NAME}, portfolio {wire.PORTFOLIO_ID}"
        body: dict[str, object] = dict.fromkeys(_VENDOR_FIELDS, identifying)
        body["properties"] = {"account": {"number": wire.ACCOUNT_NUMBER}}
        body["errors"] = [{"message": identifying}]

        excerpt = await _excerpt_of(flavour, body)

        assert excerpt == json.dumps({name: "***" for name in _VENDOR_FIELDS})

    async def test_unknown_fields_are_only_counted(self, flavour: str) -> None:
        body = {
            wire.PORTFOLIO_ID: "a field named by an identifier",
            "holder": _HOLDER_NAME,
            "Status": 400,
            "message": wire.ACCOUNT_NUMBER,
        }

        refusal = await _refusal(flavour, _answering_json(400, body))

        assert refusal.response_excerpt == '{"message": "***", "other_fields": 3}'
        for identifier in (wire.PORTFOLIO_ID, wire.ACCOUNT_NUMBER, _HOLDER_NAME):
            assert identifier not in str(refusal)

    async def test_an_empty_object_counts_nothing(self, flavour: str) -> None:
        assert await _excerpt_of(flavour, {}) == "{}"


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestFieldChecks:
    """A safe field is shown only when its value passes the field's check."""

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("timestamp", "2026-12-09T10:00:00"),
            ("timestamp", "2026-12-09 10:00:00.123456789Z"),
            ("timestamp", "2026-12-09T10:00:00+0100"),
            ("timestamp", "2026-12-09T10:00:00-01:00"),
            ("status", 100),
            ("status", 599),
            ("error", "Unprocessable Entity"),
            ("error", "Unprocessable Content"),
            ("error", "invalid_grant"),
            ("error", "insufficient_scope"),
            ("path", "/"),
        ],
    )
    async def test_a_passing_value_is_shown(
        self, flavour: str, name: str, value: object
    ) -> None:
        excerpt = await _excerpt_of(flavour, {name: value})

        assert excerpt == json.dumps({name: value})

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("timestamp", 1700000000),
            ("timestamp", "2026-12-09"),
            ("timestamp", "2026-12-09T10:00:00.1234567890"),
            ("timestamp", "2026-12-09T10:00:00 by Erika"),
            ("timestamp", "2026-12-09T10:00:00\n"),
            ("timestamp", "٢٠٢٦-12-09T10:00:00"),
            ("status", 99),
            ("status", 600),
            ("status", 400.0),
            ("status", True),
            ("status", "400"),
            ("error", "bad request"),
            ("error", f"portfolio {wire.PORTFOLIO_ID} is locked"),
            ("error", ["Bad Request"]),
            ("error", None),
            ("path", 5),
            ("path", ""),
            ("path", wire.PORTFOLIO_ID),
            ("path", f"//{wire.PORTFOLIO_ID}/orders"),
            ("path", "/a b"),
            ("path", "/orders\n"),
            ("path", "/ärger"),
        ],
    )
    async def test_a_failing_value_is_masked(
        self, flavour: str, name: str, value: object
    ) -> None:
        excerpt = await _excerpt_of(flavour, {name: value})

        assert excerpt == json.dumps({name: "***"})


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestExcerptSize:
    """The excerpt is one bounded line of ASCII, masked before it is cut."""

    async def test_is_one_line_of_ascii(self, flavour: str) -> None:
        body = {"error": "Zurückgewiesen", "message": "Grüße", "status": 400}
        content = json.dumps(body, indent=2, ensure_ascii=False).encode()

        refusal = await _refusal(flavour, _answering(400, content, _PLAIN_JSON))

        assert refusal.response_excerpt is not None
        assert refusal.response_excerpt.isascii()
        assert "\n" not in refusal.response_excerpt

    @pytest.mark.parametrize("log_body_limit", ["10", "0"])
    async def test_is_cut_at_2000_characters_after_masking(
        self, flavour: str, log_body_limit: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", log_body_limit)
        content = json.dumps({"path": "/a" * 600}).encode()
        masked = json.dumps({"path": "/{id}" * 600})

        refusal = await _refusal(flavour, _answering(400, content, _PLAIN_JSON))

        suffix = f"… (truncated, {len(content)} bytes total)"
        assert refusal.response_excerpt == f"{masked[:2000]}{suffix}"


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", wire.FLAVOURS)
class TestHostileBodies:
    """No error body makes the call raise anything outside the SDK's errors."""

    async def test_a_deeply_nested_body_counts_as_not_json(self, flavour: str) -> None:
        depth = 500_000
        nested = f"{'[' * depth}{']' * depth}"
        content = f'{{"status": 400, "a": {nested}}}'.encode()

        refusal = await _refusal(flavour, _answering(400, content, _PLAIN_JSON))

        assert isinstance(refusal, ValidationError)
        assert str(refusal) == "HTTP 400 (application/json)"
        assert refusal.response_excerpt == f"<not JSON, {len(content)} bytes>"

    async def test_an_undecodable_body_counts_as_not_json(self, flavour: str) -> None:
        response = _answering(400, b"\xff\xfe\xfa", _PLAIN_JSON)

        refusal = await _refusal(flavour, response)

        assert refusal.response_excerpt == "<not JSON, 3 bytes>"

    async def test_a_lone_surrogate_in_the_path_is_masked(self, flavour: str) -> None:
        excerpt = await _excerpt_of(flavour, {"path": "/\ud800"})

        assert excerpt == '{"path": "***"}'
