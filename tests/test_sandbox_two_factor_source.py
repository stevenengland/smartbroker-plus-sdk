"""Unit tests for the sandbox 2FA token-source adapter.

Covers the env-var read, TTY/interactive override, and return-type
contract. Cascade behaviour (cache-hit, refresh, mint) is fully covered
by ``tests/auth/test_two_factor_token_source.py``.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from mockito import mock, verify

from smartbroker_plus_sdk import FileTokenCache, InteractiveApprovalRequired
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
from tests.sandbox._two_factor_source import load_sandbox_two_factor_token

_CACHE_KEY = "https://api.example|client-id"


def test_env_var_returns_token_id_verbatim(tmp_path: Path) -> None:
    """SB_SANDBOX_TWO_FACTOR_TOKEN_ID is returned verbatim; no token-service call."""
    cache = FileTokenCache(tmp_path)
    tfa_client = mock(TwoFactorClient)

    result = load_sandbox_two_factor_token(
        cache=cache,
        mint_kwargs={"client": tfa_client, "bearer_token": "bearer"},
        env={"SB_SANDBOX_TWO_FACTOR_TOKEN_ID": "ci-token"},
        cache_key=_CACHE_KEY,
        interactive=False,
    )

    assert result == "ci-token"
    verify(tfa_client, times=0).create_token(...)


def test_non_interactive_without_env_token_raises(tmp_path: Path) -> None:
    """interactive=False with no env token raises InteractiveApprovalRequired."""
    cache = FileTokenCache(tmp_path)
    cache.save(
        _CACHE_KEY,
        CachedToken(
            access_token="bearer",
            refresh_token="refresh",
            expires_at=time.time() + 3600,
        ),
    )
    tfa_client = mock(TwoFactorClient)

    with pytest.raises(InteractiveApprovalRequired):
        load_sandbox_two_factor_token(
            cache=cache,
            mint_kwargs={"client": tfa_client, "bearer_token": "bearer"},
            env={},
            cache_key=_CACHE_KEY,
            interactive=False,
        )

    verify(tfa_client, times=0).create_token(...)


def _not_a_tty() -> bool:
    return False


def test_interactive_defaults_to_isatty(monkeypatch, tmp_path: Path) -> None:
    """When interactive is None, sys.stderr.isatty() determines interactivity."""
    monkeypatch.setattr(sys.stderr, "isatty", _not_a_tty)
    cache = FileTokenCache(tmp_path)
    cache.save(
        _CACHE_KEY,
        CachedToken(
            access_token="bearer",
            refresh_token="refresh",
            expires_at=time.time() + 3600,
        ),
    )
    tfa_client = mock(TwoFactorClient)

    with pytest.raises(InteractiveApprovalRequired):
        load_sandbox_two_factor_token(
            cache=cache,
            mint_kwargs={"client": tfa_client, "bearer_token": "bearer"},
            env={},
            cache_key=_CACHE_KEY,
        )

    verify(tfa_client, times=0).create_token(...)
