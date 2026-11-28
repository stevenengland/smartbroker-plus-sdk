"""Tests for tools/sandbox_cli.py — the guarded sandbox launcher.

Every value here is fake. The CLI process is stubbed: these tests are about
what the launcher refuses, and which command line and environment it hands
the CLI, never about reaching an API.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Mapping

import pytest
from mockito import ANY, captor, verify, when

from smartbroker_plus_sdk import Environment, resolve_environment
from tools import sandbox_cli
from tools.sandbox_credential import SandboxCredentialError

ROOT = Path(__file__).resolve().parents[2]
_DECLARED = resolve_environment(Environment.SAND)
BASE_URL = _DECLARED.api_base_url
AUTH_URL = _DECLARED.auth_url
CLIENT_ID = "fake-client"
SECRET = "fake-secret"  # pragma: allowlist secret
PORTFOLIO = "fake-portfolio"
ACCOUNT = "fake-account"
CLI = [sys.executable, "-m", "smartbroker_plus_sdk"]

_VALID = {
    "SB_SANDBOX_BASE_URL": BASE_URL,
    "SB_SANDBOX_CLIENT_ID": CLIENT_ID,
    "SB_SANDBOX_CLIENT_SECRET": SECRET,
    "SB_SANDBOX_PORTFOLIO_ID": PORTFOLIO,
    "SB_SANDBOX_ACCOUNT_NUMBER": ACCOUNT,
}


def _env_file(tmp_path: Path, **overrides: str) -> Path:
    values = {**_VALID, **overrides}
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


def _sandbox_dir(tmp_path: Path) -> Path:
    return tmp_path / "cache" / "sandbox"


def _stub_cache_check(tmp_path: Path, auth_base_url: str = "") -> None:
    when(sandbox_cli).check_sandbox_cache(
        BASE_URL, CLIENT_ID, auth_base_url, _sandbox_dir(tmp_path)
    ).thenReturn(None)


def _stub_run(returncode: int = 0) -> None:
    completed: "subprocess.CompletedProcess[bytes]" = subprocess.CompletedProcess(
        args=[], returncode=returncode
    )
    when(subprocess).run(ANY, env=ANY, check=False).thenReturn(completed)


def _ran() -> tuple[list[str], Mapping[str, str]]:
    command = captor()
    env = captor()
    verify(subprocess, times=1).run(command, env=env, check=False)
    return command.value, env.value


def _never_ran() -> None:
    verify(subprocess, times=0).run(ANY, env=ANY, check=False)


_SELECTORS = (
    "SMARTBROKER_BASE_URL",
    "SMARTBROKER_CLIENT_ID",
    "SMARTBROKER_ENV",
    "SMARTBROKER_AUTH_BASE_URL",
)


class TestApiCommands:
    def test_runs_the_cli_with_the_same_interpreter_and_returns_its_code(
        self, tmp_path: Path
    ) -> None:
        # given
        _stub_cache_check(tmp_path)
        _stub_run(returncode=5)
        # when
        code = sandbox_cli.main(
            ["-o", "json", "positions", "list"], _env_file(tmp_path), _environ(tmp_path)
        )
        # then
        command, _ = _ran()
        assert code == 5
        assert command == [*CLI, "-o", "json", "positions", "list"]

    def test_points_the_cli_at_the_sandbox_cache_without_selectors(
        self, tmp_path: Path
    ) -> None:
        # given
        _stub_cache_check(tmp_path)
        _stub_run()
        # when
        sandbox_cli.main(["positions", "list"], _env_file(tmp_path), _environ(tmp_path))
        # then the credential and its issuer come from the sandbox cache alone
        _, env = _ran()
        assert env["SMARTBROKER_CACHE_DIR"] == str(_sandbox_dir(tmp_path))
        assert env["SMARTBROKER_CLIENT_SECRET"] == SECRET
        assert env["SMARTBROKER_PORTFOLIO"] == PORTFOLIO
        assert env["SMARTBROKER_ACCOUNT"] == ACCOUNT
        assert env["SMARTBROKER_NON_INTERACTIVE"] == "1"
        for name in _SELECTORS:
            assert name not in env

    def test_shell_variables_cannot_steer_the_target(self, tmp_path: Path) -> None:
        # given an operator shell aimed at production, with wire logging on
        _stub_cache_check(tmp_path)
        _stub_run()
        environ = _environ(
            tmp_path,
            SMARTBROKER_BASE_URL="https://api.example.test",
            SMARTBROKER_ENV="prod",
            SMARTBROKER_AUTH_BASE_URL="https://secure.example.test/realms/r",
            SMARTBROKER_LOG_BODY_LIMIT="0",
            SBP_LOG="trace",
            FORCE_COLOR="1",
        )
        # when
        sandbox_cli.main(["positions", "list"], _env_file(tmp_path), environ)
        # then nothing from the shell survives, other variables do
        _, env = _ran()
        for name in _SELECTORS:
            assert name not in env
        assert "SMARTBROKER_LOG_BODY_LIMIT" not in env
        assert "SBP_LOG" not in env
        assert "FORCE_COLOR" not in env
        assert env["NO_COLOR"] == "1"
        assert env["PATH"] == "/usr/bin"

    def test_the_operator_cache_directory_is_honoured(self, tmp_path: Path) -> None:
        # given an operator who keeps every token cache somewhere else
        elsewhere = tmp_path / "elsewhere"
        when(sandbox_cli).check_sandbox_cache(
            BASE_URL, CLIENT_ID, "", elsewhere / "sandbox"
        ).thenReturn(None)
        _stub_run()
        environ = _environ(tmp_path, SMARTBROKER_CACHE_DIR=str(elsewhere))
        # when
        sandbox_cli.main(["positions", "list"], _env_file(tmp_path), environ)
        # then the sandbox cache sits below it, as the tier's does
        _, env = _ran()
        assert env["SMARTBROKER_CACHE_DIR"] == str(elsewhere / "sandbox")

    def test_the_auth_override_is_checked_against_the_stored_issuer(
        self, tmp_path: Path
    ) -> None:
        # given
        _stub_cache_check(tmp_path, auth_base_url=AUTH_URL)
        _stub_run()
        env_file = _env_file(tmp_path, SB_SANDBOX_AUTH_BASE_URL=AUTH_URL)
        # when
        sandbox_cli.main(["positions", "list"], env_file, _environ(tmp_path))
        # then the CLI is not told the issuer: it uses the stored, checked one
        _, env = _ran()
        assert "SMARTBROKER_AUTH_BASE_URL" not in env

    def test_refuses_an_unusable_sandbox_cache(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # given
        error = SandboxCredentialError("no active sandbox login")
        when(sandbox_cli).check_sandbox_cache(...).thenRaise(error)
        _stub_run()
        # when
        code = sandbox_cli.main(
            ["positions", "list"], _env_file(tmp_path), _environ(tmp_path)
        )
        # then
        _never_ran()
        assert code == sandbox_cli.EXIT_CONFIG
        assert "no active sandbox login" in capsys.readouterr().err


class TestAuthCommands:
    @pytest.mark.parametrize("subcommand", ["status", "refresh", "logout"])
    def test_acts_on_the_sandbox_login_without_an_alias(
        self, tmp_path: Path, subcommand: str
    ) -> None:
        # given
        _stub_cache_check(tmp_path)
        _stub_run()
        # when
        sandbox_cli.main(
            ["-o", "json", "auth", subcommand], _env_file(tmp_path), _environ(tmp_path)
        )
        # then the active credential of the sandbox cache is the target
        command, env = _ran()
        assert command == [*CLI, "-o", "json", "auth", subcommand]
        assert env["SMARTBROKER_CACHE_DIR"] == str(_sandbox_dir(tmp_path))
        assert env["SMARTBROKER_CLIENT_SECRET"] == SECRET
        for name in _SELECTORS:
            assert name not in env

    @pytest.mark.parametrize(
        "argv",
        [
            ["auth", "login"],
            ["auth", "use", "prod"],
            ["auth", "list"],
            ["auth"],
            ["auth", "status", "prod"],
            ["auth", "logout", "--", "prod"],
            ["auth", "logout", "--all"],
            ["auth", "status", "--all"],
            ["auth", "refresh", "--account", "x"],
        ],
    )
    def test_refuses_auth_arguments_that_escape_the_sandbox(
        self, tmp_path: Path, argv: list[str]
    ) -> None:
        # given
        _stub_run()
        # when
        code = sandbox_cli.main(argv, _env_file(tmp_path), _environ(tmp_path))
        # then
        _never_ran()
        assert code == sandbox_cli.EXIT_REFUSED

    def test_login_is_pointed_at_the_operator_login(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # when
        code = sandbox_cli.main(
            ["auth", "login"], _env_file(tmp_path), _environ(tmp_path)
        )
        # then
        assert code == sandbox_cli.EXIT_REFUSED
        assert "tools.sandbox_login" in capsys.readouterr().err


class TestRefusedArguments:
    @pytest.mark.parametrize(
        "argv",
        [
            ["-v", "positions", "list"],
            ["-vv", "positions", "list"],
            ["-vvv", "positions", "list"],
            ["--verbose", "positions", "list"],
            ["-o", "json", "-v", "auth", "status"],
            ["positions", "list", "-v"],
            ["--base-url", BASE_URL, "positions", "list"],
            ["--base-url=https://api.example.test", "positions", "list"],
            ["--env", "prod", "positions", "list"],
            ["--auth-base-url", "https://x.test/realms/r", "positions", "list"],
            ["--client-id", "x", "positions", "list"],
            ["--client-secret", "x", "positions", "list"],
            ["--redirect-uri", "http://127.0.0.1:1/cb", "positions", "list"],
            ["--cache-dir", "/elsewhere", "positions", "list"],
        ],
    )
    def test_refuses_before_reading_the_configuration(
        self, tmp_path: Path, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        # given no environment file at all
        _stub_run()
        # when
        code = sandbox_cli.main(argv, tmp_path / "absent", _environ(tmp_path))
        # then
        _never_ran()
        assert code == sandbox_cli.EXIT_REFUSED
        assert BASE_URL not in capsys.readouterr().err

    def test_portfolio_flag_is_passed_through(self, tmp_path: Path) -> None:
        # given
        _stub_cache_check(tmp_path)
        _stub_run()
        # when
        sandbox_cli.main(
            ["positions", "list", "--portfolio", "other"],
            _env_file(tmp_path),
            _environ(tmp_path),
        )
        # then
        command, _ = _ran()
        assert command[-2:] == ["--portfolio", "other"]


class TestConfiguration:
    def test_missing_file_aborts(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # given
        _stub_run()
        # when
        code = sandbox_cli.main(
            ["positions", "list"], tmp_path / ".env.sandbox", _environ(tmp_path)
        )
        # then
        _never_ran()
        assert code == sandbox_cli.EXIT_CONFIG
        assert ".env.sandbox" in capsys.readouterr().err

    def test_undecodable_file_aborts_with_the_config_code(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # given
        _stub_run()
        env_file = tmp_path / ".env.sandbox"
        env_file.write_bytes(b"SB_SANDBOX_BASE_URL=\xff\xfe\n")
        # when
        code = sandbox_cli.main(["positions", "list"], env_file, _environ(tmp_path))
        # then
        _never_ran()
        err = capsys.readouterr().err
        assert code == sandbox_cli.EXIT_CONFIG
        assert ".env.sandbox could not be read" in err
        assert "Traceback" not in err

    def test_unreadable_file_aborts_with_the_config_code(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # given
        _stub_run()
        env_file = _env_file(tmp_path)
        when(sandbox_cli).read_env_file(env_file).thenRaise(PermissionError("denied"))
        # when
        code = sandbox_cli.main(["positions", "list"], env_file, _environ(tmp_path))
        # then
        _never_ran()
        err = capsys.readouterr().err
        assert code == sandbox_cli.EXIT_CONFIG
        assert ".env.sandbox could not be read: PermissionError" in err

    @pytest.mark.parametrize("key", sandbox_cli.REQUIRED_VARS)
    def test_empty_required_key_is_named_without_values(
        self, tmp_path: Path, key: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # given
        _stub_run()
        env_file = _env_file(tmp_path, **{key: ""})
        # when
        code = sandbox_cli.main(["positions", "list"], env_file, _environ(tmp_path))
        # then
        _never_ran()
        err = capsys.readouterr().err
        assert code == sandbox_cli.EXIT_CONFIG
        assert key in err
        for value in (BASE_URL, CLIENT_ID, SECRET, PORTFOLIO, ACCOUNT):
            assert value not in err

    def test_required_key_left_out_is_named(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # given
        _stub_run()
        env_file = tmp_path / ".env.sandbox"
        env_file.write_text(f"SB_SANDBOX_BASE_URL={BASE_URL}\n", encoding="utf-8")
        # when
        code = sandbox_cli.main(["positions", "list"], env_file, _environ(tmp_path))
        # then
        _never_ran()
        assert code == sandbox_cli.EXIT_CONFIG
        assert "SB_SANDBOX_CLIENT_ID" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("SB_SANDBOX_BASE_URL", "https://api.example.test"),
            ("SB_SANDBOX_BASE_URL", "https://api.example.test/.sand./"),
            ("SB_SANDBOX_BASE_URL", "https://api.sand.example.test"),
            ("SB_SANDBOX_BASE_URL", BASE_URL.replace("https", "http")),
            ("SB_SANDBOX_AUTH_BASE_URL", "https://secure.example.test/realms/r"),
            ("SB_SANDBOX_AUTH_BASE_URL", "https://auth.sand.example.test/realms/r"),
            ("SB_SANDBOX_ENV", "prod"),
        ],
    )
    def test_non_sandbox_target_aborts_without_echoing_it(
        self,
        tmp_path: Path,
        key: str,
        value: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # given
        _stub_run()
        env_file = _env_file(tmp_path, **{key: value})
        # when
        code = sandbox_cli.main(["positions", "list"], env_file, _environ(tmp_path))
        # then
        _never_ran()
        err = capsys.readouterr().err
        assert code == sandbox_cli.EXIT_CONFIG
        assert key in err
        assert value not in err

    def test_non_sand_bypass_is_not_honoured(self, tmp_path: Path) -> None:
        # given the test tier's escape hatch in both places
        _stub_run()
        env_file = _env_file(
            tmp_path,
            SB_SANDBOX_BASE_URL="https://api.example.test",
            SB_SANDBOX_ALLOW_NON_SAND="yes-i-know",
        )
        environ = _environ(tmp_path, SB_SANDBOX_ALLOW_NON_SAND="yes-i-know")
        # when
        code = sandbox_cli.main(["positions", "list"], env_file, environ)
        # then
        _never_ran()
        assert code == sandbox_cli.EXIT_CONFIG

    def test_values_are_read_literally(self, tmp_path: Path) -> None:
        # given a secret a shell would expand, saved with CRLF endings
        _stub_cache_check(tmp_path)
        _stub_run()
        env_file = tmp_path / ".env.sandbox"
        values = {**_VALID, "SB_SANDBOX_CLIENT_SECRET": "a$HOME'b"}
        env_file.write_bytes(
            "".join(f"{k}={v}\r\n" for k, v in values.items()).encode("utf-8")
        )
        # when
        sandbox_cli.main(["positions", "list"], env_file, _environ(tmp_path))
        # then
        _, env = _ran()
        assert env["SMARTBROKER_CLIENT_SECRET"] == "a$HOME'b"
        assert env["SMARTBROKER_ACCOUNT"] == ACCOUNT


def test_module_entry_point_refuses_verbose_without_a_configuration() -> None:
    # given the documented invocation, run from the repository root
    # when
    result = subprocess.run(
        [sys.executable, "-m", "tools.sandbox_cli", "-v", "health", "check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
        errors="replace",
    )
    # then it refuses before reading any file or starting the CLI
    assert result.returncode == sandbox_cli.EXIT_REFUSED
    assert "verbose" in result.stderr
    assert result.stdout == ""
