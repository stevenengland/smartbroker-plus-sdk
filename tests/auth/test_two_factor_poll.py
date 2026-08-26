"""State-machine tests for the 2FA poll flow.

Pure tests — no httpx, no mockito. Drive the generator directly and
assert the emitted action sequence for each canned status scenario.
"""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

import time

import pytest
from mockito import when

from smartbroker_plus_sdk._auth._two_factor_poll import (
    Poll,
    Return,
    Sleep,
    classify_create_result,
    poll_flow,
    validate_poll_args,
)
from smartbroker_plus_sdk import ApprovalRequiredError, Token, TokenStatus
from smartbroker_plus_sdk.exceptions import (
    TwoFactorApprovalTimeoutError,
    TwoFactorCause,
    TwoFactorError,
    TwoFactorTokenExpiredError,
)

_TOKEN_ID = "tok-1"


def _future_token(token_id: str = _TOKEN_ID, *, exp_offset: int = 600) -> Token:
    return Token(
        id=token_id,
        profileId="profile-1",
        status=TokenStatus.PENDING,
        iat=int(time.time()),
        exp=int(time.time()) + exp_offset,
    )


def _expired_token(token_id: str = _TOKEN_ID) -> Token:
    return Token(
        id=token_id,
        profileId="profile-1",
        status=TokenStatus.PENDING,
        iat=int(time.time()) - 100,
        exp=int(time.time()) - 10,
    )


class TestValidatePollArgs:
    """validate_poll_args rejects non-positive interval or timeout."""

    @pytest.mark.parametrize(
        ("interval", "timeout", "match"),
        [
            pytest.param(
                -1, 10, "poll_interval must be positive", id="negative-interval"
            ),
            pytest.param(0, 10, "poll_interval must be positive", id="zero-interval"),
            pytest.param(1, -1, "timeout must be positive", id="negative-timeout"),
            pytest.param(1, 0, "timeout must be positive", id="zero-timeout"),
        ],
    )
    def test_raises_on_invalid(
        self, interval: float, timeout: float, match: str
    ) -> None:
        with pytest.raises(TwoFactorError, match=match) as excinfo:
            validate_poll_args(interval, timeout)
        assert excinfo.value.cause is TwoFactorCause.INVALID_ARGUMENT

    def test_accepts_positive(self) -> None:
        validate_poll_args(0.1, 10.0)


class TestPollFlowHappyPath:
    """poll_flow emits the expected action sequence on APPROVED."""

    def test_immediate_approval(self) -> None:
        gen = poll_flow(_future_token(), poll_interval=1, timeout=10)
        assert next(gen) == Poll(_TOKEN_ID)
        assert gen.send(TokenStatus.APPROVED) == Return(_TOKEN_ID)

    def test_pending_then_approved(self) -> None:
        gen = poll_flow(_future_token(), poll_interval=0.5, timeout=10)
        actions: list[object] = [next(gen)]
        actions.append(gen.send(TokenStatus.PENDING))
        actions.append(gen.send(None))
        actions.append(gen.send(TokenStatus.APPROVED))
        assert actions == [
            Poll(_TOKEN_ID),
            Sleep(0.5),
            Poll(_TOKEN_ID),
            Return(_TOKEN_ID),
        ]

    def test_multiple_pending_then_approved(self) -> None:
        gen = poll_flow(_future_token(), poll_interval=2.0, timeout=60)
        actions: list[object] = [next(gen)]
        for status in (TokenStatus.PENDING, TokenStatus.PENDING, TokenStatus.APPROVED):
            actions.append(gen.send(status))
            if isinstance(actions[-1], Return):
                break
            actions.append(gen.send(None))
        assert actions == [
            Poll(_TOKEN_ID),
            Sleep(2.0),
            Poll(_TOKEN_ID),
            Sleep(2.0),
            Poll(_TOKEN_ID),
            Return(_TOKEN_ID),
        ]


class TestPollFlowRejection:
    """Terminal non-APPROVED statuses raise bare TwoFactorError."""

    @pytest.mark.parametrize(
        "status",
        [TokenStatus.INVALIDATED, TokenStatus.GRACE_PERIOD],
        ids=["invalidated", "grace-period"],
    )
    def test_raises_on_terminal_status(self, status: TokenStatus) -> None:
        gen = poll_flow(_future_token(), poll_interval=1, timeout=10)
        assert next(gen) == Poll(_TOKEN_ID)
        with pytest.raises(TwoFactorError, match="rejected") as excinfo:
            gen.send(status)
        assert not isinstance(excinfo.value, TwoFactorApprovalTimeoutError)
        assert excinfo.value.cause is TwoFactorCause.TOKEN_REJECTED


