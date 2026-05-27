"""End-to-end tests for the configuration-vs-parse-error panel split.

Covers the two behavior ACs of #437:

* AC1: With an active credential but no environment configured (no
  ``--env`` / ``SMARTBROKER_ENV`` and no persisted preference), running
  a command renders the ``Configuration Error`` Rich panel and exits 2.
  No ``Usage:`` block precedes the error.
* AC2: With ``--env=garbage``, the parse-time callback still raises
  ``typer.BadParameter`` so Click's standard ``Invalid value for
  '--env'`` panel is rendered and the exit code remains 2.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from smartbroker_plus_sdk._auth._active_credential._active_credential import (
    ActiveCredential,
)
from smartbroker_plus_sdk._auth._active_credential._active_credential_store import (
    ActiveCredentialStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._app import app

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "test-client"
_ACCOUNT_KEY = f"{_BASE_URL}|{_CLIENT_ID}"


def _seed_active_credential_without_env(cache_dir: Path) -> None:
    """Seed an active credential with NO env preference persisted."""
    cache = FileTokenCache(cache_dir)
    cache.save(
        _ACCOUNT_KEY,
        CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=time.time() + 3600,
        ),
    )
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))


class TestConfigurationErrorPanel:
    """AC1: missing-config renders the Configuration Error Rich panel."""

    def test_missing_env_renders_configuration_error_panel(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _seed_active_credential_without_env(tmp_path)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "orders",
                "list",
                "--portfolio",
                "1234567",
            ],
        )

        assert result.exit_code == 2
        assert "Configuration Error" in result.output
        assert "No environment configured" in result.output
        assert "sbplus auth login" in result.output

    def test_missing_env_has_no_usage_block(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _seed_active_credential_without_env(tmp_path)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "orders",
                "list",
                "--portfolio",
                "1234567",
            ],
        )

        assert "Usage:" not in result.output


class TestParseErrorPanel:
    """AC2: --env=garbage still surfaces Click's BadParameter panel."""

    def test_garbage_env_renders_click_bad_parameter_panel(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--env",
                "garbage",
                "orders",
                "list",
                "--portfolio",
                "1234567",
            ],
        )

        assert result.exit_code == 2
        assert "Invalid value for '--env'" in result.output
        assert "'garbage' is not a valid environment" in result.output
        assert "Configuration Error" not in result.output
