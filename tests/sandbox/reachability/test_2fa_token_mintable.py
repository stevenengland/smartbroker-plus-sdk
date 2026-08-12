"""Reachability: exercise the full 2FA mint cascade against the live sandbox.

The probe forces a hard env-var miss plus an isolated cache directory so
the cascade falls through to a fresh ``POST /token-service/api/v1/`` +
status poll. Requires a 2FA-enrolled device — the operator approves the
push notification when prompted, so the test skips outright when no
terminal is attached to answer it.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from smartbroker_plus_sdk import FileTokenCache, SmartbrokerClient
from .._two_factor_source import terminal_is_attached
from .._two_factor_source import load_sandbox_two_factor_token


def test_two_factor_token_mintable(sandbox_client: SmartbrokerClient) -> None:
    if not terminal_is_attached():
        pytest.skip("2FA mint needs an operator to approve the device push")
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_cache = FileTokenCache(Path(tmp_dir))
        token_id = load_sandbox_two_factor_token(
            cache=tmp_cache,
            mint_kwargs={
                "client": sandbox_client.two_factor,
                "bearer_token": sandbox_client.get_valid_access_token(),
            },
            env={},
        )
        assert token_id
