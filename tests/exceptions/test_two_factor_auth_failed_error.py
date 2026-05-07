"""Tests for TwoFactorAuthFailedError class hierarchy."""

from smartbroker_plus_sdk._exceptions import (
    TwoFactorAuthFailedError,
    TwoFactorError,
    TwoFactorTokenExpiredError,
)


class TestTwoFactorAuthFailedErrorHierarchy:
    def test_is_two_factor_error_subclass(self) -> None:
        assert issubclass(TwoFactorAuthFailedError, TwoFactorError)

    def test_is_not_two_factor_token_expired_error(self) -> None:
        assert not issubclass(TwoFactorAuthFailedError, TwoFactorTokenExpiredError)

    def test_is_instantiable(self) -> None:
        err = TwoFactorAuthFailedError("2FA rejected")
        assert "2FA rejected" in str(err)

    def test_catchable_as_two_factor_error(self) -> None:
        import pytest

        with pytest.raises(TwoFactorError):
            raise TwoFactorAuthFailedError("rejected")
