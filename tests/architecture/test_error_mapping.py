"""Unit tests for the _error_mapping module."""

import pytest
import httpx

from smartbroker_plus_sdk import (
    AuthenticationError,
    AuthorizationError,
    BuyingPowerExceededError,
    InsufficientBalanceError,
    InvalidLimitStepError,
)
from smartbroker_plus_sdk import (
    MinimumInvestmentNotReachedError,
    NotFoundError,
    NumbersNotAllowedError,
    OrderRejectedError,
    PennyStockLimitRequiredError,
)
from smartbroker_plus_sdk.exceptions import MinimumInvestmentExceedsBuyingPowerError
from smartbroker_plus_sdk import (
    ServerError,
    SmartbrokerApiError,
    StopLimitTooLowError,
    ValidationError,
)
from smartbroker_plus_sdk.exceptions import (
    PriceQueryFailedError,
    TurboCertificateNotAllowedError,
)
from smartbroker_plus_sdk._error_mapping import (
    _MESSAGE_KEY_MAP,
    exception_class_for_status,
    exception_for_response,
    exception_for_status,
)


def _resp(status: int, json_body=None) -> httpx.Response:
    req = httpx.Request("GET", "/")
    if json_body is None:
        return httpx.Response(status, text="error", request=req)
    return httpx.Response(status, json=json_body, request=req)


_STATUS_CASES = [
    pytest.param(400, ValidationError, id="400"),
    pytest.param(401, AuthenticationError, id="401"),
    pytest.param(403, AuthorizationError, id="403"),
    pytest.param(404, NotFoundError, id="404"),
    pytest.param(412, ValidationError, id="412"),
    pytest.param(500, ServerError, id="500"),
    pytest.param(503, ServerError, id="503"),
    pytest.param(422, SmartbrokerApiError, id="422-unknown"),
]

_MESSAGE_KEY_CASES = [
    pytest.param("ORDER_REJECTED", 400, OrderRejectedError, id="ORDER_REJECTED"),
    pytest.param(
        "INSUFFICIENT_BALANCE", 400, InsufficientBalanceError, id="INSUFFICIENT_BALANCE"
    ),
    pytest.param(
        "BUYINGPOWER_EXCEEDED", 400, BuyingPowerExceededError, id="BUYINGPOWER_EXCEEDED"
    ),
    pytest.param("FALSELIMITSTEP", 400, InvalidLimitStepError, id="FALSELIMITSTEP"),
    pytest.param(
        "FALSELIMITSTEP_TRAILSTOP",
        400,
        InvalidLimitStepError,
        id="FALSELIMITSTEP_TRAILSTOP",
    ),
    pytest.param("STOPLIMIT_LOW", 400, StopLimitTooLowError, id="STOPLIMIT_LOW"),
    pytest.param(
        "MININVAMT_NOTREACHED",
        400,
        MinimumInvestmentNotReachedError,
        id="MININVAMT_NOTREACHED",
    ),
    pytest.param(
        "PENNYSTOCKS_MANDATORYLIMIT",
        400,
        PennyStockLimitRequiredError,
        id="PENNYSTOCKS_MANDATORYLIMIT",
    ),
    pytest.param(
        "NUMBERS_NOT_ALLOWED", 400, NumbersNotAllowedError, id="NUMBERS_NOT_ALLOWED"
    ),
    pytest.param(
        "TURBOCERTIFICATE_NOT_ALLOWED",
        400,
        TurboCertificateNotAllowedError,
        id="TURBOCERTIFICATE_NOT_ALLOWED",
    ),
    pytest.param(
        "MININVAMOUNT_EXCEEDS_BP",
        400,
        MinimumInvestmentExceedsBuyingPowerError,
        id="MININVAMOUNT_EXCEEDS_BP",
    ),
    pytest.param("ASSET_NOT_FOUND", 404, NotFoundError, id="ASSET_NOT_FOUND"),
]


