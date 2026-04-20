"""Tests for resolve_cache_dir path resolution."""

from pathlib import Path

import pytest

from smartbroker_plus_api._auth._token_cache._path_resolver import (
    resolve_cache_dir,
)


class TestFlagValuePrecedence:
    def test_flag_value_wins_over_everything(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_CACHE_DIR", "/env")
        monkeypatch.setenv("XDG_CACHE_HOME", "/xdg")
        result = resolve_cache_dir(flag_value="/flag")
        assert result == Path("/flag")


class TestEnvVarPrecedence:
    def test_env_var_wins_over_xdg(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_CACHE_DIR", "/env")
        monkeypatch.setenv("XDG_CACHE_HOME", "/xdg")
        result = resolve_cache_dir()
        assert result == Path("/env")

    def test_env_var_wins_over_home_default(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_CACHE_DIR", "/env")
        monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
        result = resolve_cache_dir()
        assert result == Path("/env")


class TestXdgCacheHome:
    def test_xdg_used_when_set(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv("SMARTBROKER_CACHE_DIR", raising=False)
        monkeypatch.setenv("XDG_CACHE_HOME", "/xdg")
        result = resolve_cache_dir()
        assert result == Path("/xdg/smartbroker-plus")


class TestDefaultFallback:
    def test_defaults_to_home_dot_cache(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.delenv("SMARTBROKER_CACHE_DIR", raising=False)
        monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
        monkeypatch.setattr(Path, "home", staticmethod(lambda: Path("/home/user")))
        result = resolve_cache_dir()
        assert result == Path("/home/user/.cache/smartbroker-plus")
