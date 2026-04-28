"""Readonly sandbox: portfolios list — tracer-bullet for the full readonly path."""

from __future__ import annotations

from smartbroker_plus_sdk import Portfolio, SmartbrokerClient


def test_portfolios_list(sandbox_client: SmartbrokerClient) -> None:
    result = sandbox_client.portfolios.get_portfolios()

    assert isinstance(result, list)
    assert len(result) > 0
    assert isinstance(result[0], Portfolio)
    assert result[0].id
