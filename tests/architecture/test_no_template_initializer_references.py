"""Architecture invariant: the template initializer stays deleted.

This repository began as a template and carried a one-shot initializer that
rewrote placeholder names and then deleted itself. It was never run here, and
its name survived in configuration comments, a documentation table and the
secrets baseline long after it stopped meaning anything. A stale reference to a
script nobody can open is worse than no reference at all, so the whole tracked
tree is searched for it.

The needles are assembled from segments so that this guard does not match its
own source.
"""

import pathlib
import subprocess

_ROOT = pathlib.Path(__file__).parents[2]
_INITIALIZER = "".join(("init", "_project.sh"))
_BARE_METAL = "".join(("setup", "_bare_metal.sh"))


def _mentions(needle: str) -> list[str]:
    found = subprocess.run(
        ["git", "grep", "-n", needle],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return found.stdout.splitlines()


def test_no_tracked_file_names_the_template_initializer() -> None:
    offenders = _mentions(_INITIALIZER)
    assert not offenders, (
        f"{_INITIALIZER} was deleted, but is still named in: {offenders}. "
        "Reconcile each reference rather than restoring the script."
    )


def test_no_tracked_file_names_the_missing_bare_metal_script() -> None:
    offenders = _mentions(_BARE_METAL)
    assert not offenders, (
        f"{_BARE_METAL} has never existed in this repository, but is named "
        f"in: {offenders}. Remove the reference."
    )


def test_the_guard_finds_a_string_that_is_really_there() -> None:
    assert _mentions("smartbroker_plus_sdk")
