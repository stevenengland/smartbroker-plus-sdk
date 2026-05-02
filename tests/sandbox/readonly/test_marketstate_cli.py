"""Readonly sandbox: ``sbplus marketstate crypto-prices <isin>`` against the live sandbox.

Spawns the installed CLI entry point and asserts a successful render with
non-empty output on stdout.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_SANDBOX_CACHE_DIR = Path(__file__).parent.parent / ".cache"
_BTC_ISIN = "XC000A2YY6Q6"


def test_marketstate_crypto_prices_cli() -> None:
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env["SMARTBROKER_BASE_URL"] = os.environ["SB_SANDBOX_BASE_URL"]
    env["SMARTBROKER_ENV"] = os.environ.get("SB_SANDBOX_ENV") or "sand"
    env["SMARTBROKER_CLIENT_ID"] = os.environ["SB_SANDBOX_CLIENT_ID"]
    env["SMARTBROKER_CLIENT_SECRET"] = os.environ["SB_SANDBOX_CLIENT_SECRET"]
    env["SMARTBROKER_API_KEY"] = os.environ.get("SB_SANDBOX_API_KEY", "")
    env["SMARTBROKER_CACHE_DIR"] = str(_SANDBOX_CACHE_DIR)
    auth_override = os.environ.get("SB_SANDBOX_AUTH_BASE_URL", "")
    if auth_override:
        env["SMARTBROKER_AUTH_BASE_URL"] = auth_override

    result = subprocess.run(
        ["sbplus", "marketstate", "crypto-prices", _BTC_ISIN],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert result.stdout.strip(), "expected non-empty output"
    assert _BTC_ISIN in result.stdout
