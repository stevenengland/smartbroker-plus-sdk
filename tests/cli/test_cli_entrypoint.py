"""The ``sbplus`` entry point without, and with, the ``[cli]`` extra installed.

``pip install smartbroker-plus-sdk`` without the extra still installs the
``sbplus`` script; running it must name the missing packages and the install
command rather than die on an import error. The stdlib ``find_spec`` is the
seam: it is how the entry point asks whether Typer and Rich are importable.
"""

from __future__ import annotations

from importlib import util as importlib_util

import pytest
from mockito import when

from tests._fake_broker import (
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)

_INSTALL_HINT = "pip install 'smartbroker-plus-sdk[cli]'"
_USAGE_ERROR = 2


def _installed(*, typer: bool, rich: bool) -> None:
    when(importlib_util).find_spec("typer").thenReturn(object() if typer else None)
    when(importlib_util).find_spec("rich").thenReturn(object() if rich else None)


@pytest.mark.parametrize(
    "typer_present,rich_present,expected_missing",
    [
        pytest.param(False, True, "missing: typer", id="typer-missing"),
        pytest.param(True, False, "missing: rich", id="rich-missing"),
        pytest.param(False, False, "missing: typer, rich", id="both-missing"),
    ],
)
def test_names_the_missing_packages_and_the_install_command(
    sbplus: Sbplus,
    broker: FakeBroker,
    typer_present: bool,
    rich_present: bool,
    expected_missing: str,
) -> None:
    _installed(typer=typer_present, rich=rich_present)

    result = sbplus("portfolios", "list")

    assert result.exit_code == 1
    assert expected_missing in result.stderr
    assert _INSTALL_HINT in result.stderr
    assert result.stdout == ""
    assert broker.requests == []


def test_runs_the_cli_with_the_argv_unchanged_when_the_extra_is_installed(
    sbplus: Sbplus,
) -> None:
    _installed(typer=True, rich=True)

    result = sbplus("portfolios", "no-such-command")

    assert result.exit_code == _USAGE_ERROR
    assert "Usage: sbplus portfolios" in result.output
    assert "No such command 'no-such-command'" in result.output
    assert _INSTALL_HINT not in result.output
