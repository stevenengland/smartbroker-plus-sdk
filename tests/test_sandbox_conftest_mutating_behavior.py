"""Unit tests for mutating-tier conftest helpers in ``tests/sandbox/conftest.py``.

Black-box checks: each helper is a top-level pure function callable from
tests without spinning up pytest fixtures. Covers env-gating
(``_require_mutating_portfolio_id``), run-id resolution
(``_resolve_run_id``) and run-id logging (``_log_run_id``).
"""

from __future__ import annotations

import logging

import pytest

from tests.sandbox import conftest as sb


class TestRequireMutatingPortfolioId:
    def test_require_mutating_portfolio_id_raises_when_unset(self) -> None:
        with pytest.raises(pytest.UsageError, match="SB_SANDBOX_MUTATING_PORTFOLIO_ID"):
            sb._require_mutating_portfolio_id(env={})

    def test_require_mutating_portfolio_id_returns_value_when_set(self) -> None:
        got = sb._require_mutating_portfolio_id(
            env={"SB_SANDBOX_MUTATING_PORTFOLIO_ID": "P-MUT"},
        )
        assert got == "P-MUT"

    def test_require_mutating_portfolio_id_accepts_readonly_value(self) -> None:
        """Sharing the readonly portfolio id is a valid configuration."""
        got = sb._require_mutating_portfolio_id(
            env={"SB_SANDBOX_MUTATING_PORTFOLIO_ID": "P-RO"},
        )
        assert got == "P-RO"


class TestResolveRunId:
    def test_resolve_run_id_returns_env_value_when_set(self) -> None:
        assert sb._resolve_run_id(env={"SB_SANDBOX_RUN_ID": "ci-42"}) == "ci-42"

    def test_resolve_run_id_generates_short_uuid_when_unset(self) -> None:
        value = sb._resolve_run_id(env={})
        assert isinstance(value, str)
        assert len(value) == 8
        assert all(c in "0123456789abcdef" for c in value)


class TestLogRunId:
    def test_log_run_id_emits_canonical_line(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            sb._log_run_id("abc12345", logging.getLogger("sandbox.mutating"))
        assert any("SB_SANDBOX_RUN_ID=abc12345" in r.message for r in caplog.records)
