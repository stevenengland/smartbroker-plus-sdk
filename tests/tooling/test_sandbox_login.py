"""Tests for tools/sandbox_login.py — the operator's sandbox onboarding.

The CLI process is stubbed: no browser opens and no API is reached.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Mapping

import pytest
from mockito import ANY, captor, verify, when

from smartbroker_plus_sdk import Environment, resolve_environment
from tools import sandbox_login
from tools.sandbox_cli import EXIT_CONFIG, EXIT_REFUSED

BASE_URL = resolve_environment(Environment.SAND).api_base_url
CLIENT_ID = "fake-client"
SECRET = "fake-secret"  # pragma: allowlist secret
LOGIN = [sys.executable, "-m", "smartbroker_plus_sdk", "auth", "login"]


def _env_file(tmp_path: Path, **overrides: str) -> Path:
    values = {
        "SB_SANDBOX_BASE_URL": BASE_URL,
        "SB_SANDBOX_CLIENT_ID": CLIENT_ID,
        "SB_SANDBOX_CLIENT_SECRET": SECRET,
        **overrides,
    }
    path = tmp_path / ".env.sandbox"
    path.write_text(
        "".join(f"{key}={val}\n" for key, val in values.items()), encoding="utf-8"
    )
    return path


def _environ(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {
        "PATH": "/usr/bin",
        "SMARTBROKER_CACHE_DIR": str(tmp_path / "cache"),
        **extra,
    }


def _stub_run() -> None:
    completed: "subprocess.CompletedProcess[bytes]" = subprocess.CompletedProcess(
        args=[], returncode=0
    )
    when(subprocess).run(ANY, env=ANY, check=False).thenReturn(completed)


def _ran() -> tuple[list[str], Mapping[str, str]]:
    command = captor()
    env = captor()
    verify(subprocess, times=1).run(command, env=env, check=False)
    return command.value, env.value


def test_logs_in_to_the_sandbox_cache(tmp_path: Path) -> None:
    # given an operator shell aimed at production
    _stub_run()
    environ = _environ(tmp_path, SMARTBROKER_ENV="prod", SBP_LOG="trace")
    # when
    code = sandbox_login.main([], _env_file(tmp_path), environ)
    # then
    command, env = _ran()
    assert code == 0
    assert command == LOGIN
    assert env["SMARTBROKER_CACHE_DIR"] == str(tmp_path / "cache" / "sandbox")
    assert env["SMARTBROKER_BASE_URL"] == BASE_URL
    assert env["SMARTBROKER_CLIENT_ID"] == CLIENT_ID
    assert env["SMARTBROKER_CLIENT_SECRET"] == SECRET
    assert env["SMARTBROKER_ENV"] == "sand"
    assert "SBP_LOG" not in env


def test_manual_is_passed_on(tmp_path: Path) -> None:
    # given
    _stub_run()
    # when
    sandbox_login.main(["--manual"], _env_file(tmp_path), _environ(tmp_path))
    # then
    command, _ = _ran()
    assert command == [*LOGIN, "--manual"]


@pytest.mark.parametrize("argv", [["-v"], ["--env", "prod"], ["--cache-dir", "/x"]])
def test_refuses_any_other_argument(tmp_path: Path, argv: list[str]) -> None:
    # given
    _stub_run()
    # when
    code = sandbox_login.main(argv, _env_file(tmp_path), _environ(tmp_path))
    # then
    verify(subprocess, times=0).run(ANY, env=ANY, check=False)
    assert code == EXIT_REFUSED


def test_refuses_a_non_sandbox_target(tmp_path: Path) -> None:
    # given
    _stub_run()
    env_file = _env_file(tmp_path, SB_SANDBOX_BASE_URL="https://api.sand.example.test")
    # when
    code = sandbox_login.main([], env_file, _environ(tmp_path))
    # then
    verify(subprocess, times=0).run(ANY, env=ANY, check=False)
    assert code == EXIT_CONFIG


def test_portfolio_and_account_are_not_required(tmp_path: Path) -> None:
    # given a file with only the credential
    _stub_run()
    # when
    code = sandbox_login.main([], _env_file(tmp_path), _environ(tmp_path))
    # then
    assert code == 0
