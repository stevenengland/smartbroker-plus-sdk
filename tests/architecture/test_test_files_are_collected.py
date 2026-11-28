"""Architecture invariant: no tracked test module sits where pytest never looks.

``norecursedirs`` in ``setup.cfg`` lists the bare pattern ``tools`` to keep the
top-level scripts out of ``--doctest-modules``. pytest matches a pattern without
a separator against every directory's own name, so ``tests/tools/`` was skipped
as well, and the tests in it never ran in the default suite or in CI. Nothing
failed: a test that is never collected cannot go red.

This guard walks every tracked test module under ``tests/``, as pytest's loaded
``python_files`` defines one, and fails on one whose directory, or any directory
above it, matches a loaded ``norecursedirs`` pattern the way pytest matches it.
"""

import fnmatch
import os
import pathlib
import subprocess
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _tracked_test_modules(file_patterns: list[str]) -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "tests"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return [
        path
        for path in listed.stdout.split("\0")
        if path
        and any(
            fnmatch.fnmatch(pathlib.PurePosixPath(path).name, pattern)
            for pattern in file_patterns
        )
    ]


def _skipped_by(directory: str, patterns: list[str]) -> bool:
    """Report whether pytest's ``norecursedirs`` matching skips ``directory``.

    Ports ``fnmatch_ex`` from ``_pytest/pathlib.py``, which pytest applies to the
    directory's absolute path. On Windows a pattern with only ``/`` separators
    has them turned into ``os.sep``. A pattern without ``os.sep`` is matched
    against the directory's own name. One with ``os.sep`` is matched against the
    whole absolute path, prefixed with ``*`` and ``os.sep`` when the pattern is
    relative, so it is anchored at any depth.

    Args:
        directory: A repo-relative posix directory path.
        patterns: The ``norecursedirs`` patterns.

    Returns:
        ``True`` when any pattern skips the directory.
    """
    path = _REPO_ROOT / directory
    return any(_fnmatch_ex(pattern, path) for pattern in patterns)


def _fnmatch_ex(pattern: str, path: pathlib.Path) -> bool:
    if sys.platform.startswith("win") and os.sep not in pattern and "/" in pattern:
        pattern = pattern.replace("/", os.sep)
    if os.sep not in pattern:
        return fnmatch.fnmatch(path.name, pattern)
    if path.is_absolute() and not os.path.isabs(pattern):
        pattern = f"*{os.sep}{pattern}"
    return fnmatch.fnmatch(str(path), pattern)


def _skipping_ancestor(module: str, patterns: list[str]) -> str:
    for parent in reversed(pathlib.PurePosixPath(module).parents):
        directory = parent.as_posix()
        if directory != "." and _skipped_by(directory, patterns):
            return directory
    return ""


@pytest.mark.parametrize(
    ("directory", "patterns", "skipped"),
    [
        ("tests/tools", ["tools"], True),
        ("tools", ["tools"], True),
        ("tests/tooling", ["tools"], False),
        ("tests/assets", ["tests/assets"], True),
        ("tests/assets_extra", ["tests/assets"], False),
        ("tests/cli/__pycache__", ["__pycache__"], True),
        ("tests", ["*/tests"], True),
        ("tests/cli", ["*/tests"], False),
        ("tests/cli", ["tests/*"], True),
    ],
)
def test_skip_matching_follows_pytest(
    directory: str, patterns: list[str], skipped: bool
) -> None:
    assert _skipped_by(directory, patterns) is skipped


def test_every_tracked_test_module_is_collected(pytestconfig: pytest.Config) -> None:
    patterns: list[str] = pytestconfig.getini("norecursedirs")
    hidden = {
        module: ancestor
        for module in _tracked_test_modules(pytestconfig.getini("python_files"))
        if (ancestor := _skipping_ancestor(module, patterns))
    }
    assert not hidden, (
        "These test modules are never collected, because norecursedirs skips a "
        f"directory above them: {hidden}. Move them, or narrow the pattern."
    )
