"""Run quality checks (Black, Flake8, MyPy, Pyright, actionlint, ShellCheck).

Default: live/verbose output (every tool streams to stdout).
``--short``: one-line summary per tool on success; full output only for
failures. Mirrors the convention used by ``tools/tests.py --short``.

Targeted invocation
-------------------
Positional args select a specific tool and/or narrow the check to specific
paths. ``--short`` / other flags may appear anywhere (parsed before
positional parsing).

Examples::

    # all tools, project-wide (default)
    python tools/checks.py
    python tools/checks.py --short

    # only one tool, project-wide
    python tools/checks.py flake8
    python tools/checks.py --short mypy

    # only one tool, narrowed to paths
    python tools/checks.py flake8 src/foo.py
    python tools/checks.py --short mypy src/foo.py src/bar.py

    # all tools, narrowed to paths
    python tools/checks.py src/foo.py
    python tools/checks.py --short src/foo.py tests/unit/test_foo.py

Disambiguation: the first positional arg is treated as a tool selector iff
it exactly matches one of ``black`` / ``flake8`` / ``mypy`` / ``pyright`` /
``actionlint`` / ``shellcheck``. Otherwise every positional is a path. To
pass a file literally named ``black`` etc., prefix with ``./``.

Notes
-----
* ``mypy`` run against explicit paths auto-injects
  ``--follow-imports=silent`` so sibling-import cascades don't spam. Be
  aware that narrowed mypy/pyright runs can miss errors from callers;
  treat them as fast editor-loop feedback, not a merge gate.
* ``shellcheck`` lints the tracked ``*.sh`` files that ``git ls-files``
  lists under the given paths, so a narrowed run hands it only scripts and
  reports ``(no files)`` when there is none. It runs from the repository root
  only and says so otherwise, reports git not being installed as such, fails
  when git cannot list the files, and runs with ``--norc`` and without
  ``SHELLCHECK_OPTS`` so the result depends on the checkout alone.
* ``actionlint`` lints the tracked workflows directly under
  ``.github/workflows/`` the same way and checks their ``run:`` blocks
  through shellcheck. It refuses to run when shellcheck is not installed
  rather than pass with half its coverage, and refuses while an actionlint
  configuration file is present. Both linters run from the repository root
  only.
"""

import os
import posixpath
import shutil
import subprocess  # noqa: S404
import sys
from pathlib import Path
from typing import Callable

ToolRunner = Callable[[list[str], bool], int]


