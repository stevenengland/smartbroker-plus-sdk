"""Shared detection of a ``bash`` that can run the dev container's scripts.

The dev container ships shell scripts, and the guards that exercise them need a
``bash`` that works -- which is not the same as one that exists. A contributor
without one cannot open the dev container at all, and skipping is kinder than
failing their whole suite for a tool the rest of it never uses.
"""

import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Optional

import pytest


def _bash_candidates() -> Iterator[str]:
    """Yield the bash executables worth trying, best guess first."""
    on_path = shutil.which("bash")
    if on_path:
        yield on_path
    git = shutil.which("git")
    if git:
        shipped_with_git = Path(git).resolve().parents[1] / "bin" / "bash.exe"
        if shipped_with_git.is_file():
            yield str(shipped_with_git)


def _usable_bash() -> Optional[str]:
    """Return a bash that can actually run something, or ``None``.

    Existing is not the same as working. On a Windows runner the ``bash`` on
    the PATH is the one in System32: the launcher for the Windows Subsystem
    for Linux, which exits 1 with "has no installed distributions" because
    none is installed. The bash a Windows contributor really uses ships with
    Git, next to ``git`` itself -- so ask each candidate to run a command and
    believe the first one that can.
    """
    for candidate in _bash_candidates():
        probe = subprocess.run(
            [candidate, "-c", "exit 0"],
            capture_output=True,
            check=False,
        )
        if probe.returncode == 0:
            return candidate
    return None


BASH = _usable_bash()

needs_bash = pytest.mark.skipif(
    BASH is None,
    reason="the dev container scripts are bash scripts and no working bash was found",
)
