"""Tests for the SDK exception hierarchy."""

import pytest

from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    AuthorizationError,
    BuyingPowerExceededError,
    InsufficientBalanceError,
)
from smartbroker_plus_api.exceptions import (
    InvalidLimitStepError,
    MinimumInvestmentNotReachedError,
    NotFoundError,
    NumbersNotAllowedError,
)
from smartbroker_plus_api.exceptions import (
    OrderRejectedError,
    PennyStockLimitRequiredError,
    RetryExhaustedError,
    ServerError,
    StopLimitTooLowError,
)
from smartbroker_plus_api.exceptions import (
    SmartbrokerApiError,
    TwoFactorError,
    ValidationError,
)
from smartbroker_plus_api._exceptions import map_message_key_to_exception
from smartbroker_plus_api._models._common import ProblemDetail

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
