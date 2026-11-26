"""``sbplus transactions`` is gone outright with the transaction service.

Typer rejects the group and its former subcommands as it rejects any unknown
spelling. ``sbplus account-transactions`` is a different resource and stays.
"""

from typing import Any

import pytest

from smartbroker_plus_sdk._cli._app import app

_USAGE_ERROR = 2

_TRANSACTIONS_COMMANDS = (
    ["transactions"],
    ["transactions", "list-pending"],
    ["transactions", "status", "TXN-1"],
)


@pytest.mark.parametrize("argv", _TRANSACTIONS_COMMANDS, ids=" ".join)
def test_transactions_group_is_a_usage_error(runner: Any, argv: list[str]) -> None:
    result = runner.invoke(app, argv)

    assert result.exit_code == _USAGE_ERROR


def test_account_transactions_group_remains(runner: Any) -> None:
    result = runner.invoke(app, ["account-transactions", "--help"])

    assert result.exit_code == 0
