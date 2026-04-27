"""CLI E2E tests for the transactions command group.

Covers:
- ``sbplus -o json transactions list-pending`` → exit 0 and JSON with expected transaction fields
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import _TRANSACTION_ID, stub_list_pending_transactions

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_transactions_list_pending_json(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus -o json transactions list-pending`` returns transactions with id and title."""
    stub_list_pending_transactions(seeded_wiremock)
    result = cli_runner("-o", "json", "transactions", "list-pending")
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data[0]["id"] == _TRANSACTION_ID
    assert data[0]["title"] == "Test Transaction"
