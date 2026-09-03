"""Verify every third-party GitHub Action is pinned to a commit SHA.

A workflow that holds write permissions executes whatever commit the
referenced tag points at when the job runs. A tag is mutable, so review of
the action's code is only worth something when the reference names an
immutable 40-character commit SHA.

Standard library only, so it runs before the development environment exists.

Usage::

    python tools/pin_guard.py
    python tools/pin_guard.py --workflows .github/workflows
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent

WORKFLOWS = ".github/workflows"
WORKFLOW_GLOBS = ("*.yml", "*.yaml")

LOCAL_ACTION = "./"
NAMESPACE = "/"

_USES = re.compile(r"^\s*(?:-\s+)?uses\s*:\s*(?P<reference>\S+)")
_COMMIT_SHA = re.compile(r"^[0-9a-f]{40}$")

ALLOWLIST = (
    ("actions/", "first-party GitHub, sharing a trust boundary with the runner"),
    (
        "pypa/gh-action-pypi-publish",
        "that project's own recommended ref; the publish jobs authenticate by "
        "OIDC trusted publishing and hold no long-lived token",
    ),
)


def _is_excluded_by(action: str, excluded: str) -> bool:
    """Match an action against one allowlist entry.

    An entry ending in a slash names a whole namespace; anything else names
    one repository exactly, so a repository whose name merely starts with an
    excluded one is not covered by it.
    """
    if excluded.endswith(NAMESPACE):
        return action.startswith(excluded)
    return action == excluded


def _is_allowlisted(action: str) -> bool:
    """Report whether an action is deliberately excluded from pinning."""
    return any(_is_excluded_by(action, excluded) for excluded, _ in ALLOWLIST)


def _unpinned_reference(line: str) -> Optional[str]:
    """Return the action reference on this line when it needs pinning.

    An action living in this repository is referenced by path and carries no
    upstream commit to pin, and the allowlisted references are excluded by
    the decisions recorded above.
    """
    match = _USES.match(line)
    if match is None:
        return None
    reference = match.group("reference")
    if reference.startswith(LOCAL_ACTION):
        return None
    action, _, ref = reference.partition("@")
    if _is_allowlisted(action) or _COMMIT_SHA.match(ref):
        return None
    return reference


def check(workflow_text: str, source: str) -> List[str]:
    """Check one workflow's action references and return every failure found.

    Args:
        workflow_text: The contents of a workflow file.
        source: How to name the file in a failure message.

    Returns:
        One message per unpinned reference, empty when all are pinned.
    """
    failures: List[str] = []
    for number, line in enumerate(workflow_text.splitlines(), start=1):
        reference = _unpinned_reference(line)
        if reference is not None:
            failures.append(
                f"{source}:{number}: {reference} is not pinned to a commit SHA"
            )
    return failures


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the guard over a workflow directory and report the outcome."""
    parser = argparse.ArgumentParser(
        description="check third-party GitHub Actions are pinned to commit SHAs"
    )
    parser.add_argument(
        "--workflows",
        default=str(ROOT / WORKFLOWS),
        help="directory holding the workflow files",
    )
    args = parser.parse_args(argv)

    directory = Path(args.workflows)
    workflows = sorted(
        workflow for glob in WORKFLOW_GLOBS for workflow in directory.glob(glob)
    )

    if not workflows:
        print(f"no workflow files found in {directory}", file=sys.stderr)
        return 1

    failures: List[str] = []
    for workflow in workflows:
        failures.extend(check(workflow.read_text(encoding="utf-8"), str(workflow)))

    if failures:
        print("third-party actions must be pinned to a commit SHA:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print("workflows: every third-party action is pinned to a commit SHA")
    return 0


if __name__ == "__main__":
    sys.exit(main())
