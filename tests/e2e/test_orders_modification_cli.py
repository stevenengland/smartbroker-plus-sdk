"""CLI E2E tests for the ``orders modification`` command group.

Covers:
- ``sbplus -o json orders modification properties <order_id> --portfolio <pid>``
  → exit 0 and JSON data["orderData"]["id"] matches stub order ID
- ``sbplus -o json orders modification history <order_id> --portfolio <pid>``
  → exit 0 and JSON list contains expected modification history entry id
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from ._stubs import (
    _MODIFICATION_HISTORY_ENTRY_ID,
    _ORDER_ID,
    _PORTFOLIO_ID,
    stub_modification_history,
    stub_modification_properties,
)

CliRunner = Callable[..., subprocess.CompletedProcess[str]]

_ORDER_NUMBER = str(_ORDER_ID)


@pytest.mark.e2e
def test_orders_modification_properties_json(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus -o json orders modification properties`` returns modification properties."""
    stub_modification_properties(seeded_wiremock, _PORTFOLIO_ID, _ORDER_NUMBER)
    result = cli_runner(
        "-o",
        "json",
        "orders",
        "modification",
        "properties",
        _ORDER_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["orderData"]["id"] == _ORDER_ID


@pytest.mark.e2e
def test_orders_modification_history_json(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``sbplus -o json orders modification history`` returns modification history entries."""
    stub_modification_history(seeded_wiremock, _PORTFOLIO_ID, _ORDER_NUMBER)
    result = cli_runner(
        "-o",
        "json",
        "orders",
        "modification",
        "history",
        _ORDER_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert any(entry["id"] == _MODIFICATION_HISTORY_ENTRY_ID for entry in data)


def _modify_request_payload() -> dict[str, object]:
    """Minimal modify-request payload sufficient to reach the confirm prompt."""
    return {
        "order_data": {
            "id": _ORDER_ID,
            "number": str(_ORDER_ID),
            "isin": "DE0001234567",
            "assetName": "Test",
            "assetQuotation": "UNIT",
            "instrumentType": "SHARE",
            "direction": "BUY",
            "exchange": "XETRA",
            "units": 1.0,
            "model": "MARKET",
            "status": "OPEN",
            "validityType": "GOOD_FOR_THE_DAY",
            "limit": 100.0,
            "isCancellable": True,
            "isModifiable": True,
            "creationDateTime": "2024-01-01T10:00:00Z",
            "tradeCurrency": "EUR",
        },
        "calculated": {"limit": 105.0, "exanteRequestid": "exante-e2e"},
        "modification_values": {"limit": 105.0},
    }


@pytest.mark.e2e
def test_orders_modify_confirm_prompt_annotates_env_sourced_portfolio(
    cli_runner: CliRunner, tmp_path: Path
) -> None:
    """Env-sourced portfolio renders with ``[env: SMARTBROKER_PORTFOLIO]`` in the modify prompt."""
    modify_path = tmp_path / "modify.json"
    modify_path.write_text(json.dumps(_modify_request_payload()), encoding="utf-8")

    placed = cli_runner(
        "orders",
        "modification",
        "modify",
        _ORDER_NUMBER,
        "--order-data-file",
        str(modify_path),
        "--2fa-token",
        "tok-e2e",
        extra_env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO_ID},
    )

    output = placed.stdout + placed.stderr
    assert f"Portfolio: {_PORTFOLIO_ID}  [env: SMARTBROKER_PORTFOLIO]" in output, output


@pytest.mark.e2e
def test_orders_modify_confirm_prompt_omits_env_annotation_for_flag(
    cli_runner: CliRunner, tmp_path: Path
) -> None:
    """Flag-sourced portfolio renders without the env annotation in the modify prompt."""
    modify_path = tmp_path / "modify.json"
    modify_path.write_text(json.dumps(_modify_request_payload()), encoding="utf-8")

    placed = cli_runner(
        "orders",
        "modification",
        "modify",
        _ORDER_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
        "--order-data-file",
        str(modify_path),
        "--2fa-token",
        "tok-e2e",
    )

    output = placed.stdout + placed.stderr
    assert f"Portfolio: {_PORTFOLIO_ID}" in output, output
    assert "[env: SMARTBROKER_PORTFOLIO]" not in output
