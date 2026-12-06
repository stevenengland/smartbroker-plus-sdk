"""The tracked files a sweep reads.

Asking git rather than walking the directories drops pytest's scratch tree
and every cache by construction, and the index includes a staged new file,
which is what a commit hook sees.
"""

import pathlib
import subprocess

_ROOT = pathlib.Path(__file__).parents[2]


def tracked_files(*pathspecs: str, root: pathlib.Path = _ROOT) -> list[str]:
    """Every file tracked in ``root`` matching ``pathspecs`` (all of them when none), relative and sorted."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", *pathspecs],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return sorted(path for path in listed.stdout.split("\0") if path)


def tracked_python_files(*roots: str) -> list[str]:
    """Every tracked ``*.py`` file under ``roots``, repository-relative and sorted."""
    return [path for path in tracked_files(*roots) if path.endswith(".py")]
