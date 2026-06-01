"""The deprecated --api-key option still works but surfaces a warning."""

import inspect
from typing import Any

import pytest

from smartbroker_plus_sdk._cli import _app
from smartbroker_plus_sdk._cli._app import app

_REMOVAL_RELEASE_PHRASE = "next major release"
_OFFLINE_CMD = ["auth", "status"]


def test_help_names_removal_release_for_api_key() -> None:
    option = inspect.signature(_app.main).parameters["api_key"].default
    assert "--api-key" in option.param_decls
    assert _REMOVAL_RELEASE_PHRASE in option.help


def test_api_key_flag_surfaces_deprecation(runner: Any) -> None:
    result = runner.invoke(app, ["--api-key", "legacy-key", *_OFFLINE_CMD])
    assert result.exit_code == 0
    assert "deprecated" in result.stderr.lower()
    assert _REMOVAL_RELEASE_PHRASE in result.stderr


def test_api_key_env_var_surfaces_deprecation(
    runner: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SMARTBROKER_API_KEY", "legacy-key")
    result = runner.invoke(app, _OFFLINE_CMD)
    assert result.exit_code == 0
    assert "deprecated" in result.stderr.lower()


def test_no_api_key_does_not_surface_deprecation(runner: Any) -> None:
    result = runner.invoke(app, _OFFLINE_CMD)
    assert result.exit_code == 0
    assert "deprecated" not in result.stderr.lower()
