"""CLI E2E tests for the auth command group.

Covers:
- ``sbplus auth status --all`` → exit 0 and stdout contains account key
  with FAKE_CLIENT_ID and VALID status
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._support import FAKE_CLIENT_ID

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_auth_status_all(cli_runner: CliRunner) -> None:
    """``sbplus auth status --all`` lists cached account with VALID status."""
    result = cli_runner("auth", "status", "--all")
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert FAKE_CLIENT_ID in result.stdout
    assert "VALID" in result.stdout
