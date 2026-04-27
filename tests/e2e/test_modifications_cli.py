"""CLI E2E tests for the modifications command group.

Covers:
- ``sbplus -o json modifications properties <portfolio_id> <order_number>``
  → exit 0 and JSON data["orderData"]["id"] matches stub order ID
- ``sbplus -o json modifications history <portfolio_id> <order_number>``
  → exit 0 and JSON list contains expected modification history entry id
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import (
    _MODIFICATION_HISTORY_ENTRY_ID,
    _ORDER_ID,
    _PORTFOLIO_ID,
    stub_modification_history,
    stub_modification_properties,
)

CliRunner = Callable[..., subprocess.CompletedProcess[str]]

_ORDER_NUMBER = str(_ORDER_ID)


@pytest.mark.e2e
def test_modifications_properties_json(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus -o json modifications properties`` returns modification properties."""
    stub_modification_properties(seeded_wiremock, _PORTFOLIO_ID, _ORDER_NUMBER)
    result = cli_runner(
        "-o", "json", "modifications", "properties", _PORTFOLIO_ID, _ORDER_NUMBER
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["orderData"]["id"] == _ORDER_ID


@pytest.mark.e2e
def test_modifications_history_json(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus -o json modifications history`` returns modification history entries."""
    stub_modification_history(seeded_wiremock, _PORTFOLIO_ID, _ORDER_NUMBER)
    result = cli_runner(
        "-o", "json", "modifications", "history", _PORTFOLIO_ID, _ORDER_NUMBER
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert any(entry["id"] == _MODIFICATION_HISTORY_ENTRY_ID for entry in data)
