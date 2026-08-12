"""Every positional argument of every command is named in that command's help.

Typer's lowercase metavar rendering changed how arguments are decorated in
``--help``; this sweep pins that they are still *documented*, whatever the
casing, so a future rendering change cannot silently hide them.
"""

from __future__ import annotations

from typing import Any, Iterator, NamedTuple

import pytest
from typer.main import get_command

from smartbroker_plus_sdk._cli._app import app
from tests.cli._help_assertions import (  # private-import-allow: test-suite-internal helper
    assert_help_documents,
)


def _positional_names(command: Any) -> list[str]:
    """Names of a command's positional arguments.

    ``param_type_name`` is used instead of an ``isinstance`` check because
    Typer vendors its own Click, so the parameter classes are not the ones
    standalone Click exposes.
    """
    return [
        param.name for param in command.params if param.param_type_name == "argument"
    ]


class _ArgumentCase(NamedTuple):
    """A command path together with the positional arguments it declares."""

    path: list[str]
    argument_names: list[str]


def _walk(command: Any, path: list[str]) -> Iterator[_ArgumentCase]:
    subcommands = getattr(command, "commands", None)
    if subcommands is None:
        yield _ArgumentCase(path, _positional_names(command))
        return
    for name, sub in sorted(subcommands.items()):
        yield from _walk(sub, [*path, name])


def _commands_with_arguments() -> list[_ArgumentCase]:
    cases = (case for case in _walk(get_command(app), []) if case.argument_names)
    return sorted(cases, key=lambda case: case.path)


@pytest.mark.parametrize(
    "case",
    [pytest.param(case, id=" ".join(case.path)) for case in _commands_with_arguments()],
)
def test_help_documents_every_positional_argument(
    runner: Any,
    case: _ArgumentCase,
) -> None:
    result = runner.invoke(app, [*case.path, "--help"])

    assert result.exit_code == 0
    for name in case.argument_names:
        assert_help_documents(result.output, name)
