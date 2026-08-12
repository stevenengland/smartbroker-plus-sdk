"""Reachability: verify the sandbox can issue a fresh JWT access token."""

from __future__ import annotations

from typing import Callable

from smartbroker_plus_sdk import TokenResponse


def test_token_mint(sandbox_refresh: Callable[[], TokenResponse]) -> None:
    token = sandbox_refresh()

    assert token.access_token
    assert len(token.access_token.split(".")) == 3
