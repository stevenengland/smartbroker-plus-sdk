"""Every positional argument of every command is named in that command's help.

Typer's lowercase metavar rendering changed how arguments are decorated in
``--help``; this sweep pins that they are still *documented*, whatever the
casing, so a future rendering change cannot silently hide them.

The tree is walked through the rendered help alone: a group's ``Commands``
panel names its children and a leaf's ``Usage:`` line names its positionals.
Those must be exactly the ones pinned below, and each pinned name must have
a row in the leaf's ``Arguments`` panel — so an argument that vanished from
both the ``Usage:`` line and the panel still fails the sweep.
"""

from __future__ import annotations

from tests.cli._help_assertions import (
    help_documents,
)
from tests.cli._help_tree import (
    panel_rows,
    usage_positionals,
    walk_leaves,
)
from tests.cli._harness import (
    Sbplus,
)

# Sixteen commands take positionals today. A walk that finds fewer has
# stopped understanding the help layout — or a command lost its argument,
# in which case lower the floor with it.
_MINIMUM_COMMANDS_WITH_ARGUMENTS = 16

_POSITIONALS: dict[tuple[str, ...], list[str]] = {
    ("account-transactions", "list"): ["account_id"],
    ("auth", "logout"): ["alias"],
    ("auth", "status"): ["alias"],
    ("auth", "use"): ["alias"],
    ("auth", "refresh"): ["alias"],
    ("orders", "get"): ["order_number"],
    ("orders", "get-by-id"): ["internal_id"],
    ("orders", "search"): ["KEY<OP>VALUE"],
    ("orders", "cancel"): ["order_number"],
    ("orders", "modification", "properties"): ["order_id"],
    ("orders", "modification", "history"): ["order_number"],
    ("orders", "modification", "calculate"): ["order_id"],
    ("orders", "modification", "modify"): ["order_id"],
    ("positions", "get"): ["isin"],
    ("positions", "for-account"): ["account_number"],
    ("marketstate", "crypto-prices"): ["isin"],
}
"""Every command that takes positionals, and their names in ``Usage:`` order."""


def test_help_documents_every_positional_argument(sbplus: Sbplus) -> None:
    helps: dict[tuple[str, ...], str] = {}

    def help_for(path: list[str]) -> str:
        result = sbplus(*path, "--help")
        assert result.exit_code == 0, (path, result.output)
        helps[tuple(path)] = result.output
        return result.output

    leaves = list(walk_leaves(help_for))
    with_arguments = {
        tuple(leaf): usage_positionals(helps[tuple(leaf)]) for leaf in leaves
    }
    with_arguments = {path: names for path, names in with_arguments.items() if names}

    assert len(with_arguments) >= _MINIMUM_COMMANDS_WITH_ARGUMENTS, with_arguments
    assert with_arguments == _POSITIONALS

    undocumented = [
        f"{' '.join(path)}: {name}"
        for path, names in _POSITIONALS.items()
        for name in names
        if not help_documents("\n".join(panel_rows(helps[path], "Arguments")), name)
    ]
    assert not undocumented, undocumented
