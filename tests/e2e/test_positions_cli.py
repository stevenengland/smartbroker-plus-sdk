"""CLI E2E tests for the positions command group.

Covers:
- ``sbplus -o json positions list --portfolio <id>`` → exit 0 and JSON matching stub
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import _PORTFOLIO_ID, _POSITION_ISIN, stub_positions

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_positions_list_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json positions list --portfolio <id>`` returns positions matching stub."""
    stub_positions(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner("-o", "json", "positions", "list", "--portfolio", _PORTFOLIO_ID)
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data[0]["isin"] == _POSITION_ISIN