# Both bodies were observed on the SELL pre-trade calculation against the
# sandbox and production on 2026-08-24. The vendor answers one condition --
# the portfolio cannot deliver the shares -- with two shapes, and only the
# reserved-holding one carries a messageKey. The key's nesting under
# ``properties`` was confirmed live on 2026-08-25 by provoking a keyed
# rejection against the sandbox and against production, which answered
# identically; the keyless body carries no ``properties`` member at all. The
# ``instance`` member is dropped from both: it embeds the portfolio
# identifier.
_NO_HOLDING_REFUSAL = {
    "type": "about:blank",
    "title": "Order invalid",
    "status": 400,
    "detail": "Order not valid",
}

_RESERVED_HOLDING_REFUSAL = {
    "title": "Verkauf nicht möglich",
    "status": 400,
    "detail": "Kein ausreichender Bestand im Depot",
    "properties": {"messageKey": "INSUFFICIENT_BALANCE"},
}


# Observed against the sandbox on 2026-08-30, outside German trading hours,
# on the realtime pre-trade calculation. The same key answers a genuinely
# transient quote failure, so the body says a live price could not be had
# and nothing more. The ``instance`` member is dropped: it embeds the
# portfolio identifier.
_FAILED_PRICE_QUERY_REFUSAL = {
    "type": "about:blank",
    "title": "Kursabfrage fehlgeschlagen",
    "status": 400,
    "detail": "Bitte versuche es erneut",
    "properties": {"messageKey": "REQUEST_ERROR"},
}


_MESSAGE_KEY_TABLE_CASES = [
    pytest.param("ORDER_REJECTED", OrderRejectedError, id="ORDER_REJECTED"),
    pytest.param(
        "INSUFFICIENT_BALANCE", InsufficientBalanceError, id="INSUFFICIENT_BALANCE"
    ),
    pytest.param(
        "BUYINGPOWER_EXCEEDED", BuyingPowerExceededError, id="BUYINGPOWER_EXCEEDED"
    ),
    pytest.param("FALSELIMITSTEP", InvalidLimitStepError, id="FALSELIMITSTEP"),
    pytest.param(
        "FALSELIMITSTEP_TRAILSTOP",
        InvalidLimitStepError,
        id="FALSELIMITSTEP_TRAILSTOP",
    ),
    pytest.param("STOPLIMIT_LOW", StopLimitTooLowError, id="STOPLIMIT_LOW"),
    pytest.param(
        "MININVAMT_NOTREACHED",
        MinimumInvestmentNotReachedError,
        id="MININVAMT_NOTREACHED",
    ),
    pytest.param(
        "PENNYSTOCKS_MANDATORYLIMIT",
        PennyStockLimitRequiredError,
        id="PENNYSTOCKS_MANDATORYLIMIT",
    ),
    pytest.param(
        "NUMBERS_NOT_ALLOWED", NumbersNotAllowedError, id="NUMBERS_NOT_ALLOWED"
    ),
    pytest.param(
        "TURBOCERTIFICATE_NOT_ALLOWED",
        TurboCertificateNotAllowedError,
        id="TURBOCERTIFICATE_NOT_ALLOWED",
    ),
    pytest.param(
        "MININVAMOUNT_EXCEEDS_BP",
        MinimumInvestmentExceedsBuyingPowerError,
        id="MININVAMOUNT_EXCEEDS_BP",
    ),
    pytest.param("ASSET_NOT_FOUND", NotFoundError, id="ASSET_NOT_FOUND"),
    pytest.param("REQUEST_ERROR", PriceQueryFailedError, id="REQUEST_ERROR"),
]


