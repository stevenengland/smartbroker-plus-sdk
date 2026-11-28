"""Unit tests for sandbox conftest skip guards and skip-not-fail mechanism.

Verifies that credentials are checked with a bootstrap hint and that
reachability failures propagate as skips to downstream tier tests.
"""

from __future__ import annotations

from typing import cast

import pytest

import tests.sandbox.conftest as sandbox_conftest


class _FakeReachabilityItem:
    name = "test_token_mint"

    def get_closest_marker(self, name: str) -> object:
        return True if name == "sandbox_reachability" else None


class _FakeNonReachabilityItem:
    name = "test_some_readonly"

    def get_closest_marker(self, name: str) -> object:
        return False


class _FakeCallInfo:
    excinfo: object = "exception info"

    def __init__(self, when: str = "call") -> None:
        self.when = when


class _FakeReadonlyNode:
    def get_closest_marker(self, name: str) -> object:
        return True if name == "sandbox_readonly" else None


class _FakeMutatingNode:
    def get_closest_marker(self, name: str) -> object:
        return True if name == "sandbox_mutating" else None


class _FakeNoMarkerNode:
    def get_closest_marker(self, name: str) -> object:
        return False


class _FakeRequest:
    def __init__(self, node: object) -> None:
        self.node = node


class TestCredentialsGuard:
    def test_check_sandbox_credentials_skips_when_client_id_missing(self, monkeypatch):
        monkeypatch.delenv("SB_SANDBOX_CLIENT_ID", raising=False)
        monkeypatch.delenv("SB_SANDBOX_CLIENT_SECRET", raising=False)

        with pytest.raises(pytest.skip.Exception) as exc_info:
            sandbox_conftest._check_sandbox_credentials()

        skip_msg = str(exc_info.value)
        assert "SB_SANDBOX_CLIENT_ID" in skip_msg
        assert "tools.sandbox_login" in skip_msg

    def test_check_sandbox_credentials_skips_when_client_secret_missing(
        self, monkeypatch
    ):
        monkeypatch.setenv("SB_SANDBOX_CLIENT_ID", "some-id")
        monkeypatch.delenv("SB_SANDBOX_CLIENT_SECRET", raising=False)

        with pytest.raises(pytest.skip.Exception) as exc_info:
            sandbox_conftest._check_sandbox_credentials()

        assert "SB_SANDBOX_CLIENT_SECRET" in str(exc_info.value)

    def test_check_sandbox_credentials_returns_values_when_set(self, monkeypatch):
        monkeypatch.setenv("SB_SANDBOX_CLIENT_ID", "my-client")
        monkeypatch.setenv("SB_SANDBOX_CLIENT_SECRET", "my-secret")

        client_id, client_secret = sandbox_conftest._check_sandbox_credentials()

        assert client_id == "my-client"
        assert client_secret == "my-secret"


