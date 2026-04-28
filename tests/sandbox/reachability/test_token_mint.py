"""Reachability: verify the sandbox can issue a fresh JWT access token."""

from __future__ import annotations

from smartbroker_plus_sdk import SmartbrokerClient


def test_token_mint(sandbox_client: SmartbrokerClient) -> None:
    token = sandbox_client.refresh_access_token()

    assert token.access_token
    assert len(token.access_token.split(".")) == 3
