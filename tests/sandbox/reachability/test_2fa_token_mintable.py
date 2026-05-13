"""Reachability: exercise the full 2FA mint cascade against the live sandbox.

The probe forces a hard env-var miss plus an isolated cache directory so
the cascade falls through to a fresh ``POST /token-service/api/v1/`` +
status poll. Requires a 2FA-enrolled device — the operator approves the
push notification when prompted.
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from smartbroker_plus_sdk import FileTokenCache, SmartbrokerClient
from smartbroker_plus_sdk._models._auth import TokenStatus
from tests.sandbox._two_factor_source import load_sandbox_two_factor_token


def test_two_factor_token_mintable(sandbox_client: SmartbrokerClient) -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_cache = FileTokenCache(Path(tmp_dir))
        loaded = load_sandbox_two_factor_token(
            cache=tmp_cache,
            mint_kwargs={
                "client": sandbox_client.two_factor,
                "bearer_token": sandbox_client.get_valid_access_token(),
            },
            env={},
            now=time.time(),
        )
        assert loaded.cached.status == TokenStatus.APPROVED.value
        assert loaded.cached.exp > time.time()
