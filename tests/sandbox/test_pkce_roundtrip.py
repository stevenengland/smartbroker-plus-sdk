"""Sandbox PKCE round-trip test.

Live round-trip test (TestPkceRoundtrip):
  Runs ``sbplus auth login --env=sand`` against the real Keycloak SAND
  instance into a temporary SMARTBROKER_CACHE_DIR: browser auth → code
  exchange → persisted session. Then reads the session back through
  ``sbplus auth status`` and the public FileTokenCache, and rotates it with
  ``sbplus auth refresh``.
  Requires: SB_SANDBOX_CLIENT_ID, SB_SANDBOX_CLIENT_SECRET env vars.
  Marker: sandbox_pkce_roundtrip (opt-in only; excluded from default runs).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from smartbroker_plus_sdk import CachedToken, FileTokenCache

# The CLI waits up to 300 s for the browser callback; leave room for the exchange.
_LOGIN_TIMEOUT_S = 330
# Login plus the status and refresh calls; the sandbox tier's 60 s default
# would kill the test while the operator is still in the browser.
_TEST_TIMEOUT_S = _LOGIN_TIMEOUT_S + 120

_skip_no_creds = pytest.mark.skipif(
    not os.environ.get("SB_SANDBOX_CLIENT_ID")
    or not os.environ.get("SB_SANDBOX_CLIENT_SECRET"),
    reason="SB_SANDBOX_CLIENT_ID or SB_SANDBOX_CLIENT_SECRET not set",
)


@pytest.mark.sandbox_pkce_roundtrip
@_skip_no_creds
class TestPkceRoundtrip:
    """Live ``sbplus auth login`` against Keycloak SAND into a fresh cache.

    Drives the browser login through the installed CLI, then checks the
    persisted session through ``sbplus auth status``, the public
    ``FileTokenCache`` and ``sbplus auth refresh``.
    """

    @pytest.mark.timeout(_TEST_TIMEOUT_S, func_only=True)
    def test_login_persists_a_refreshable_session(self, tmp_path: Path) -> None:
        cache_dir = tmp_path / "cache"

        login = _run_sbplus(
            _login_env(cache_dir), "auth", "login", "--env=sand", stdin="y\n\n"
        )
        assert login.returncode == 0, _describe(login)
        logged_in = _single_cached_token(cache_dir)
        assert logged_in.access_token
        assert logged_in.refresh_token

        status = _run_sbplus(_selector_env(cache_dir), "auth", "status")
        assert status.returncode == 0, _describe(status)
        assert "Refresh token: present" in status.stdout

        refresh = _run_sbplus(_selector_env(cache_dir), "auth", "refresh")
        assert refresh.returncode == 0, _describe(refresh)
        refreshed = _single_cached_token(cache_dir)
        assert refreshed.access_token
        assert refreshed.access_token != logged_in.access_token
        assert refreshed.refresh_token


def _selector_env(cache_dir: Path) -> dict[str, str]:
    """Environment for ``sbplus`` isolated to *cache_dir*.

    Every inherited ``SMARTBROKER_*`` variable is dropped so the operator's
    profile cannot point the run at a different cache or credential.
    ``auth status`` and ``auth refresh`` select by the active pointer and
    reject the login-only globals, so none are set here.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("SMARTBROKER_")
    }
    env.pop("FORCE_COLOR", None)
    env["NO_COLOR"] = "1"
    env["SMARTBROKER_CACHE_DIR"] = str(cache_dir)
    return env


def _login_env(cache_dir: Path) -> dict[str, str]:
    env = _selector_env(cache_dir)
    base_url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    if base_url:
        env["SMARTBROKER_BASE_URL"] = base_url
    env["SMARTBROKER_CLIENT_ID"] = os.environ["SB_SANDBOX_CLIENT_ID"]
    env["SMARTBROKER_CLIENT_SECRET"] = os.environ["SB_SANDBOX_CLIENT_SECRET"]
    return env


def _run_sbplus(
    env: dict[str, str], *args: str, stdin: str = ""
) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(
        ["sbplus", *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        timeout=_LOGIN_TIMEOUT_S,
        check=False,
        encoding="utf-8",
        errors="replace",
    )


def _single_cached_token(cache_dir: Path) -> CachedToken:
    cache = FileTokenCache(cache_dir)
    keys = cache.keys()
    assert len(keys) == 1, f"expected one cached credential, found {len(keys)}"
    token = cache.load(keys[0])
    assert token is not None
    return token


def _describe(result: "subprocess.CompletedProcess[str]") -> str:
    return (
        f"exit={result.returncode}\nstdout={result.stdout!r}\nstderr={result.stderr!r}"
    )