def _run_split(
    cmd: list[str], env: dict[str, str] | None = None
) -> tuple[int, str, str]:
    """Run ``cmd`` capturing its output; return (returncode, stdout, stderr)."""
    proc = subprocess.run(  # noqa: S603
        cmd,
        check=False,
        capture_output=True,
        text=True,
        env=env,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _run_captured(cmd: list[str], env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run ``cmd`` capturing stdout+stderr; return (returncode, combined text)."""
    rc, out, err = _run_split(cmd, env=env)
    return rc, out + err


def _run_streamed(cmd: list[str], env: dict[str, str] | None = None) -> int:
    proc = subprocess.run(cmd, check=False, env=env)  # noqa: S603
    return proc.returncode


def _emit_result(name: str, rc: int, output: str, short: bool) -> int:
    """Emit one tool's outcome; suppress output on success when ``short``."""
    if rc == 0:
        if short:
            print(f"[ok] {name}")
        else:
            print(f"Calling {name} completed successfully.")
        return 0
    print(f"[fail] {name} (exit {rc})")
    if output.strip():
        print(output.rstrip())
    return rc


def _invoke(
    name: str,
    cmd: list[str],
    short: bool,
    env: dict[str, str] | None = None,
) -> int:
    try:
        if short:
            rc, out = _run_captured(cmd, env=env)
        else:
            rc, out = _run_streamed(cmd, env=env), ""
    except FileNotFoundError:
        print(f"[fail] {name} not installed")
        return 127
    return _emit_result(name, rc, out, short)


def call_black(paths: list[str], short: bool = False) -> int:
    if not short:
        print("** BLACK **")
    cmd = ["black", *paths]
    if short:
        cmd.insert(1, "--quiet")
    return _invoke("black", cmd, short)


def call_flake8(paths: list[str], short: bool = False) -> int:
    if not short:
        print("** FLAKE8 **")
    cmd = ["flake8", *paths]
    return _invoke("flake8", cmd, short)


def call_pyright(paths: list[str], short: bool = False) -> int:
    if not short:
        print("** PYRIGHT (Pylance) **")
    cmd = ["pyright", "--warnings", *paths]
    return _invoke("pyright", cmd, short)


def call_mypy(paths: list[str], short: bool = False) -> int:
    if not short:
        print("** MYPY **")
    narrowed = paths != ["."]
    cmd = ["mypy", *paths, "--cache-dir=/dev/null"]
    if narrowed:
        cmd.append("--follow-imports=silent")
    env = {**os.environ, "MYPYPATH": "src"}
    return _invoke("mypy", cmd, short, env=env)


def _git_stdout(*args: str) -> str | None:
    """Return git's stdout, or None when git exits non-zero."""
    rc, out, _ = _run_split(["git", *args])
    return out if rc == 0 else None


def _env_without_shellcheck_opts() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if key != "SHELLCHECK_OPTS"}


def _refusal(name: str) -> int | None:
    """Return the exit code of a refusal to lint, or None when linting may go on.

    A git error here is not reported: the listing that follows fails and
    says so, which is what a run outside a repository must print.
    """
    try:
        prefix = _git_stdout("rev-parse", "--show-prefix")
    except FileNotFoundError:
        print(f"[fail] {name} (git not installed)")
        return 127
    if prefix is not None and prefix.strip():
        print(f"[fail] {name} (run from the repository root)")
        return 1
    return None


def _lint_tracked(
    name: str,
    paths: list[str],
    wanted: Callable[[str], bool],
    cmd: list[str],
    short: bool,
) -> int:
    """Run ``cmd`` over the tracked files under ``paths`` that ``wanted`` keeps.

    Each file is passed as ``./<path>`` so that a name starting with ``-`` is
    never read as an option.
    """
    refused = _refusal(name)
    if refused is not None:
        return refused
    listing = _git_stdout("ls-files", "-z", "--", *paths)
    if listing is None:
        print(f"[fail] {name} (git ls-files failed)")
        return 1
    files = [path for path in listing.split("\0") if path and wanted(path)]
    if not files:
        print(
            f"[ok] {name} (no files)" if short else f"** {name.upper()} ** (no files)"
        )
        return 0
    if not short:
        print(f"** {name.upper()} **")
    selected = [f"./{path}" for path in files]
    return _invoke(name, [*cmd, *selected], short, env=_env_without_shellcheck_opts())


def _is_shell_script(path: str) -> bool:
    return path.endswith(".sh")


def call_shellcheck(paths: list[str], short: bool = False) -> int:
    return _lint_tracked(
        "shellcheck",
        paths,
        _is_shell_script,
        ["shellcheck", "--external-sources", "--norc"],
        short,
    )


def _is_workflow(path: str) -> bool:
    return posixpath.dirname(path) == ".github/workflows" and path.endswith(
        (".yml", ".yaml")
    )


_ACTIONLINT_CONFIGS = (".github/actionlint.yaml", ".github/actionlint.yml")


def call_actionlint(paths: list[str], short: bool = False) -> int:
    """Lint the tracked workflows, refusing while anything could hide a finding.

    Without shellcheck actionlint silently skips every ``run:`` block, and it
    reads an actionlint configuration file whether git tracks it or not.
    """
    if shutil.which("shellcheck") is None:
        print("[fail] actionlint (shellcheck not installed)")
        return 127
    for config in _ACTIONLINT_CONFIGS:
        if Path(config).exists():
            print(f"[fail] actionlint ({config} is not allowed)")
            return 1
    return _lint_tracked("actionlint", paths, _is_workflow, ["actionlint"], short)


CHECKS: dict[str, ToolRunner] = {
    "black": call_black,
    "flake8": call_flake8,
    "mypy": call_mypy,
    "pyright": call_pyright,
    "actionlint": call_actionlint,
    "shellcheck": call_shellcheck,
}


def _parse_args(argv: list[str]) -> tuple[bool, ToolRunner | None, list[str]]:
    """Parse argv into (short, selected_runner_or_None, paths).

    ``--short`` is stripped anywhere in argv. If the first remaining
    positional is a CHECKS key, it becomes the selected runner; remaining
    positionals are paths. Otherwise all positionals are paths.
    """
    args = list(argv)
    short = False
    if "--short" in args:
        args.remove("--short")
        short = True

    runner: ToolRunner | None = None
    if args and args[0] in CHECKS:
        runner = CHECKS[args[0]]
        args = args[1:]

    paths = args if args else ["."]
    return short, runner, paths


def main(argv: list[str]) -> int:
    short, runner, paths = _parse_args(argv)

    if runner is not None:
        return runner(paths, short)

    failures = 0
    for r in CHECKS.values():
        if r(paths, short) != 0:
            failures += 1
    if short:
        print(f"[summary] {len(CHECKS) - failures}/{len(CHECKS)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