class TestMessageKeyTable:
    """The vendor key table pins which keys earn a dedicated class."""

    @pytest.mark.parametrize(
        ("message_key", "expected_class"), _MESSAGE_KEY_TABLE_CASES
    )
    def test_mapped_key_resolves_to_its_typed_exception(
        self, message_key: str, expected_class: type
    ) -> None:
        assert _MESSAGE_KEY_MAP[message_key] is expected_class

    def test_table_holds_no_key_beyond_the_mapped_ones(self) -> None:
        mapped = {case.values[0] for case in _MESSAGE_KEY_TABLE_CASES}

        assert set(_MESSAGE_KEY_MAP) == mapped

    def test_an_unrecognised_key_is_absent_rather_than_defaulted(self) -> None:
        assert _MESSAGE_KEY_MAP.get("SOME_UNKNOWN_KEY") is None


class TestExceptionClassForStatus:
    @pytest.mark.parametrize(("status_code", "expected_class"), _STATUS_CASES)
    def test_returns_correct_class(
        self, status_code: int, expected_class: type
    ) -> None:
        assert exception_class_for_status(status_code) is expected_class


class TestExceptionForStatus:
    def test_creates_instance_with_default_message(self) -> None:
        exc = exception_for_status(401)

        assert isinstance(exc, AuthenticationError)
        assert "HTTP 401" in str(exc)

    def test_creates_instance_with_custom_message(self) -> None:
        exc = exception_for_status(404, "not here")

        assert isinstance(exc, NotFoundError)
        assert "not here" in str(exc)


class TestExceptionForResponse:
    @pytest.mark.parametrize(
        ("message_key", "status", "expected_class"), _MESSAGE_KEY_CASES
    )
    def test_known_message_key_returns_specific_class(
        self, message_key: str, status: int, expected_class: type
    ) -> None:
        resp = _resp(
            status, {"status": status, "properties": {"messageKey": message_key}}
        )

        exc = exception_for_response(resp)

        assert exc.__class__ is expected_class

    def test_unread_body_maps_by_status_alone(self) -> None:
        request = httpx.Request("GET", "https://api.test/resource")
        resp = httpx.Response(404, content=iter([b'{"status": 404}']), request=request)
        resp.close()

        exc = exception_for_response(resp)

        assert exc.__class__ is NotFoundError
        assert exc.problem_detail is None

    def test_known_message_key_attaches_problem_detail(self) -> None:
        resp = _resp(
            400,
            {
                "status": 400,
                "title": "t",
                "properties": {"messageKey": "ORDER_REJECTED"},
            },
        )

        exc = exception_for_response(resp)

        assert exc.problem_detail is not None
        assert exc.problem_detail.message_key == "ORDER_REJECTED"

    def test_unknown_message_key_falls_back_to_status_exception(self) -> None:
        resp = _resp(
            404, {"status": 404, "properties": {"messageKey": "TOTALLY_UNKNOWN"}}
        )

        exc = exception_for_response(resp)

        assert isinstance(exc, NotFoundError)

    def test_unknown_message_key_preserves_problem_detail(self) -> None:
        resp = _resp(
            401,
            {
                "status": 401,
                "title": "Unauthorized",
                "properties": {"messageKey": "MYSTERY"},
            },
        )

        exc = exception_for_response(resp)

        assert exc.problem_detail is not None
        assert exc.problem_detail.message_key == "MYSTERY"

    def test_unmapped_key_is_readable_off_the_status_derived_exception(self) -> None:
        resp = _resp(
            404,
            {
                "status": 404,
                "title": "Not Found",
                "properties": {"messageKey": "MYSTERY"},
            },
        )

        exc = exception_for_response(resp)

        assert isinstance(exc, NotFoundError)
        assert exc.message_key == "MYSTERY"

    def test_no_message_key_uses_status_exception(self) -> None:
        resp = _resp(403, {"status": 403, "title": "Forbidden"})

        exc = exception_for_response(resp)

        assert isinstance(exc, AuthorizationError)
        assert exc.problem_detail is not None

    def test_malformed_body_uses_status_exception(self) -> None:
        resp = _resp(500)

        exc = exception_for_response(resp)

        assert isinstance(exc, ServerError)
        assert "HTTP 500" in str(exc)

    def test_invalid_json_uses_status_exception(self) -> None:
        req = httpx.Request("GET", "/")
        resp = httpx.Response(400, content=b"not-json", request=req)

        exc = exception_for_response(resp)

        assert isinstance(exc, ValidationError)

    def test_5xx_with_no_body_returns_server_error(self) -> None:
        resp = _resp(503)

        exc = exception_for_response(resp)

        assert isinstance(exc, ServerError)

    @pytest.mark.parametrize(("status_code", "expected_class"), _STATUS_CASES)
    def test_no_problem_body_uses_status_exception(
        self, status_code: int, expected_class: type
    ) -> None:
        resp = _resp(status_code)

        exc = exception_for_response(resp)

        assert isinstance(exc, expected_class)
        assert f"HTTP {status_code}" in str(exc)

    @pytest.mark.parametrize(
        ("message_key", "status", "expected_class"), _MESSAGE_KEY_CASES
    )
    def test_all_known_message_keys_attach_problem_detail(
        self, message_key: str, status: int, expected_class: type
    ) -> None:
        resp = _resp(
            status, {"status": status, "properties": {"messageKey": message_key}}
        )

        exc = exception_for_response(resp)

        assert exc.problem_detail is not None
        assert exc.problem_detail.message_key == message_key


