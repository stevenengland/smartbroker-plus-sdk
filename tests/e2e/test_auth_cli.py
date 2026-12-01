"""CLI E2E tests for the auth command group.

Covers:
- ``sbplus auth status --all`` → exit 0 and stdout lists the seeded
  credential by its alias with VALID status
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import pytest

CliRunner = Callable[..., subprocess.CompletedProcess[str]]

_SEEDED_ALIAS = "wiremock"


@pytest.mark.e2e
def test_auth_status_all(cli_runner: CliRunner) -> None:
    """``sbplus auth status --all`` lists cached account with VALID status."""
    result = cli_runner("auth", "status", "--all")
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _SEEDED_ALIAS in result.stdout
    assert "VALID" in result.stdout
