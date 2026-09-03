"""Verify Renovate's extraction report owns the compiled dependency graph.

Renovate's native ``pip-compile`` manager is the sole owner of
``requirements/constraints.txt``. It discovers the source inputs from the
generated header of that compiled lock and associates each of them with it,
which is what makes a runtime range-floor update arrive together with the
regenerated lock.

This guard reads the report Renovate writes with ``--report-type=file`` and
asserts exactly that ownership graph — nothing else:

* ``pyproject.toml`` is associated with the compiled lock,
* ``requirements/dev-compile.in`` is associated with the compiled lock,
* ``requirements/overrides.in`` is either associated with it or, when the
  override input holds only comments and Renovate extracts no package file
  for it, named in the compiled lock's generated header.

Configuration schema validation belongs to ``renovate-config-validator``, and
rule precedence belongs to Renovate itself; neither is checked here. Required
field shapes are validated — a report the guard cannot read says so rather
than blaming the configuration for owning nothing — unknown report fields are
ignored, and report
problems are not inspected at all — local-platform extraction legitimately
warns about a missing GitHub token, a comments-only override input, the
``requires-python`` marker and build-system requirements.

Standard library only, so it runs before the development environment exists.

Usage::

    python tools/renovate_guard.py --report renovate-report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Mapping, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent

MANAGER = "pip-compile"
COMPILED_LOCK = "requirements/constraints.txt"
RUNTIME_INPUT = "pyproject.toml"
DEVELOPMENT_INPUT = "requirements/dev-compile.in"
OVERRIDE_INPUT = "requirements/overrides.in"


class _UnreadableReport(Exception):
    """The report does not have the structure Renovate documents."""


def _mapping(candidate: object, described_as: str) -> Mapping[str, object]:
    """Return ``candidate`` as a mapping, or complain about its shape.

    A structural surprise is never coerced away: a report the guard cannot
    read has to be distinguishable from one that legitimately owns nothing.
    """
    if isinstance(candidate, Mapping):
        return {str(key): node for key, node in candidate.items()}
    raise _UnreadableReport(f"the extraction report cannot be read: {described_as}")


def _pip_compile_entries(report: object) -> Optional[List[object]]:
    """Collect the manager's package-file entries across all repositories.

    Returns ``None`` when no repository reports the manager at all, which is
    a different failure from a repository reporting it with no entries.

    Raises:
        _UnreadableReport: The report's structure is not the documented one.
    """
    entries: Optional[List[object]] = None
    top_level = _mapping(report, "it is not an object")
    repositories = _mapping(
        top_level.get("repositories"), '"repositories" is not an object'
    )
    for name, repository in repositories.items():
        details = _mapping(repository, f'repository "{name}" is not an object')
        package_files = _mapping(
            details.get("packageFiles"),
            f'"packageFiles" of repository "{name}" is not an object',
        )
        section = package_files.get(MANAGER)
        if section is None:
            continue
        if not isinstance(section, list):
            raise _UnreadableReport(
                f"the extraction report cannot be read: the {MANAGER} section "
                f'of repository "{name}" is not a list'
            )
        entries = (entries or []) + list(section)
    return entries


def _owned_source_input(
    entry: object, position: int
) -> Tuple[Optional[str], List[str]]:
    """Return the source input owning the compiled lock, plus shape complaints."""
    malformed = f"{MANAGER} entry {position} in the extraction report is malformed"
    if not isinstance(entry, Mapping):
        return None, [f"{malformed}: not an object"]
    package_file = entry.get("packageFile")
    lock_files = entry.get("lockFiles")
    if not isinstance(package_file, str):
        return None, [f'{malformed}: "packageFile" is not a string']
    if not isinstance(lock_files, list) or not all(
        isinstance(lock, str) for lock in lock_files
    ):
        return None, [
            f'{malformed} ({package_file}): "lockFiles" is not a list of strings'
        ]
    if COMPILED_LOCK in lock_files:
        return package_file, []
    return None, []


def _generated_header(compiled_lock: str) -> str:
    """Return the leading comment block pip-compile writes into the lock."""
    header: List[str] = []
    for line in compiled_lock.splitlines():
        if not line.startswith("#"):
            break
        header.append(line)
    return "\n".join(header)


def check(report: object, compiled_lock: str) -> List[str]:
    """Check the ownership graph and return every failure found.

    Args:
        report: The parsed Renovate extraction report.
        compiled_lock: The contents of the compiled lock; only its generated
            header is consulted.

    Returns:
        One message per broken ownership contract or malformed required
        field, empty when the report is as expected.
    """
    try:
        entries = _pip_compile_entries(report)
    except _UnreadableReport as unreadable:
        return [str(unreadable)]
    if entries is None:
        return [
            f"the extraction report has no {MANAGER} package files; {COMPILED_LOCK} is unowned"
        ]

    failures: List[str] = []
    owners = set()
    for position, entry in enumerate(entries, start=1):
        owner, complaints = _owned_source_input(entry, position)
        failures.extend(complaints)
        if owner is not None:
            owners.add(owner)

    for source_input in (RUNTIME_INPUT, DEVELOPMENT_INPUT):
        if source_input not in owners:
            failures.append(
                f"{source_input} is not associated with {COMPILED_LOCK} in the extraction report"
            )

    if OVERRIDE_INPUT not in owners and OVERRIDE_INPUT not in _generated_header(
        compiled_lock
    ):
        failures.append(
            f"{OVERRIDE_INPUT} is neither associated with {COMPILED_LOCK} in the "
            f"extraction report nor named in its generated header",
        )
    return failures


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the guard over a report file and report the outcome."""
    parser = argparse.ArgumentParser(
        description="check Renovate's compiled-lock ownership"
    )
    parser.add_argument(
        "--report",
        required=True,
        help="Renovate extraction report written with --report-type=file",
    )
    parser.add_argument(
        "--lock", default=str(ROOT / COMPILED_LOCK), help="path to the compiled lock"
    )
    args = parser.parse_args(argv)

    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    failures = check(report, Path(args.lock).read_text(encoding="utf-8"))
    if failures:
        print(f"Renovate does not own {COMPILED_LOCK} as required:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print(f"extraction report: all {COMPILED_LOCK} ownership associations present")
    return 0


if __name__ == "__main__":
    sys.exit(main())