class TestPollFlowExpiry:
    """Token-expiry check runs before each Poll."""

    def test_raises_on_expired_before_first_poll(self) -> None:
        gen = poll_flow(_expired_token(), poll_interval=1, timeout=10)
        with pytest.raises(TwoFactorTokenExpiredError, match="expired"):
            next(gen)


class TestPollFlowInjectedNow:
    """Injected now drives the token-expiry check; default stays wall clock."""

    def test_injected_now_past_exp_raises_expired(self) -> None:
        token = _future_token(exp_offset=600)
        gen = poll_flow(
            token, poll_interval=1, timeout=10, now=lambda: float(token.exp) + 1.0
        )
        with pytest.raises(TwoFactorTokenExpiredError, match="expired"):
            next(gen)

    def test_injected_now_before_exp_allows_poll(self) -> None:
        token = _future_token(exp_offset=600)
        gen = poll_flow(
            token, poll_interval=1, timeout=10, now=lambda: float(token.exp) - 100.0
        )
        assert next(gen) == Poll(_TOKEN_ID)


class TestPollFlowTimeout:
    """Deadline check runs before each Poll and raises when exceeded."""

    def test_raises_on_timeout_before_first_poll(self) -> None:
        when(time).monotonic().thenReturn(0, 11.0)
        gen = poll_flow(_future_token(), poll_interval=1, timeout=10)
        with pytest.raises(TwoFactorApprovalTimeoutError, match="timed out"):
            next(gen)

    def test_raises_on_timeout_after_pending(self) -> None:
        when(time).monotonic().thenReturn(0, 1.0, 99.0)
        gen = poll_flow(_future_token(), poll_interval=1, timeout=10)
        assert next(gen) == Poll(_TOKEN_ID)
        assert gen.send(TokenStatus.PENDING) == Sleep(1.0)
        with pytest.raises(TwoFactorApprovalTimeoutError, match="timed out"):
            gen.send(None)

    def test_timeout_still_catchable_as_two_factor_error(self) -> None:
        when(time).monotonic().thenReturn(0, 11.0)
        gen = poll_flow(_future_token(), poll_interval=1, timeout=10)
        with pytest.raises(TwoFactorError, match="timed out"):
            next(gen)


class TestPollFlowArgs:
    """poll_flow validates eagerly (before any yield)."""

    @pytest.mark.parametrize(
        ("interval", "timeout", "match"),
        [
            pytest.param(
                -1, 10, "poll_interval must be positive", id="negative-interval"
            ),
            pytest.param(0, 10, "poll_interval must be positive", id="zero-interval"),
            pytest.param(1, -1, "timeout must be positive", id="negative-timeout"),
            pytest.param(1, 0, "timeout must be positive", id="zero-timeout"),
        ],
    )
    def test_raises_on_invalid_args(
        self, interval: float, timeout: float, match: str
    ) -> None:
        with pytest.raises(TwoFactorError, match=match) as excinfo:
            poll_flow(_future_token(), poll_interval=interval, timeout=timeout)
        assert excinfo.value.cause is TwoFactorCause.INVALID_ARGUMENT


class TestPollFlowMissingId:
    """A token without an id cannot be polled."""

    def test_raises_on_missing_token_id(self) -> None:
        token = Token(
            id=None,
            profileId="profile-1",
            status=TokenStatus.PENDING,
            iat=int(time.time()),
            exp=int(time.time()) + 600,
        )
        with pytest.raises(TwoFactorError, match="no token ID") as excinfo:
            poll_flow(token, poll_interval=1, timeout=10)
        assert excinfo.value.cause is TwoFactorCause.NO_TOKEN_ID


class TestClassifyCreateResult:
    """Pure classification of the create-token result (no mocking, no I/O)."""

    def test_returns_token_when_no_approval_is_required(self) -> None:
        token = _future_token("minted")

        assert classify_create_result(token) is token

    def test_raises_two_factor_error_on_approval_required(self) -> None:
        approval = ApprovalRequiredError(token=_future_token("needs-approval"))

        with pytest.raises(TwoFactorError) as excinfo:
            classify_create_result(approval)

        assert excinfo.value.cause is TwoFactorCause.DEVICE_APPROVAL_REQUIRED
