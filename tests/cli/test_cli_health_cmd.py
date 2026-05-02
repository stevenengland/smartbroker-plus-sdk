"""Tests for the health CLI command."""

from typing import Any

import smartbroker_plus_sdk._cli._health_cmd as health_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app


class _FakeHealthResource:
    def check(self) -> None: ...


class _FakeClient:
    def __init__(self) -> None:
        self.health = _FakeHealthResource()


def test_health_help(runner: Any) -> None:
    result = runner.invoke(app, ["health", "--help"])
    assert result.exit_code == 0
    assert "check" in result.output


def test_health_check_exits_zero(runner: Any) -> None:
    when(health_cmd_mod).make_client(...).thenReturn(_FakeClient())

    result = runner.invoke(app, ["health", "check"])

    assert result.exit_code == 0
