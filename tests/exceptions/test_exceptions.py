"""Tests for the SDK exception hierarchy."""

from typing import Union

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
    PriceQueryFailedError,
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
from smartbroker_plus_sdk.exceptions import (
    InteractiveApprovalRequired,
    TwoFactorApprovalTimeoutError,
    TwoFactorAuthFailedError,
    TwoFactorCause,
    TwoFactorTokenExpiredError,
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
    PriceQueryFailedError,
    ServerError,
    TwoFactorError,
    RetryExhaustedError,
    NetworkError,
    ResponseParseError,
)

# Every member pins its own cause as a default, so each is callable with
# nothing but a message — which the cause-requiring base class is not.
PinnedCauseError = Union[
    type[TwoFactorTokenExpiredError],
    type[TwoFactorApprovalTimeoutError],
    type[TwoFactorAuthFailedError],
    type[InteractiveApprovalRequired],
]

# The one roster of the 2FA hierarchy: catchability, default pinning and
# cause overrides all parametrize over it, so a new subclass cannot reach
# one of those and miss the others.
_TWO_FACTOR_SUBCLASSES: list[PinnedCauseError] = [
    TwoFactorTokenExpiredError,
    TwoFactorApprovalTimeoutError,
    TwoFactorAuthFailedError,
    InteractiveApprovalRequired,
]

_TWO_FACTOR_SUBCLASS_IDS = [exc.__name__ for exc in _TWO_FACTOR_SUBCLASSES]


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
            ("REQUEST_ERROR", PriceQueryFailedError),
        ],
        ids=lambda v: v if isinstance(v, str) else v.__name__,
    )
    def test_documented_key_maps_to_correct_exception(
        self, message_key: str, expected_class: type[SmartbrokerApiError]
    ) -> None:
        assert map_message_key_to_exception(message_key) is expected_class

    def test_unknown_key_returns_validation_error(self) -> None:
        assert map_message_key_to_exception("SOME_UNKNOWN_KEY") is ValidationError


def _construct_from_message_alone(exc_class: type[SmartbrokerApiError]) -> None:
    """Construct through the base signature, the way the error factory does."""
    exc_class("no cause named")


def _construct_with_positional_detail(
    exc_class: type[SmartbrokerApiError], detail: ProblemDetail
) -> None:
    """Pass the problem detail positionally, as the base signature allows."""
    exc_class("2FA token rejected", detail)


class TestTwoFactorErrorCause:
    """The 2FA hierarchy classifies its reason through a typed attribute."""

    def test_construction_without_a_cause_is_rejected(self) -> None:
        with pytest.raises(TypeError):
            _construct_from_message_alone(TwoFactorError)

    def test_named_cause_is_carried_on_the_error(self) -> None:
        error = TwoFactorError(
            "Device-bound token requires approval",
            cause=TwoFactorCause.DEVICE_APPROVAL_REQUIRED,
        )

        assert error.cause is TwoFactorCause.DEVICE_APPROVAL_REQUIRED

    @pytest.mark.parametrize(
        ("exc_class", "expected_cause"),
        zip(
            _TWO_FACTOR_SUBCLASSES,
            [
                TwoFactorCause.TOKEN_EXPIRED,
                TwoFactorCause.APPROVAL_TIMEOUT,
                TwoFactorCause.AUTH_FAILED,
                TwoFactorCause.INTERACTIVE_APPROVAL_REQUIRED,
            ],
        ),
        ids=_TWO_FACTOR_SUBCLASS_IDS,
    )
    def test_subclass_pins_its_own_cause_by_default(
        self, exc_class: PinnedCauseError, expected_cause: TwoFactorCause
    ) -> None:
        assert exc_class("boom").cause is expected_cause

    @pytest.mark.parametrize(
        "exc_class", _TWO_FACTOR_SUBCLASSES, ids=_TWO_FACTOR_SUBCLASS_IDS
    )
    def test_a_pinned_subclass_cause_is_still_overridable(
        self, exc_class: PinnedCauseError
    ) -> None:
        error = exc_class("boom", cause=TwoFactorCause.UNKNOWN)

        assert error.cause is TwoFactorCause.UNKNOWN

    def test_problem_detail_is_carried_when_named(self) -> None:
        detail = ProblemDetail(title="rejected", status=401)

        error = TwoFactorError(
            "2FA token rejected",
            cause=TwoFactorCause.TOKEN_REJECTED,
            problem_detail=detail,
        )

        assert error.problem_detail is detail

    def test_problem_detail_is_no_longer_positional(self) -> None:
        detail = ProblemDetail(title="rejected", status=401)

        with pytest.raises(TypeError):
            _construct_with_positional_detail(TwoFactorError, detail)


class TestTwoFactorCatchability:
    """Adding a cause does not disturb the catch surface callers rely on."""

    @pytest.mark.parametrize(
        "exc_class",
        _TWO_FACTOR_SUBCLASSES,
        ids=_TWO_FACTOR_SUBCLASS_IDS,
    )
    def test_subclass_is_caught_by_the_base(self, exc_class: PinnedCauseError) -> None:
        with pytest.raises(TwoFactorError):
            raise exc_class("boom")

    @pytest.mark.parametrize(
        "exc_class",
        _TWO_FACTOR_SUBCLASSES,
        ids=_TWO_FACTOR_SUBCLASS_IDS,
    )
    def test_subclass_is_caught_by_its_own_name(
        self, exc_class: PinnedCauseError
    ) -> None:
        with pytest.raises(exc_class):
            raise exc_class("boom")
