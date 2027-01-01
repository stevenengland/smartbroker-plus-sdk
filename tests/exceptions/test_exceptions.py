"""Tests for the SDK exception hierarchy."""

import pytest

from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    AuthorizationError,
    BuyingPowerExceededError,
    InsufficientBalanceError,
)
from smartbroker_plus_sdk.exceptions import (
    InvalidLimitStepError,
    MinimumInvestmentNotReachedError,
    NotFoundError,
    NumbersNotAllowedError,
)
from smartbroker_plus_sdk.exceptions import (
    MinimumInvestmentExceedsBuyingPowerError,
    TurboCertificateNotAllowedError,
)
from smartbroker_plus_sdk.exceptions import (
    OrderRejectedError,
    PennyStockLimitRequiredError,
    PriceQueryFailedError,
    RetryExhaustedError,
    ServerError,
    StopLimitTooLowError,
)
from smartbroker_plus_sdk.exceptions import (
    NetworkError,
    ResponseParseError,
    SmartbrokerApiError,
    ValidationError,
)
from smartbroker_plus_sdk import ProblemDetail
from smartbroker_plus_sdk.exceptions import SessionInvalidCause, SessionInvalidError

_ALL_EXCEPTION_SUBCLASSES = (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ValidationError,
    OrderRejectedError,
    InsufficientBalanceError,
    BuyingPowerExceededError,
    InvalidLimitStepError,
    StopLimitTooLowError,
    MinimumInvestmentNotReachedError,
    PennyStockLimitRequiredError,
    NumbersNotAllowedError,
    PriceQueryFailedError,
    ServerError,
    RetryExhaustedError,
    NetworkError,
    ResponseParseError,
)


class TestExceptionInheritance:
    @pytest.mark.parametrize(
        "exc_class",
        _ALL_EXCEPTION_SUBCLASSES,
        ids=[exc.__name__ for exc in _ALL_EXCEPTION_SUBCLASSES],
    )
    def test_all_exceptions_inherit_from_base(
        self, exc_class: type[SmartbrokerApiError]
    ) -> None:
        assert issubclass(exc_class, SmartbrokerApiError)

    @pytest.mark.parametrize(
        ("exc_class", "parent"),
        [
            (OrderRejectedError, ValidationError),
            (InsufficientBalanceError, ValidationError),
            (BuyingPowerExceededError, ValidationError),
            (InvalidLimitStepError, ValidationError),
            (StopLimitTooLowError, ValidationError),
            (MinimumInvestmentNotReachedError, ValidationError),
            (PennyStockLimitRequiredError, ValidationError),
            (NumbersNotAllowedError, ValidationError),
            (TurboCertificateNotAllowedError, ValidationError),
            (MinimumInvestmentExceedsBuyingPowerError, ValidationError),
        ],
        ids=[
            "OrderRejected",
            "InsufficientBalance",
            "BuyingPowerExceeded",
            "InvalidLimitStep",
            "StopLimitTooLow",
            "MinimumInvestmentNotReached",
            "PennyStockLimitRequired",
            "NumbersNotAllowed",
            "TurboCertificateNotAllowed",
            "MinimumInvestmentExceedsBuyingPower",
        ],
    )
    def test_validation_subclass_inheritance(
        self, exc_class: type[SmartbrokerApiError], parent: type[SmartbrokerApiError]
    ) -> None:
        assert issubclass(exc_class, parent)

    def test_a_failed_price_query_is_not_caller_input_error(self) -> None:
        assert not issubclass(PriceQueryFailedError, ValidationError)

    def test_base_is_exception(self) -> None:
        assert issubclass(SmartbrokerApiError, Exception)


