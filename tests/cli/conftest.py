"""Shared CLI test fixtures."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import click
import pytest
import typer
from typer.testing import CliRunner


@dataclass(frozen=True)
class CliResult:
    """Test result with ANSI codes stripped for stable assertions."""

    exit_code: int
    output: str
    stderr: str


class _UnstylingRunner:

    def __init__(self) -> None:
        self._runner = CliRunner()

    def invoke(
        self,
        app: typer.Typer,
        args: Sequence[str] | None = None,
        input: str | None = None,
    ) -> CliResult:
        raw = self._runner.invoke(app, args, input=input)
        return CliResult(
            raw.exit_code,
            click.unstyle(raw.output),
            click.unstyle(raw.stderr or ""),
        )


@pytest.fixture()
def runner() -> _UnstylingRunner:
    """CliRunner whose output is always ANSI-free (works under FORCE_COLOR)."""
    return _UnstylingRunner()
