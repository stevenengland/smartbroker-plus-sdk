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
