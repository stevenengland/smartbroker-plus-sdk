"""Run pytest with marker presets and optional short mode.

Flags (parsed and stripped from argv before pytest sees it):

``--short``
    Filter pytest output down to failures/summary lines only.
``--e2e``
    Run only ``e2e``-marked tests (coverage forced off).
``--all``
    Run unit + e2e tests in one pass (coverage stays on unless
    ``--no-cov`` is also passed). Mutually exclusive with ``--e2e``.
``--sandbox[=TIER]``
    Run only ``sandbox_<TIER>``-marked tests (coverage forced off).
    TIER ∈ {reachability, readonly, mutating, pkce_roundtrip}. Bare ``--sandbox``
    aliases ``--sandbox=readonly``.
``--no-cov``
    Disable coverage collection.

Everything else in argv is forwarded to pytest unchanged.

Targeted invocation
-------------------
Positional args that look like test targets (``*.py``, contain ``/`` or
``::``) are forwarded to pytest as-is, and three things change:

1. The default ``-m "not e2e"`` marker is overridden with an expression that
   matches every marker, so an explicit ``tests/e2e/test_foo.py`` actually
   runs without also passing ``--e2e``. Emitting no ``-m`` at all would not
   achieve that: pytest then applies the ``-m "not e2e"`` from ``addopts``
   in ``setup.cfg`` as the only filter and deselects the lot. Explicit
   targets also lift the e2e and sandbox collection guards; the artifact
   guard lifts only for a target inside ``tests/artifacts``.
2. The hardcoded project root (``.``) is omitted so pytest only collects
   the requested targets.
3. Coverage is auto-disabled (the project-wide 90% gate can't be met
   from a single file). Pass ``--e2e`` / ``--all`` if you want different
   marker behavior on top of this.

``-k EXPR`` is unaffected because ``EXPR`` isn't path-shaped.

Examples::

    # full suite (unit only) with terse output
    python tools/tests.py --short

    # single test by nodeid
    python tools/tests.py --short tests/unit/auth/test_x.py::TestY::test_z

    # e2e file without --e2e (default marker overridden)
    python tools/tests.py --short tests/e2e/test_foo.py

    # filter by name; no target path → marker still applies
    python tools/tests.py --short -k "pagination"
"""

import os
import re
import subprocess  # noqa: S404
import sys
from pathlib import Path

from strip_ansi import strip_ansi

_COLLECT_ENABLED = "1"
_ARTIFACT_TIER = Path(__file__).resolve().parent.parent / "tests" / "artifacts"

# ``addopts`` in setup.cfg always contributes ``-m "not e2e"``, so a branch that
# means "select everything" has to say so — the absence of a command-line ``-m``
# leaves the config filter in force rather than lifting it.
_EVERY_MARKER = "e2e or not e2e"


def _extract_no_cov(argv: list[str]) -> bool:
    if "--no-cov" in argv:
        argv.remove("--no-cov")
        return True
    return False


def _extract_sandbox(argv: list[str]) -> str | None:
    for idx, arg in enumerate(argv):
        if arg == "--sandbox":
            argv.pop(idx)
            return "readonly"
        if arg.startswith("--sandbox="):
            tier = arg[len("--sandbox=") :]
            argv.pop(idx)
            return tier if tier else "readonly"
    return None


def _looks_like_target(arg: str) -> bool:
    """Return True if ``arg`` looks like a pytest path or nodeid.

    Detection is lexical:
    * contains ``::`` (nodeid)
    * ends with ``.py``
    * contains a path separator (``/`` or ``\\``)

    Flag values like ``-k EXPR`` are not matched because ``EXPR``
    typically has none of the above.
    """
    if arg.startswith("-"):
        return False
    return "::" in arg or arg.endswith(".py") or "/" in arg or "\\" in arg


def _has_explicit_targets(argv: list[str]) -> bool:
    return any(_looks_like_target(a) for a in argv)


def _targets_artifact_tier(argv: list[str]) -> bool:
    """Return True if any target lies inside ``tests/artifacts``.

    The tier builds virtual environments and installs from the network, so a
    broad target such as ``tests/`` must not pull it in.
    """
    for arg in argv:
        if not _looks_like_target(arg):
            continue
        target = Path(arg.split("::", 1)[0]).resolve()
        if target == _ARTIFACT_TIER or _ARTIFACT_TIER in target.parents:
            return True
    return False


