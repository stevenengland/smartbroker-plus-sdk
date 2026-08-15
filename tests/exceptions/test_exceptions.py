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
    MinimumInvestmentExceedsBuyingPowerError,
    MinimumInvestmentNotReachedError,
    NotFoundError,
    NumbersNotAllowedError,
)
from smartbroker_plus_sdk.exceptions import (
    OrderRejectedError,
    PennyStockLimitRequiredError,
    RetryExhaustedError,
    ServerError,
    StopLimitTooLowError,
    TurboCertificateNotAllowedError,
)
from smartbroker_plus_sdk.exceptions import (
    NetworkError,
    ResponseParseError,
    SmartbrokerApiError,
    TwoFactorError,
    ValidationError,
)
from smartbroker_plus_sdk._exceptions import map_message_key_to_exception
from smartbroker_plus_sdk import ProblemDetail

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
    ServerError,
    TwoFactorError,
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
        ],
    )
    def test_validation_subclass_inheritance(
        self, exc_class: type[SmartbrokerApiError], parent: type[SmartbrokerApiError]
    ) -> None:
        assert issubclass(exc_class, parent)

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

        assert error.status_code == 200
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


class TestMapMessageKeyToException:
    @pytest.mark.parametrize(
        ("message_key", "expected_class"),
        [
            ("ORDER_REJECTED", OrderRejectedError),
            ("INSUFFICIENT_BALANCE", InsufficientBalanceError),
            ("BUYINGPOWER_EXCEEDED", BuyingPowerExceededError),
            ("FALSELIMITSTEP", InvalidLimitStepError),
            ("FALSELIMITSTEP_TRAILSTOP", InvalidLimitStepError),
            ("STOPLIMIT_LOW", StopLimitTooLowError),
            ("MININVAMT_NOTREACHED", MinimumInvestmentNotReachedError),
            ("PENNYSTOCKS_MANDATORYLIMIT", PennyStockLimitRequiredError),
            ("NUMBERS_NOT_ALLOWED", NumbersNotAllowedError),
            ("TURBOCERTIFICATE_NOT_ALLOWED", TurboCertificateNotAllowedError),
            ("MININVAMOUNT_EXCEEDS_BP", MinimumInvestmentExceedsBuyingPowerError),
            ("ASSET_NOT_FOUND", NotFoundError),
        ],
        ids=lambda v: v if isinstance(v, str) else v.__name__,
    )
    def test_documented_key_maps_to_correct_exception(
        self, message_key: str, expected_class: type[SmartbrokerApiError]
    ) -> None:
        assert map_message_key_to_exception(message_key) is expected_class

    def test_unknown_key_returns_validation_error(self) -> None:
        assert map_message_key_to_exception("SOME_UNKNOWN_KEY") is ValidationError
