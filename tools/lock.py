"""Regenerate ``requirements/constraints.txt`` via pip-compile.

Default mode overwrites the committed lock in place, keeping every pin it
already records. ``--upgrade-package NAME`` (repeatable) re-resolves just
the named packages, which is how a single pin is moved to clear an advisory.
``--check`` compiles to a scratch location and exits non-zero if the result
differs from the committed lock, without writing anything.

Inputs: ``pyproject.toml`` (direct runtime dependencies), the committed
``requirements/dev-compile.in`` (unpinned dev tool names) and
``requirements/overrides.in`` (deliberate transitive pins). The full
transitive closure is pinned with ``==``, all extras resolved and then
stripped, no hashes.

``requirements/dev-compile.in`` is a committed source file that
``dev.txt`` references — Renovate's pip-compile manager reruns the exact
command recorded in the lock header, so that input must exist in the
checked-out tree.

This is a dev/CI reproducibility tool only: the published package's
dependency ranges, extras and entry points live in ``pyproject.toml`` and
are never derived from this lock.

The script refuses to run under a Python minor version other than the
devcontainer image's, since the resolved closure is Python-version
specific.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / ".devcontainer" / "Dockerfile"
PYPROJECT = ROOT / "pyproject.toml"
REQUIREMENTS_DIR = ROOT / "requirements"
CONSTRAINTS = REQUIREMENTS_DIR / "constraints.txt"
DEV_COMPILE_INPUT = REQUIREMENTS_DIR / "dev-compile.in"
OVERRIDES = REQUIREMENTS_DIR / "overrides.in"


def _named(path: Path) -> str:
    """Name a repository file the way the docs and the lock header do.

    Always forward slashes: these names are compared against the committed
    lock's generated header and quoted in diagnostics, so they must not
    change shape with the operating system running the compiler.
    """
    return path.relative_to(ROOT).as_posix()


def devcontainer_python_minor() -> str:
    """Read the Python minor version pinned by the devcontainer image."""
    match = re.search(
        r"FROM\s+\S*python:(\d+\.\d+)", DOCKERFILE.read_text(encoding="utf-8")
    )
    if not match:
        sys.exit(f"could not find a 'FROM ...python:X.Y' line in {DOCKERFILE}")
    return match.group(1)


def _guard_python_minor() -> None:
    running = f"{sys.version_info.major}.{sys.version_info.minor}"
    required = devcontainer_python_minor()
    if running != required:
        sys.exit(
            f"tools/lock.py must run under Python {required} "
            f"(the devcontainer image's minor version), got {running}"
        )


def _compile(output_file: Path, upgrade_packages: Sequence[str] = ()) -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "piptools",
            "compile",
            "--quiet",
            "--all-extras",
            "--strip-extras",
            f"--output-file={output_file.as_posix()}",
            *(f"--upgrade-package={name}" for name in upgrade_packages),
            _named(PYPROJECT),
            _named(DEV_COMPILE_INPUT),
            _named(OVERRIDES),
        ],
        cwd=ROOT,
        check=True,
    )


def regenerate(upgrade_packages: Sequence[str] = ()) -> int:
    _guard_python_minor()
    _compile(CONSTRAINTS.relative_to(ROOT), upgrade_packages)
    return 0


def check() -> int:
    """Compile to a scratch file, seeded with the committed lock.

    Seeding lets pip-compile reuse already-pinned versions the same way
    an in-place regeneration would, instead of re-resolving unpinned dev
    tool names to whatever is newest at the moment ``--check`` happens to
    run — which would report drift even when no input changed.
    """
    _guard_python_minor()
    with tempfile.TemporaryDirectory() as scratch:
        scratch_file = Path(scratch) / "constraints.txt"
        if CONSTRAINTS.exists():
            shutil.copyfile(CONSTRAINTS, scratch_file)
        _compile(scratch_file)
        fresh = scratch_file.read_text(encoding="utf-8").replace(
            scratch_file.as_posix(), _named(CONSTRAINTS)
        )
    committed = CONSTRAINTS.read_text(encoding="utf-8") if CONSTRAINTS.exists() else ""
    if fresh == committed:
        return 0
    print(
        f"{_named(CONSTRAINTS)} is stale; run `python tools/lock.py` to refresh.",
        file=sys.stderr,
    )
    return 1


def _report_compiler_failure(failure: subprocess.CalledProcessError) -> int:
    """Turn an expected compiler failure into a repair-oriented diagnostic.

    pip-compile has already written its own resolution error to stderr; a
    Python traceback on top of it only buries the part a contributor acts on.
    """
    print(
        f"pip-compile exited {failure.returncode}: "
        f"{_named(CONSTRAINTS)} cannot be compiled from "
        f"{_named(PYPROJECT)}, {_named(DEV_COMPILE_INPUT)} and "
        f"{_named(OVERRIDES)} (see the compiler output above).\n"
        "Resolve the contradiction between those source inputs, then "
        "regenerate the lock with `python tools/lock.py`.",
        file=sys.stderr,
    )
    return failure.returncode or 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the lock is up to date without writing",
    )
    parser.add_argument(
        "--upgrade-package",
        action="append",
        default=[],
        metavar="NAME",
        help="re-resolve NAME instead of keeping its pin (repeatable)",
    )
    args = parser.parse_args(argv)
    if args.check and args.upgrade_package:
        parser.error(
            "--upgrade-package moves pins, so it cannot be combined with --check"
        )
    run = check if args.check else partial(regenerate, args.upgrade_package)
    try:
        return run()
    except subprocess.CalledProcessError as failure:
        return _report_compiler_failure(failure)


if __name__ == "__main__":
    sys.exit(main())
