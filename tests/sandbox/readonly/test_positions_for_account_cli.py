"""Readonly sandbox: ``sbplus positions for-account <acct> --portfolio <pid>``
against the live sandbox.

Spawns the installed CLI entry point and asserts exit 0 with non-empty output.
"""

from __future__ import annotations

import os
import subprocess


def test_positions_for_account_cli() -> None:
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env["SMARTBROKER_BASE_URL"] = os.environ["SB_SANDBOX_BASE_URL"]
    env["SMARTBROKER_ENV"] = os.environ.get("SB_SANDBOX_ENV") or "sand"
    env["SMARTBROKER_CLIENT_ID"] = os.environ["SB_SANDBOX_CLIENT_ID"]
    env["SMARTBROKER_CLIENT_SECRET"] = os.environ["SB_SANDBOX_CLIENT_SECRET"]
    env["SMARTBROKER_API_KEY"] = os.environ.get("SB_SANDBOX_API_KEY", "")
    auth_override = os.environ.get("SB_SANDBOX_AUTH_BASE_URL", "")
    if auth_override:
        env["SMARTBROKER_AUTH_BASE_URL"] = auth_override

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