def _build_marker_args(argv: list[str], has_targets: bool = False) -> list[str]:
    """Build pytest marker/coverage flags based on selection flags.

    When ``has_targets`` is True, the default marker is replaced by one that
    matches everything; the caller explicitly named targets and the wrapper
    honors that choice over the ``addopts`` default.
    ``--e2e`` / ``--all`` still override marker behavior when present.
    """
    no_cov = _extract_no_cov(argv)
    want_all = "--all" in argv
    want_e2e = "--e2e" in argv
    if want_all and want_e2e:
        print("Error: --all and --e2e are mutually exclusive.")
        sys.exit(2)
    if want_all:
        argv.remove("--all")
        os.environ["E2E_COLLECT"] = _COLLECT_ENABLED
        extra = ["-m", _EVERY_MARKER]
        if no_cov:
            extra.append("--no-cov")
        return extra
    if want_e2e:
        argv.remove("--e2e")
        os.environ["E2E_COLLECT"] = _COLLECT_ENABLED
        return ["-m", "e2e", "--no-cov"]
    sandbox_tier = _extract_sandbox(argv)
    if sandbox_tier is not None:
        os.environ["SANDBOX_COLLECT"] = _COLLECT_ENABLED
        return ["-m", f"sandbox_{sandbox_tier}", "--no-cov", "-s"]
    if has_targets:
        os.environ["E2E_COLLECT"] = _COLLECT_ENABLED
        os.environ["SANDBOX_COLLECT"] = _COLLECT_ENABLED
        if _targets_artifact_tier(argv):
            os.environ["ARTIFACT_COLLECT"] = _COLLECT_ENABLED
        return ["-m", _EVERY_MARKER, "--no-cov"]
    extra = ["-m", "not e2e"]
    if no_cov:
        extra.append("--no-cov")
    return extra


_LOG_REPLAY = re.compile(r"^ERROR {2,}[\w.]+:[\w./-]+:\d+\b")

# A run that selected nothing reports neither "passed" nor "failed", so without
# this it is filtered out entirely and a non-zero exit prints no output at all.
# Deselections are only interesting when *everything* was deselected — an
# ordinary partial deselection stays out of the way. Anchoring the deselection
# count to the start of the line is what draws that line: a summary that opens
# with it deselected everything, while a partial one is preceded by the counts
# that did select something. Nothing may follow the count, because pytest folds
# warning and error tallies into the same summary.
_EMPTY_RUN = re.compile(
    r"\bno tests (?:ran|collected)\b|\b0 selected\b|^=*\s*\d+ deselected\b"
)


def _is_relevant_pytest_line(line: str) -> bool:
    if line.startswith("PASSED"):
        return False
    if _LOG_REPLAY.match(line):
        return False
    is_coverage = "coverage" in line.lower() and "CoverageWarning" not in line
    is_test_result = "passed" in line or "failed" in line
    is_failure = line.startswith("FAILED") or line.startswith("ERROR")
    is_error_detail = line.startswith("E   ") or line.startswith(">   ")
    is_empty_run = _EMPTY_RUN.search(line) is not None
    return any((is_failure, is_test_result, is_coverage, is_error_detail, is_empty_run))


def _compose_cmd(argv: list[str], has_targets: bool) -> list[str]:
    marker_args = _build_marker_args(argv, has_targets)
    base = ["python", "-m", "pytest"]
    if not has_targets:
        base.append(".")
    return base + ["-rA"] + marker_args + argv


def call_pytest_short(argv: list[str]) -> dict[str, str]:
    has_targets = _has_explicit_targets(argv)
    cmd = _compose_cmd(argv, has_targets)

    pytest_run = subprocess.run(  # noqa: S603
        cmd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    lines = (pytest_run.stdout + pytest_run.stderr).splitlines()
    lines = [strip_ansi(line) for line in lines]
    keep = [line for line in lines if _is_relevant_pytest_line(line)]

    return {
        "status": "passed" if pytest_run.returncode == 0 else "failed",
        "summary": "\n".join(keep),
    }


def call_pytest(argv: list[str]) -> None:
    has_targets = _has_explicit_targets(argv)
    cmd = _compose_cmd(argv, has_targets)
    cmd = [c for c in cmd if c != "-rA"]  # live mode uses pytest defaults

    print("** PYTEST **")
    try:
        subprocess.run(cmd, check=True)  # noqa: S607, S603
    except FileNotFoundError:
        print("Module pytest not found. Please make sure it is installed.")
        sys.exit(1)

    print("Calling PyTest completed successfully.")


if __name__ == "__main__":
    argv = sys.argv[1:]

    if "--short" in argv:
        argv.remove("--short")
        output = call_pytest_short(argv)
        print(output["summary"])
        if output["status"] == "failed":
            sys.exit(1)
    else:
        call_pytest(argv)
