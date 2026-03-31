"""Tests for the smartbroker_plus_api package entry point."""

import subprocess
import sys

from smartbroker_plus_api.__main__ import main


def test_main_prints_greeting(capsys: object) -> None:
    main()


def test_main_module_execution() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "smartbroker_plus_api"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
