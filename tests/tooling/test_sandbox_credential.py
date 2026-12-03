"""Tests for tools/sandbox_credential.py — the sandbox cache preflight.

The cache is written through the SDK's public stores, with the issuer in the
token row and a preferences file beside it, as ``sbplus auth login`` leaves
them, so the preflight reads exactly what a login leaves behind.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import pytest

from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    CachedToken,
    Environment,
    FileTokenCache,
    resolve_environment,
)
from tools.sandbox_credential import SandboxCredentialError, check_sandbox_cache

_DECLARED = resolve_environment(Environment.SAND)
BASE_URL = _DECLARED.api_base_url
AUTH_URL = _DECLARED.auth_url
CLIENT_ID = "sandbox-client"
KEY = f"{BASE_URL}|{CLIENT_ID}"


def _login(
    cache_dir: Path,
    key: str = KEY,
    environment: Optional[str] = "sand",
    auth_base_override: Optional[str] = None,
    *,
    issuer_in_token: bool = True,
) -> None:
    """Leave the cache as ``sbplus auth login`` does for ``key``.

    ``issuer_in_token=False`` leaves the token row an earlier release wrote,
    whose issuer only the preferences file names.
    """
    base_url, _, client_id = key.partition("|")
    issuer = (
        auth_base_override
        or resolve_environment(Environment(environment or "sand")).auth_url
    )
    token = CachedToken(
        access_token="a",
        refresh_token="r",
        expires_at=1,
        issuer=issuer if issuer_in_token else None,
        environment=environment if issuer_in_token else None,
        alias="sand" if issuer_in_token else None,
    )
    FileTokenCache(cache_dir).save(key, token)
    ActiveCredentialStore(cache_dir).save(
        ActiveCredential(base_url=base_url, client_id=client_id)
    )
    prefs_path = cache_dir / "credential_prefs.json"
    rows = (
        json.loads(prefs_path.read_text(encoding="utf-8"))
        if prefs_path.exists()
        else {}
    )
    rows[key] = {
        "schema_version": 1,
        "environment": environment,
        "auth_base_override": auth_base_override,
        "alias": "sand",
    }
    prefs_path.write_text(json.dumps(rows), encoding="utf-8")


def _check(cache_dir: Path, auth_base_url: str = "") -> None:
    check_sandbox_cache(BASE_URL, CLIENT_ID, auth_base_url, cache_dir)


class TestAccepts:
    def test_a_sandbox_login(self, tmp_path: Path) -> None:
        # given
        _login(tmp_path)
        # when / then
        _check(tmp_path)

    def test_a_login_against_the_configured_override(self, tmp_path: Path) -> None:
        # given
        _login(tmp_path, environment=None, auth_base_override=AUTH_URL)
        # when / then
        _check(tmp_path, auth_base_url=AUTH_URL)


class TestRefuses:
    def test_an_empty_cache(self, tmp_path: Path) -> None:
        with pytest.raises(SandboxCredentialError, match="tools.sandbox_login"):
            _check(tmp_path / "absent")

    def test_another_active_credential(self, tmp_path: Path) -> None:
        # given the sandbox token, but the pointer on another credential
        _login(tmp_path)
        ActiveCredentialStore(tmp_path).save(
            ActiveCredential(base_url=BASE_URL, client_id="other-client")
        )
        # when / then
        with pytest.raises(SandboxCredentialError, match="no active sandbox login"):
            _check(tmp_path)

    def test_a_second_credential_in_the_cache(self, tmp_path: Path) -> None:
        # given
        _login(tmp_path, key="https://api.example.test|prod-client", environment="prod")
        _login(tmp_path)
        # when / then
        with pytest.raises(SandboxCredentialError, match="other than the configured"):
            _check(tmp_path)

    def test_a_login_without_an_issuer_in_its_token_row(self, tmp_path: Path) -> None:
        # given a row an earlier release cached, its preferences still sand
        _login(tmp_path, issuer_in_token=False)
        # when / then
        with pytest.raises(SandboxCredentialError, match="no issuer is stored"):
            _check(tmp_path)

    def test_preferences_left_over_from_another_login(self, tmp_path: Path) -> None:
        # given a production login whose preferences write never happened
        _login(tmp_path)
        FileTokenCache(tmp_path).save(
            KEY,
            CachedToken(
                access_token="a",
                refresh_token="r",
                expires_at=1,
                issuer=resolve_environment(Environment.PROD).auth_url,
                environment="prod",
                alias="sand",
            ),
        )
        # when / then
        with pytest.raises(SandboxCredentialError, match="another authorization"):
            _check(tmp_path)

    @pytest.mark.parametrize(
        ("environment", "override", "configured"),
        [
            pytest.param("prod", None, "", id="production-issuer"),
            pytest.param(None, AUTH_URL, "", id="override-not-configured"),
            pytest.param("sand", None, AUTH_URL, id="override-configured-not-stored"),
            pytest.param(
                None,
                "https://auth.example.test/realms/r",
                "https://auth.example.test/realms/r",
                id="unapproved-override",
            ),
        ],
    )
    def test_an_issuer_the_configuration_does_not_describe(
        self,
        tmp_path: Path,
        environment: Optional[str],
        override: Optional[str],
        configured: str,
    ) -> None:
        # given
        _login(tmp_path, environment=environment, auth_base_override=override)
        # when / then
        with pytest.raises(SandboxCredentialError, match="another authorization"):
            _check(tmp_path, auth_base_url=configured)
