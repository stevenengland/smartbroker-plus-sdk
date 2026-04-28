"""Readonly sandbox: health endpoint — completes without raising."""

from __future__ import annotations

from smartbroker_plus_sdk import SmartbrokerClient


def test_health_check(sandbox_client: SmartbrokerClient) -> None:
    sandbox_client.health.check()
