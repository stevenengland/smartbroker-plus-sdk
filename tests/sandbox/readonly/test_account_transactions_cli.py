"""Readonly sandbox: ``sbplus account-transactions list <acct> --portfolio <pid>``
against the live sandbox.

Spawns the installed CLI entry point and asserts exit 0 with non-empty output.
"""

from __future__ import annotations

import os
import subprocess


def test_account_transactions_list_cli(sandbox_cli_env: dict[str, str]) -> None:
    env = sandbox_cli_env

    portfolio_id = os.environ["SB_SANDBOX_PORTFOLIO_ID"]
    account_id = os.environ["SB_SANDBOX_CASH_ACCOUNT_ID"]

    result = subprocess.run(
        [
            "sbplus",
            "account-transactions",
            "list",
            account_id,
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
