"""Tests for the retry policy."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import pytest

from smartbroker_plus_sdk._transport._retry import RetryPolicy


class TestRetryPolicyConstruction:
    """A policy's retry count is never negative."""

    def test_negative_retry_count_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="max_retries must not be negative"):
            RetryPolicy(max_retries=-1)

    def test_zero_retries_is_still_a_legal_policy(self) -> None:
        assert RetryPolicy(max_retries=0).max_retries == 0
