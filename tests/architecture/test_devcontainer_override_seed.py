"""Architecture invariant: the Compose override is seeded, never clobbered.

``.devcontainer/docker-compose.override.yml`` is git-ignored so that personal
volume mounts never reach a commit, yet ``devcontainer.json`` names it in
``dockerComposeFile``. A host-side seed reconciles those two facts on a fresh
clone. It runs on every container start rather than only on create, so the one
thing it must never do is overwrite an override that already exists.

The seed is a shell script the host runs, so these tests need a ``bash`` that
works -- which is not the same as one that exists. A contributor without one
cannot open the dev container at all, and skipping is kinder than failing their
whole suite for a tool the rest of it never uses.
"""

import shlex
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Optional

import pytest

from tests.architecture._devcontainer_config import (  # private-import-allow: test-suite-internal helper
    DEVCONTAINER_DIR,
    load_devcontainer_config,
)

_SEED = DEVCONTAINER_DIR / "init-override.sh"
_EXAMPLE = DEVCONTAINER_DIR / "docker-compose.override.yml.example"
_OVERRIDE_NAME = "docker-compose.override.yml"


def _bash_candidates() -> Iterator[str]:
    """Yield the bash executables worth trying, best guess first."""
    on_path = shutil.which("bash")
    if on_path:
        yield on_path
    git = shutil.which("git")
    if git:
        shipped_with_git = Path(git).resolve().parents[1] / "bin" / "bash.exe"
        if shipped_with_git.is_file():
            yield str(shipped_with_git)


def _usable_bash() -> Optional[str]:
    """Return a bash that can actually run something, or ``None``.

    Existing is not the same as working. On a Windows runner the ``bash`` on
    the PATH is the one in System32: the launcher for the Windows Subsystem
    for Linux, which exits 1 with "has no installed distributions" because
    none is installed. The bash a Windows contributor really uses ships with
    Git, next to ``git`` itself -- so ask each candidate to run a command and
    believe the first one that can.
    """
    for candidate in _bash_candidates():
        probe = subprocess.run(
            [candidate, "-c", "exit 0"],
            capture_output=True,
            check=False,
        )
        if probe.returncode == 0:
            return candidate
    return None


_BASH = _usable_bash()

needs_bash = pytest.mark.skipif(
    _BASH is None,
    reason="the seed is a POSIX shell script and no working bash was found",
)


def _run_seed_in(directory: Path) -> None:
    shutil.copy(_SEED, directory / _SEED.name)
    shutil.copy(_EXAMPLE, directory / _EXAMPLE.name)
    _run([str(_BASH), str(directory / _SEED.name)], directory)


def _run(argv: list[str], cwd: Path) -> None:
    """Run one command, reporting what the shell said when it refuses.

    ``check=True`` raises a ``CalledProcessError`` carrying only the exit
    status, which is how a CRLF checkout looks exactly like a missing file.
    """
    finished = subprocess.run(
        argv,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    complaint = finished.stderr.strip() or finished.stdout.strip()
    assert (
        finished.returncode == 0
    ), f"{argv} exited {finished.returncode} in {cwd}: {complaint}"


@needs_bash
def test_the_seed_creates_the_override_when_it_is_absent(tmp_path: Path) -> None:
    _run_seed_in(tmp_path)

    seeded = tmp_path / _OVERRIDE_NAME
    assert seeded.is_file()
    assert seeded.read_text(encoding="utf-8") == _EXAMPLE.read_text(encoding="utf-8")


@needs_bash
def test_the_seed_leaves_an_existing_override_untouched(tmp_path: Path) -> None:
    personal = (
        "services:\n  devcontainer:\n    volumes:\n      - mine:/home/vscode/mine\n"
    )
    (tmp_path / _OVERRIDE_NAME).write_text(personal, encoding="utf-8")

    _run_seed_in(tmp_path)

    assert (tmp_path / _OVERRIDE_NAME).read_text(encoding="utf-8") == personal


def _initialize_argv() -> list[str]:
    """Return the argument list ``initializeCommand`` runs on the host."""
    configured = load_devcontainer_config().get("initializeCommand", "")
    if isinstance(configured, list):
        return [str(token) for token in configured]
    return shlex.split(configured)


@needs_bash
def test_the_devcontainer_runs_the_seed_before_compose_resolves(tmp_path: Path) -> None:
    argv = _initialize_argv()
    assert argv, (
        "devcontainer.json must carry an initializeCommand. That hook is the "
        "only one that runs on the host before Compose resolves "
        "dockerComposeFile; postCreateCommand runs inside the container and is "
        "too late."
    )
    # argv[0] is resolved rather than trusted: PATH hands a Windows runner the
    # WSL launcher, while a Windows host running this hook has Git Bash.
    staged = tmp_path / DEVCONTAINER_DIR.name
    staged.mkdir()
    shutil.copy(_SEED, staged / _SEED.name)
    shutil.copy(_EXAMPLE, staged / _EXAMPLE.name)

    _run([str(_BASH), *argv[1:]] if argv[0] == "bash" else argv, tmp_path)

    assert (staged / _OVERRIDE_NAME).is_file(), (
        f"running the configured initializeCommand {argv} from the workspace "
        "root left no docker-compose.override.yml behind, so Compose has "
        "nothing to resolve on a fresh clone. The command has to invoke "
        f"{_SEED.name}, not merely name it."
    )


def test_the_seed_is_checked_out_with_unix_line_endings() -> None:
    assert b"\r\n" not in _SEED.read_bytes(), (
        f"{_SEED.name} has CRLF line endings. bash fails on the first line of a "
        "CRLF script, so initializeCommand would fail on any host that checks "
        "the file out that way -- which is every Windows clone unless "
        ".gitattributes pins *.sh to LF."
    )
