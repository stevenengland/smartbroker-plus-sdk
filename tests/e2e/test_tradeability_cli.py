"""CLI E2E tests for the tradeability command group.

Covers:
- ``sbplus -o json tradeability check --portfolio <id> --isin <isin>`` → exit 0 and JSON with tradeable field
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import _PORTFOLIO_ID, _TRADEABILITY_ISIN, stub_check_tradeability

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_tradeability_check_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json tradeability check --portfolio <id> --isin <isin>`` returns tradeable field."""
    stub_check_tradeability(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner(
        "-o",
        "json",
        "tradeability",
        "check",
        "--portfolio",
        _PORTFOLIO_ID,
        "--isin",
        _TRADEABILITY_ISIN,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert "tradeable" in data