_VALIDATION_SUBCLASS_CASES = [
    pytest.param(InvalidLimitStepError, id="InvalidLimitStepError"),
    pytest.param(StopLimitTooLowError, id="StopLimitTooLowError"),
    pytest.param(
        MinimumInvestmentNotReachedError, id="MinimumInvestmentNotReachedError"
    ),
    pytest.param(PennyStockLimitRequiredError, id="PennyStockLimitRequiredError"),
    pytest.param(NumbersNotAllowedError, id="NumbersNotAllowedError"),
    pytest.param(TurboCertificateNotAllowedError, id="TurboCertificateNotAllowedError"),
    pytest.param(
        MinimumInvestmentExceedsBuyingPowerError,
        id="MinimumInvestmentExceedsBuyingPowerError",
    ),
]


class TestUndeliverableSellRefusal:
    """One vendor condition, two 400 shapes, only one of them keyed.

    The keyed half already types correctly. The keyless half can only
    reach the parent class, and nothing pinned that until now: the
    keyless problem body was exercised at 403 alone, and 400 only
    through a bodiless or non-JSON response.
    """

    def test_keyless_refusal_stays_the_parent_validation_error(self) -> None:
        resp = _resp(400, _NO_HOLDING_REFUSAL)

        exc = exception_for_response(resp)

        assert exc.__class__ is ValidationError
        assert not isinstance(exc, InsufficientBalanceError)

    def test_keyless_refusal_leaves_the_problem_detail_readable(self) -> None:
        resp = _resp(400, _NO_HOLDING_REFUSAL)

        exc = exception_for_response(resp)

        assert exc.problem_detail is not None
        assert exc.problem_detail.title == "Order invalid"
        assert exc.problem_detail.detail == "Order not valid"
        assert exc.problem_detail.message_key is None

    def test_keyed_refusal_still_types_as_insufficient_balance(self) -> None:
        resp = _resp(400, _RESERVED_HOLDING_REFUSAL)

        exc = exception_for_response(resp)

        assert exc.__class__ is InsufficientBalanceError


class TestFailedLivePriceQuery:
    """The vendor's live-price refusal is not a caller-input failure.

    Observed against the sandbox on 2026-08-30 outside German trading
    hours, on the realtime pre-trade calculation. The ``instance`` member
    is dropped: it embeds the portfolio identifier.
    """

    def test_refusal_types_as_a_price_query_failure(self) -> None:
        resp = _resp(400, _FAILED_PRICE_QUERY_REFUSAL)

        exc = exception_for_response(resp)

        assert exc.__class__ is PriceQueryFailedError

    def test_refusal_is_not_a_validation_error(self) -> None:
        resp = _resp(400, _FAILED_PRICE_QUERY_REFUSAL)

        exc = exception_for_response(resp)

        assert not isinstance(exc, ValidationError)

    def test_refusal_keeps_its_problem_detail_readable(self) -> None:
        resp = _resp(400, _FAILED_PRICE_QUERY_REFUSAL)

        exc = exception_for_response(resp)

        assert exc.problem_detail is not None
        assert exc.problem_detail.title == "Kursabfrage fehlgeschlagen"
        assert exc.problem_detail.detail == "Bitte versuche es erneut"
        assert exc.problem_detail.message_key == "REQUEST_ERROR"


