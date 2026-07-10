"""Regenerate ``requirements/constraints.txt`` via pip-compile.

Default mode overwrites the committed lock in place. ``--check`` compiles
to a scratch location and exits non-zero if the result differs from the
committed lock, without writing anything.

Inputs: ``pyproject.toml`` (direct runtime dependencies), ``requirements/dev.txt``
(unpinned dev tool names) and ``requirements/overrides.in`` (deliberate
transitive pins). The full transitive closure is pinned with ``==``,
extras stripped, no hashes.

``requirements/.dev-compile.in`` is a committed, derived copy of
``dev.txt`` (its editable self-install line stripped) — Renovate's
pip-compile manager reruns the exact command recorded in the lock
header, so that input must exist in the checked-out tree rather than
being generated and deleted at compile time.

This is a dev/CI reproducibility tool only: the published package's
dependency ranges, extras and entry points live in ``pyproject.toml`` and
are never derived from this lock.

The script refuses to run under a Python minor version other than the
devcontainer image's, since the resolved closure is Python-version
specific.
"""

from __future__ import annotations

import argparse
import contextlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / ".devcontainer" / "Dockerfile"
REQUIREMENTS_DIR = ROOT / "requirements"
CONSTRAINTS = REQUIREMENTS_DIR / "constraints.txt"
DEV_REQUIREMENTS = REQUIREMENTS_DIR / "dev.txt"
OVERRIDES = REQUIREMENTS_DIR / "overrides.in"
DEV_COMPILE_INPUT = REQUIREMENTS_DIR / ".dev-compile.in"

EDITABLE_SELF_INSTALL = "-e .[cli]"


def _devcontainer_python_minor() -> str:
    """Read the Python minor version pinned by the devcontainer image."""
    match = re.search(r"FROM\s+\S*python:(\d+\.\d+)", DOCKERFILE.read_text())
    if not match:
        sys.exit(f"could not find a 'FROM ...python:X.Y' line in {DOCKERFILE}")
    return match.group(1)


def _guard_python_minor() -> None:
    running = f"{sys.version_info.major}.{sys.version_info.minor}"
    required = _devcontainer_python_minor()
    if running != required:
        sys.exit(
            f"tools/lock.py must run under Python {required} "
            f"(the devcontainer image's minor version), got {running}"
        )


def _write_dev_compile_input() -> None:
    """Mirror dev.txt without its editable self-install line.

    A constraints file cannot contain an editable/unnamed requirement, so
    the ``-e .[cli]`` line dev.txt carries for local installs must not reach
    the compiled output. The project's own dependencies are already
    supplied via the ``pyproject.toml`` input.
    """
    lines = DEV_REQUIREMENTS.read_text().splitlines(keepends=True)
    filtered = [
        line
        for line in lines
        if line.partition("#")[0].strip() != EDITABLE_SELF_INSTALL
    ]
    DEV_COMPILE_INPUT.write_text("".join(filtered))


def _compile(output_file: Path) -> None:
    _write_dev_compile_input()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "piptools",
            "compile",
            "--quiet",
            "--strip-extras",
            "--extra=cli",
            f"--output-file={output_file}",
            str(Path("pyproject.toml")),
            str(DEV_COMPILE_INPUT.relative_to(ROOT)),
            str(OVERRIDES.relative_to(ROOT)),
        ],
        cwd=ROOT,
        check=True,
    )


def regenerate() -> None:
    _guard_python_minor()
    _compile(CONSTRAINTS.relative_to(ROOT))


def check() -> int:
    """Compile to a scratch file, seeded with the committed lock.

    Seeding lets pip-compile reuse already-pinned versions the same way
    an in-place regeneration would, instead of re-resolving unpinned dev
    tool names to whatever is newest at the moment ``--check`` happens to
    run — which would report drift even when no input changed. The
    dev-compile input always goes through the real committed path (never
    a scratch one) so the header pip-compile records — which orders input
    files by their literal argument string — stays byte-identical to a
    real regeneration; its prior content is restored afterward so
    ``--check`` still writes nothing durable.
    """
    _guard_python_minor()
    original_dev_input = (
        DEV_COMPILE_INPUT.read_text() if DEV_COMPILE_INPUT.exists() else None
    )
    with contextlib.ExitStack() as cleanup:
        if original_dev_input is None:
            cleanup.callback(DEV_COMPILE_INPUT.unlink, missing_ok=True)
        else:
            cleanup.callback(DEV_COMPILE_INPUT.write_text, original_dev_input)
        with tempfile.TemporaryDirectory() as scratch:
            scratch_file = Path(scratch) / "constraints.txt"
            if CONSTRAINTS.exists():
                scratch_file.write_text(CONSTRAINTS.read_text())
            _compile(scratch_file)
            fresh_constraints = scratch_file.read_text().replace(
                str(scratch_file), str(CONSTRAINTS.relative_to(ROOT))
            )
            fresh_dev_input = DEV_COMPILE_INPUT.read_text()
    committed_constraints = CONSTRAINTS.read_text() if CONSTRAINTS.exists() else ""
    committed_dev_input = original_dev_input or ""
    if (
        fresh_constraints == committed_constraints
        and fresh_dev_input == committed_dev_input
    ):
        return 0
    print(
        "requirements/constraints.txt or requirements/.dev-compile.in is "
        "stale; run `python tools/lock.py` to refresh.",
        file=sys.stderr,
    )
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the lock is up to date without writing",
    )
    args = parser.parse_args()
    if args.check:
        return check()
    regenerate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