class TestTransportAndParseMembers:
    """The two members that keep foreign exceptions off the public surface.

    Both sit directly under the base rather than under an existing
    member: nesting the parse member under ``ServerError`` would make a
    corrupt body retryable, and nesting the transport member under
    ``RetryExhaustedError`` would claim retries that were never spent.
    """

    @pytest.mark.parametrize(
        "exc_class",
        [NetworkError, ResponseParseError, RetryExhaustedError],
        ids=["NetworkError", "ResponseParseError", "RetryExhaustedError"],
    )
    def test_sits_directly_under_the_base(
        self, exc_class: type[SmartbrokerApiError]
    ) -> None:
        assert exc_class.__bases__ == (SmartbrokerApiError,)

    def test_parse_error_carries_the_status(self) -> None:
        error = ResponseParseError("unparseable body", status_code=200)

        status: int = error.status_code

        assert status == 200
        assert str(error) == "unparseable body"

    def test_network_error_is_retryable_by_default(self) -> None:
        assert NetworkError("connect failed").retryable is True

    def test_network_error_carries_a_deterministic_classification(self) -> None:
        error = NetworkError("unsupported protocol", retryable=False)

        assert error.retryable is False
        assert str(error) == "unsupported protocol"

    def test_parse_error_accepts_a_problem_detail(self) -> None:
        problem = ProblemDetail(status=200, title="Gateway page")
        error = ResponseParseError(status_code=200, problem_detail=problem)

        assert error.problem_detail is problem


class TestBaseExceptionCarriesProblemDetail:
    def test_stores_problem_detail(self) -> None:
        problem = ProblemDetail(status=400, title="Bad Request")
        error = SmartbrokerApiError(problem_detail=problem)

        assert error.problem_detail is problem
        assert problem.status == 400

    def test_default_problem_detail_is_none(self) -> None:
        error = SmartbrokerApiError()

        assert error.problem_detail is None

    def test_str_includes_title_and_detail(self) -> None:
        problem = ProblemDetail(
            status=400,
            title="Order abgelehnt",
            detail="Kontostand nicht ausreichend",
        )
        error = SmartbrokerApiError(problem_detail=problem)

        result = str(error)
        assert "Order abgelehnt" in result
        assert "Kontostand nicht ausreichend" in result

    def test_str_without_problem_detail(self) -> None:
        error = SmartbrokerApiError("custom message")

        assert "custom message" in str(error)

    def test_catchable_with_except_clause(self) -> None:
        problem = ProblemDetail(status=401)
        with pytest.raises(SmartbrokerApiError):
            raise AuthenticationError(problem_detail=problem)

    def test_str_includes_violations_suffix(self) -> None:
        problem = ProblemDetail(
            status=400,
            title="Request validation failed",
            properties={
                "violations": [
                    {"attribute": "isin", "message": "must not be blank"},
                    {"attribute": "units", "message": "must be positive"},
                ]
            },
        )
        error = SmartbrokerApiError(problem_detail=problem)

        result = str(error)
        assert "; violations: isin=must not be blank, units=must be positive" in result

    def test_str_no_violations_suffix_when_properties_absent(self) -> None:
        problem = ProblemDetail(status=400, title="Bad Request")
        error = SmartbrokerApiError(problem_detail=problem)

        assert "; violations:" not in str(error)

    def test_str_no_violations_suffix_when_violations_not_a_list(self) -> None:
        problem = ProblemDetail(
            status=400,
            title="Bad Request",
            properties={"violations": "not-a-list"},
        )
        error = SmartbrokerApiError(problem_detail=problem)

        assert "; violations:" not in str(error)

    def test_str_no_violations_suffix_when_entry_missing_attribute(self) -> None:
        problem = ProblemDetail(
            status=400,
            title="Bad Request",
            properties={"violations": [{"message": "only message, no attribute"}]},
        )
        error = SmartbrokerApiError(problem_detail=problem)

        assert "; violations:" not in str(error)

    def test_str_no_violations_suffix_when_entry_missing_message(self) -> None:
        problem = ProblemDetail(
            status=400,
            title="Bad Request",
            properties={"violations": [{"attribute": "isin"}]},
        )
        error = SmartbrokerApiError(problem_detail=problem)

        assert "; violations:" not in str(error)


