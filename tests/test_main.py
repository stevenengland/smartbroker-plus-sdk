"""``python -m smartbroker_plus_sdk`` enters the sbplus CLI."""

import os
import subprocess
import sys
from importlib import metadata


def _run_module(*args: str) -> subprocess.CompletedProcess[str]:
    environment = {
        key: value for key, value in os.environ.items() if key != "FORCE_COLOR"
    }
    environment["NO_COLOR"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "smartbroker_plus_sdk", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=environment,
        check=False,
    )


def test_module_version_reports_the_installed_distribution() -> None:
    # when
    result = _run_module("--version")

    # then
    assert result.returncode == 0
    assert result.stdout.splitlines()[0] == (
        f"sbplus {metadata.version('smartbroker-plus-sdk')}"
    )


def test_module_without_arguments_shows_sbplus_usage() -> None:
    # when
    result = _run_module()

    # then — the same no-arguments behaviour as the sbplus console script
    assert result.returncode == 2
    assert "Usage: sbplus" in result.stdout + result.stderr
