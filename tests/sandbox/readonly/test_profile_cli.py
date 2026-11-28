"""Readonly sandbox: ``sbplus profile account-numbers`` against the live sandbox.

Spawns the installed CLI entry point and asserts a successful render with
expected column headers on stdout.
"""

from __future__ import annotations

import subprocess


def test_profile_account_numbers_cli(sandbox_cli_env: dict[str, str]) -> None:
    env = sandbox_cli_env

    result = subprocess.run(
        ["sbplus", "-o", "table", "profile", "account-numbers"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
        encoding="utf-8",
        errors="replace",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert result.stdout.strip(), "expected non-empty output"
    assert "Account Number" in result.stdout
