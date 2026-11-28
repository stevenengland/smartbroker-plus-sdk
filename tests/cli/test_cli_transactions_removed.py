"""``sbplus transactions`` is gone outright with the transaction service.

Typer rejects the group and its former subcommands as it rejects any unknown
spelling. ``sbplus account-transactions`` is a different resource and stays.
"""

import pytest

from tests.cli._harness import (
    Sbplus,
)

_USAGE_ERROR = 2

_TRANSACTIONS_COMMANDS = (
    ["transactions"],
    ["transactions", "list-pending"],
    ["transactions", "status", "TXN-1"],
)


@pytest.mark.parametrize("argv", _TRANSACTIONS_COMMANDS, ids=" ".join)
def test_transactions_group_is_a_usage_error(sbplus: Sbplus, argv: list[str]) -> None:
    result = sbplus(*argv)

    assert result.exit_code == _USAGE_ERROR


def test_account_transactions_group_remains(sbplus: Sbplus) -> None:
    result = sbplus("account-transactions", "--help")

    assert result.exit_code == 0
