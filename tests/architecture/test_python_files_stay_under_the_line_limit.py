"""Architecture invariant: no tracked Python file runs past 1000 lines.

Files past that size had grown along seams nobody split: one per command,
resource area or concern, with helpers that several of them shared. Splitting
them afterwards took one refactor per file. This guard fails as soon as one
crosses the limit again, while the split is still small.

Only tracked files count, so a scratch copy or a worktree under the checkout
never trips it.
"""

import pathlib
import subprocess

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_LINE_LIMIT = 1000


def _tracked_python_files(root: pathlib.Path) -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return [path for path in listed.stdout.split("\0") if path]


def _line_count(path: pathlib.Path) -> int:
    # Iterating the file splits on newlines only, as Python counts lines;
    # str.splitlines() would also split on a form feed inside a string.
    with path.open(encoding="utf-8", errors="replace") as source:
        return sum(1 for _ in source)


def _oversized_python_files(root: pathlib.Path) -> dict[str, int]:
    return {
        path: lines
        for path in _tracked_python_files(root)
        if (lines := _line_count(root / path)) > _LINE_LIMIT
    }


def test_no_tracked_python_file_exceeds_the_line_limit() -> None:
    oversized = _oversized_python_files(_REPO_ROOT)

    assert not oversized, (
        f"Split these along their seams; each is over {_LINE_LIMIT} lines: "
        f"{oversized}"
    )


def _write_lines(path: pathlib.Path, count: int, line: str = "x = 1") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{line}\n" * count, encoding="utf-8")


def _git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, capture_output=True, check=True)


def test_the_guard_reports_only_tracked_files_over_the_limit(
    tmp_path: pathlib.Path,
) -> None:
    _git(tmp_path, "init", "--quiet")
    _write_lines(tmp_path / "src" / "too_long.py", _LINE_LIMIT + 1)
    _write_lines(tmp_path / "src" / "at_the_limit.py", _LINE_LIMIT)
    _git(tmp_path, "add", "src")
    _write_lines(tmp_path / "scratch" / "untracked.py", _LINE_LIMIT + 1)

    assert _oversized_python_files(tmp_path) == {"src/too_long.py": _LINE_LIMIT + 1}


def test_a_form_feed_inside_a_string_does_not_count_as_a_line(
    tmp_path: pathlib.Path,
) -> None:
    source = tmp_path / "form_feed.py"
    _write_lines(source, _LINE_LIMIT, line='x = "a\fb"')

    assert _line_count(source) == _LINE_LIMIT
