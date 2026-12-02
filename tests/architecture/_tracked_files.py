"""The tracked Python sources a sweep reads.

Asking git rather than walking the directories drops pytest's scratch tree
and every cache by construction, and the index includes a staged new file,
which is what a commit hook sees.
"""

import pathlib
import subprocess

_ROOT = pathlib.Path(__file__).parents[2]


def tracked_python_files(*roots: str) -> list[str]:
    """Every tracked ``*.py`` file under ``roots``, repository-relative and sorted."""
    listed = subprocess.run(
        ["git", "ls-files", "--", *roots],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return sorted(line for line in listed.stdout.splitlines() if line.endswith(".py"))