class TestBaseExceptionExposesTheVendorKey:
    """The refusal identity is readable straight off the caught exception."""

    def test_keyed_refusal_exposes_its_vendor_key(self) -> None:
        problem = ProblemDetail(
            status=400,
            title="Kursabfrage fehlgeschlagen",
            properties={"messageKey": "REQUEST_ERROR"},
        )

        error = SmartbrokerApiError(problem_detail=problem)

        assert error.message_key == "REQUEST_ERROR"

    def test_keyed_refusal_exposes_its_vendor_key_through_a_subclass(self) -> None:
        problem = ProblemDetail(
            status=400,
            title="Order invalid",
            properties={"messageKey": "INSUFFICIENT_BALANCE"},
        )

        error: SmartbrokerApiError = InsufficientBalanceError(problem_detail=problem)

        assert error.message_key == "INSUFFICIENT_BALANCE"

    def test_keyless_refusal_exposes_no_vendor_key(self) -> None:
        problem = ProblemDetail(status=400, title="Order invalid")

        error = SmartbrokerApiError(problem_detail=problem)

        assert error.message_key is None

    def test_failure_without_a_problem_detail_exposes_no_vendor_key(self) -> None:
        error = SmartbrokerApiError("HTTP 400")

        assert error.message_key is None


def _construct_from_message_alone(exc_class: type[SmartbrokerApiError]) -> None:
    """Construct through the base signature, the way the error factory does."""
    exc_class("no cause named")


class TestBaseExceptionExposesTheWireStatus:
    """``status_code`` is the response's own status, or ``None`` without one."""

    @pytest.mark.parametrize(
        "error",
        [
            SmartbrokerApiError("no response"),
            NetworkError("connect failed"),
        ],
        ids=["base", "NetworkError"],
    )
    def test_status_defaults_to_none(self, error: SmartbrokerApiError) -> None:
        assert error.status_code is None

    def test_status_is_carried_when_named(self) -> None:
        error = ServerError("HTTP 503", status_code=503)

        assert error.status_code == 503
        assert str(error) == "HTTP 503"

    def test_status_is_not_read_from_the_problem_document(self) -> None:
        problem = ProblemDetail(status=500, title="Upstream")

        error = ServerError(problem_detail=problem)

        assert error.status_code is None
        assert problem.status == 500

    def test_session_invalid_error_exposes_the_status_beside_its_cause(
        self,
    ) -> None:
        error = SessionInvalidError(
            "invalid_grant: Session not active",
            cause=SessionInvalidCause.SERVER_SESSION_REVOKED,
            status_code=400,
        )

        assert error.status_code == 400
        assert error.cause is SessionInvalidCause.SERVER_SESSION_REVOKED

    def test_parse_error_still_requires_its_status(self) -> None:
        with pytest.raises(TypeError):
            _construct_from_message_alone(ResponseParseError)


class TestBaseExceptionCarriesResponseFacts:
    """The two response facts are keyword arguments, ``None`` when not named."""

    def test_both_default_to_none(self) -> None:
        error = SmartbrokerApiError("no response")

        assert error.response_content_type is None
        assert error.response_excerpt is None

    def test_both_are_carried_when_named(self) -> None:
        error = ServerError(
            "HTTP 502 (text/html)",
            response_content_type="text/html",
            response_excerpt="<not JSON, 3 bytes>",
        )

        assert error.response_content_type == "text/html"
        assert error.response_excerpt == "<not JSON, 3 bytes>"


class TestRetryExhaustedErrorCarriesTheFinalAttempt:
    """last_error is the final attempt's error; nothing is delegated."""

    def test_construction_without_a_final_error_is_rejected(self) -> None:
        with pytest.raises(TypeError):
            _construct_from_message_alone(RetryExhaustedError)

    def test_final_error_is_carried_on_the_error(self) -> None:
        final = ServerError("HTTP 503", status_code=503)

        error = RetryExhaustedError("All 3 retries exhausted", last_error=final)

        assert error.last_error is final
        assert str(error) == "All 3 retries exhausted"

    def test_nothing_is_delegated_from_the_final_error(self) -> None:
        problem = ProblemDetail(
            status=503,
            title="Unavailable",
            properties={"messageKey": "REQUEST_ERROR"},
        )
        final = ServerError(problem_detail=problem, status_code=503)

        error = RetryExhaustedError("All 3 retries exhausted", last_error=final)

        assert error.status_code is None
        assert error.message_key is None
        assert error.problem_detail is None
