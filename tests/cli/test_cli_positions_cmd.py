"""Tests for the positions CLI command."""

from typing import Any, Optional

import smartbroker_plus_sdk._cli._positions_cmd as pos_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._exceptions import ServerError
from smartbroker_plus_sdk.trading import Position, Positions

_PORTFOLIO_ID = "8904485001"
_ACCOUNT_NUMBER = "DE0099999999"
_POSITION_ISIN = "US67066G1040"


def _make_positions(isin: str = _POSITION_ISIN) -> Positions:
    return Positions.model_validate(
        {
            "items": [
                {
                    "isin": isin,
                    "assetName": "NVIDIA Corp.",
                    "assetQuotation": "UNIT",
                    "instrumentType": "SHARE",
                    "custodyCountry": "DE",
                    "currency": "USD",
                    "units": 10.0,
                }
            ],
            "size": 1,
            "total": 1,
        }
    )


class _FakePositionsResource:
    def __init__(self, positions: Positions) -> None:
        self._data = positions

    def get_positions_for_account(
        self, _portfolio_id: str, _account_id: str, **_kwargs: Any
    ) -> Positions:
        return self._data

    def get_positions(self, _portfolio_id: str, **_kwargs: Any) -> Positions:
        return self._data

    def find_by_id(self, _portfolio_id: str, isin: str) -> Optional[Position]:
        return next((p for p in self._data.items if p.isin == isin), None)


class _FakeClient:
    def __init__(self, positions: Positions) -> None:
        self.positions = _FakePositionsResource(positions)


class _ErrorPositionsResource:
    def get_positions_for_account(
        self, _portfolio_id: str, _account_id: str, **_kwargs: Any
    ) -> Positions:
        raise ServerError("server error")


class _ErrorClient:
    def __init__(self) -> None:
        self.positions = _ErrorPositionsResource()


def test_positions_help(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "--help"])
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_positions_list_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "list", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--account" in result.output


def test_positions_get_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "get", "--help"])
    assert result.exit_code == 0
    assert "ISIN" in result.output
    assert "--portfolio" in result.output


def test_positions_for_account_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["positions", "for-account", "--help"])
    assert result.exit_code == 0
    assert "--portfolio-id" in result.output


def test_positions_for_account_renders_isin(runner: Any) -> None:
    positions = _make_positions(isin="DE0007100000")
    when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient(positions))

    result = runner.invoke(
        app,
        ["positions", "for-account", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID],
    )

    assert result.exit_code == 0
    assert "DE0007100000" in result.output


def test_positions_for_account_missing_portfolio_id_non_tty_exits_nonzero(
    runner: Any,
) -> None:
    positions = _make_positions()
    when(pos_cmd_mod).make_client(...).thenReturn(_FakeClient(positions))

    result = runner.invoke(app, ["positions", "for-account", _ACCOUNT_NUMBER])

    assert result.exit_code != 0


def test_positions_for_account_sdk_error_propagates_via_error_handler(
    runner: Any,
) -> None:
    when(pos_cmd_mod).make_client(...).thenReturn(_ErrorClient())

    result = runner.invoke(
        app,
        ["positions", "for-account", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID],
    )

    assert result.exit_code != 0
