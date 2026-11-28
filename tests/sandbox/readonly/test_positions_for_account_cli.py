"""Readonly sandbox: ``sbplus positions for-account <acct> --portfolio <pid>``
against the live sandbox.

Spawns the installed CLI entry point and asserts exit 0 with non-empty output.
"""

from __future__ import annotations

import os
import subprocess


def test_positions_for_account_cli(sandbox_cli_env: dict[str, str]) -> None:
    env = sandbox_cli_env

    portfolio_id = os.environ["SB_SANDBOX_PORTFOLIO_ID"]
    account_number = os.environ["SB_SANDBOX_ACCOUNT_NUMBER"]

    result = subprocess.run(
        [
            "sbplus",
            "positions",
            "for-account",
            account_number,
            "--portfolio",
            portfolio_id,
        ],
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