class TestSkipNotFail:
    def test_reachability_failure_sentinel_exists(self):
        assert hasattr(sandbox_conftest, "_reachability_failure")
        assert isinstance(sandbox_conftest._reachability_failure, dict)

    def test_hook_records_failure_for_reachability_test(self, monkeypatch):
        monkeypatch.setitem(sandbox_conftest._reachability_failure, "cause", None)

        sandbox_conftest.pytest_runtest_makereport(
            cast("pytest.Item", _FakeReachabilityItem()),
            cast("pytest.CallInfo[None]", _FakeCallInfo(when="call")),
        )

        assert sandbox_conftest._reachability_failure["cause"] == "test_token_mint"

    def test_hook_ignores_non_reachability_test_failures(self, monkeypatch):
        monkeypatch.setitem(sandbox_conftest._reachability_failure, "cause", None)

        sandbox_conftest.pytest_runtest_makereport(
            cast("pytest.Item", _FakeNonReachabilityItem()),
            cast("pytest.CallInfo[None]", _FakeCallInfo(when="call")),
        )

        assert sandbox_conftest._reachability_failure["cause"] is None

    def test_hook_ignores_non_call_phases(self, monkeypatch):
        monkeypatch.setitem(sandbox_conftest._reachability_failure, "cause", None)

        sandbox_conftest.pytest_runtest_makereport(
            cast("pytest.Item", _FakeReachabilityItem()),
            cast("pytest.CallInfo[None]", _FakeCallInfo(when="setup")),
        )

        assert sandbox_conftest._reachability_failure["cause"] is None

    def test_skip_reason_for_readonly_when_reachability_failed(self, monkeypatch):
        monkeypatch.setitem(
            sandbox_conftest._reachability_failure, "cause", "test_token_mint"
        )

        reason = sandbox_conftest._reachability_skip_reason(
            cast("pytest.FixtureRequest", _FakeRequest(_FakeReadonlyNode()))
        )

        assert reason == "reachability failed: test_token_mint"

    def test_skip_reason_for_mutating_when_reachability_failed(self, monkeypatch):
        monkeypatch.setitem(
            sandbox_conftest._reachability_failure, "cause", "test_portfolios_decode"
        )

        reason = sandbox_conftest._reachability_skip_reason(
            cast("pytest.FixtureRequest", _FakeRequest(_FakeMutatingNode()))
        )

        assert reason == "reachability failed: test_portfolios_decode"

    def test_skip_reason_is_none_when_no_reachability_failure(self, monkeypatch):
        monkeypatch.setitem(sandbox_conftest._reachability_failure, "cause", None)

        reason = sandbox_conftest._reachability_skip_reason(
            cast("pytest.FixtureRequest", _FakeRequest(_FakeReadonlyNode()))
        )

        assert reason is None

    def test_skip_reason_is_none_for_non_downstream_tier(self, monkeypatch):
        monkeypatch.setitem(
            sandbox_conftest._reachability_failure, "cause", "test_token_mint"
        )

        reason = sandbox_conftest._reachability_skip_reason(
            cast("pytest.FixtureRequest", _FakeRequest(_FakeNoMarkerNode()))
        )

        assert reason is None


class _FakeMarkerItem:
    def __init__(self) -> None:
        self.markers: list[object] = []

    def add_marker(self, marker: object) -> None:
        self.markers.append(marker)


class TestSandboxMarkers:
    def test_timeout_marker_is_func_only(self, monkeypatch):
        """The per-test 60s timeout is scoped func_only so a session
        fixture (which may fall back to an in-process browser login that
        waits for the operator) runs setup uncapped instead of being killed
        at 60s."""
        # mockito.patch wraps non-callable module attrs; monkeypatch needed.
        attr = "_env_absent"
        monkeypatch.setattr(sandbox_conftest, attr, False)  # mockito-allow: module attr
        item = _FakeMarkerItem()

        sandbox_conftest._apply_sandbox_markers(cast("pytest.Item", item), "mutating")

        timeout_markers = [
            m
            for m in item.markers
            if isinstance(m, pytest.MarkDecorator) and m.name == "timeout"
        ]
        assert len(timeout_markers) == 1
        assert timeout_markers[0].kwargs.get("func_only") is True

    def test_mutating_tier_gets_the_longer_per_test_timeout(self, monkeypatch):
        """A mutating round trip outlives the read-only budget.

        BUY, settle poll, resting place, cancel and flatten add up on
        their own; a sandbox call that stalls near the client timeout
        would push a legitimate test past the 60s cap.
        """
        attr = "_env_absent"
        monkeypatch.setattr(sandbox_conftest, attr, False)  # mockito-allow: module attr
        item = _FakeMarkerItem()

        sandbox_conftest._apply_sandbox_markers(cast("pytest.Item", item), "mutating")

        timeout_marker = next(
            m
            for m in item.markers
            if isinstance(m, pytest.MarkDecorator) and m.name == "timeout"
        )
        assert timeout_marker.args[0] == sandbox_conftest._MUTATING_TIMEOUT_S

    def test_readonly_tier_keeps_the_shorter_per_test_timeout(self, monkeypatch):
        attr = "_env_absent"
        monkeypatch.setattr(sandbox_conftest, attr, False)  # mockito-allow: module attr
        item = _FakeMarkerItem()

        sandbox_conftest._apply_sandbox_markers(cast("pytest.Item", item), "readonly")

        timeout_marker = next(
            m
            for m in item.markers
            if isinstance(m, pytest.MarkDecorator) and m.name == "timeout"
        )
        assert timeout_marker.args[0] == sandbox_conftest._DEFAULT_TIMEOUT_S
