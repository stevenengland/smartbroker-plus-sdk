"""Tests for tools/sandbox_target.py — what every sandbox consumer means by "sandbox"."""

from __future__ import annotations

from pathlib import Path

import pytest

from smartbroker_plus_sdk import Environment, resolve_environment
from tools import sandbox_target
from tools.sandbox_target import (
    is_sandbox_url,
    sandbox_cache_dir,
    scrubbed_environment,
    selector_variables,
    session_variables,
)

_DECLARED = resolve_environment(Environment.SAND)
_PROD = resolve_environment(Environment.PROD)

_VALUES = {
    "SB_SANDBOX_BASE_URL": _DECLARED.api_base_url,
    "SB_SANDBOX_CLIENT_ID": "fake-client",
    "SB_SANDBOX_CLIENT_SECRET": "fake-secret",  # pragma: allowlist secret
}


class TestIsSandboxUrl:
    @pytest.mark.parametrize(
        "url",
        [
            _DECLARED.api_base_url,
            f"{_DECLARED.api_base_url}/",
            _DECLARED.auth_url,
        ],
    )
    def test_declared_sandbox_origins_pass(self, url: str) -> None:
        assert is_sandbox_url(url)

    @pytest.mark.parametrize(
        "url",
        [
            pytest.param(_PROD.api_base_url, id="production"),
            pytest.param(_PROD.auth_url, id="production-auth"),
            pytest.param(
                _DECLARED.api_base_url.replace("https", "http"), id="plain-http"
            ),
            pytest.param("https://api.sand.example.test", id="look-alike-marker"),
            pytest.param("https://api.example.test/x.sand.y", id="marker-in-path"),
            pytest.param(
                _DECLARED.api_base_url.replace("https://", "https://user@"),
                id="user-info",
            ),
            pytest.param(f"{_DECLARED.api_base_url}:8443", id="other-port"),
            pytest.param("", id="empty"),
            pytest.param("not a url", id="not-a-url"),
        ],
    )
    def test_everything_else_fails(self, url: str) -> None:
        assert not is_sandbox_url(url)

    def test_an_approved_origin_passes(self) -> None:
        approved = frozenset({"https://auth.sandbox.example.test"})
        assert is_sandbox_url("https://auth.sandbox.example.test/realms/r", approved)
        assert not is_sandbox_url("http://auth.sandbox.example.test/realms/r", approved)

    def test_no_origin_is_approved_beyond_the_declared_ones(self) -> None:
        assert sandbox_target.APPROVED_ORIGINS == frozenset()


class TestSandboxCacheDir:
    def test_sits_below_the_operator_cache_directory(self, tmp_path: Path) -> None:
        environ = {"SMARTBROKER_CACHE_DIR": str(tmp_path)}
        assert sandbox_cache_dir(environ) == tmp_path / "sandbox"


class TestVariables:
    def test_scrub_drops_cli_variables_and_wire_logging(self) -> None:
        environ = {"PATH": "/bin", "SMARTBROKER_ENV": "prod", "SBP_LOG": "trace"}
        assert scrubbed_environment(environ) == {"PATH": "/bin"}

    def test_selectors_name_the_credential_and_default_to_the_sandbox(self) -> None:
        assert selector_variables(_VALUES) == {
            "SMARTBROKER_BASE_URL": _DECLARED.api_base_url,
            "SMARTBROKER_CLIENT_ID": "fake-client",
            "SMARTBROKER_ENV": "sand",
        }

    def test_selectors_carry_a_set_override_and_environment(self) -> None:
        values = {
            **_VALUES,
            "SB_SANDBOX_AUTH_BASE_URL": _DECLARED.auth_url,
            "SB_SANDBOX_ENV": "custom",
        }
        env = selector_variables(values)
        assert env["SMARTBROKER_AUTH_BASE_URL"] == _DECLARED.auth_url
        assert env["SMARTBROKER_ENV"] == "custom"

    def test_session_variables_skip_an_unset_portfolio_and_account(
        self, tmp_path: Path
    ) -> None:
        assert session_variables(_VALUES, tmp_path) == {
            "SMARTBROKER_CACHE_DIR": str(tmp_path),
            "SMARTBROKER_CLIENT_SECRET": "fake-secret",  # pragma: allowlist secret
        }

    def test_session_variables_carry_a_set_portfolio_and_account(
        self, tmp_path: Path
    ) -> None:
        values = {
            **_VALUES,
            "SB_SANDBOX_PORTFOLIO_ID": "p",
            "SB_SANDBOX_ACCOUNT_NUMBER": "a",
        }
        env = session_variables(values, tmp_path)
        assert env["SMARTBROKER_PORTFOLIO"] == "p"
        assert env["SMARTBROKER_ACCOUNT"] == "a"
