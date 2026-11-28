"""Readonly sandbox: ``sbplus marketstate crypto-prices <isin>`` against the live sandbox.

Spawns the installed CLI entry point and asserts a successful render with
non-empty output on stdout.
"""

from __future__ import annotations

import subprocess

_BTC_ISIN = "XC000A2YY6Q6"


def test_marketstate_crypto_prices_cli(sandbox_cli_env: dict[str, str]) -> None:
    env = sandbox_cli_env

    result = subprocess.run(
        ["sbplus", "marketstate", "crypto-prices", _BTC_ISIN],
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
    assert _BTC_ISIN in result.stdout
