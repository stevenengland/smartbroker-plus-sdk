"""Readonly sandbox: positions list for a resolved portfolio."""

from __future__ import annotations

from smartbroker_plus_sdk import Positions, SmartbrokerClient


def test_positions_list(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    result = sandbox_client.positions.get_positions(sandbox_portfolio_id)

    assert isinstance(result, Positions)
    assert result.items is not None