class TestNewValidationSubclasses:
    """New ValidationError subclasses must be catchable via except ValidationError."""

    @pytest.mark.parametrize("exc_class", _VALIDATION_SUBCLASS_CASES)
    def test_caught_by_except_validation_error(self, exc_class: type) -> None:
        with pytest.raises(ValidationError):
            raise exc_class()


class TestMappedExceptionCarriesTheWireStatus:
    """Every exception the mapping builds says which status was on the wire."""

    @pytest.mark.parametrize(
        ("message_key", "status", "expected_class"), _MESSAGE_KEY_CASES
    )
    def test_keyed_refusal_carries_the_response_status(
        self, message_key: str, status: int, expected_class: type
    ) -> None:
        resp = _resp(
            status, {"status": status, "properties": {"messageKey": message_key}}
        )

        exc = exception_for_response(resp)

        assert exc.__class__ is expected_class
        assert exc.status_code == status

    @pytest.mark.parametrize(("status_code", "expected_class"), _STATUS_CASES)
    def test_status_derived_class_with_a_problem_body_carries_the_status(
        self, status_code: int, expected_class: type
    ) -> None:
        resp = _resp(status_code, {"status": status_code, "title": "t"})

        exc = exception_for_response(resp)

        assert isinstance(exc, expected_class)
        assert exc.problem_detail is not None
        assert exc.status_code == status_code

    @pytest.mark.parametrize(("status_code", "expected_class"), _STATUS_CASES)
    def test_status_derived_class_without_a_problem_body_carries_the_status(
        self, status_code: int, expected_class: type
    ) -> None:
        resp = _resp(status_code)

        exc = exception_for_response(resp)

        assert isinstance(exc, expected_class)
        assert exc.problem_detail is None
        assert exc.status_code == status_code

    @pytest.mark.parametrize(("status_code", "expected_class"), _STATUS_CASES)
    def test_status_only_builder_carries_its_status(
        self, status_code: int, expected_class: type
    ) -> None:
        exc = exception_for_status(status_code)

        assert isinstance(exc, expected_class)
        assert exc.status_code == status_code

    def test_5xx_gateway_page_carries_the_status(self) -> None:
        request = httpx.Request("GET", "/")
        resp = httpx.Response(502, text="<html>Bad Gateway</html>", request=request)

        exc = exception_for_response(resp)

        assert isinstance(exc, ServerError)
        assert exc.problem_detail is None
        assert exc.status_code == 502

    def test_5xx_with_an_unread_body_carries_the_status(self) -> None:
        request = httpx.Request("GET", "https://api.test/resource")
        resp = httpx.Response(503, content=iter([b'{"status": 503}']), request=request)
        resp.close()

        exc = exception_for_response(resp)

        assert isinstance(exc, ServerError)
        assert exc.problem_detail is None
        assert exc.status_code == 503

    def test_keyed_refusal_on_a_5xx_keeps_the_server_side_status(self) -> None:
        resp = _resp(
            500, {"status": 500, "properties": {"messageKey": "REQUEST_ERROR"}}
        )

        exc = exception_for_response(resp)

        assert exc.__class__ is PriceQueryFailedError
        assert exc.status_code == 500

    def test_wire_status_wins_over_the_status_the_document_claims(self) -> None:
        resp = _resp(502, {"status": 500, "title": "Internal Server Error"})

        exc = exception_for_response(resp)

        assert exc.status_code == 502
        assert exc.problem_detail is not None
        assert exc.problem_detail.status == 500
