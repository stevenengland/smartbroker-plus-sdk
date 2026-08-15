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
from smartbroker_plus_sdk.exceptions import TurboCertificateNotAllowedError
from smartbroker_plus_sdk._error_mapping import (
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


class TestNewValidationSubclasses:
    """New ValidationError subclasses must be catchable via except ValidationError."""

    @pytest.mark.parametrize("exc_class", _VALIDATION_SUBCLASS_CASES)
    def test_caught_by_except_validation_error(self, exc_class: type) -> None:
        with pytest.raises(ValidationError):
            raise exc_class()
