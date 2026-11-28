"""A built artifact installed into its own throwaway virtual environment."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ARTIFACT_KINDS = ("wheel", "sdist")
EXTRAS = ("sdk", "cli")
DISTRIBUTION = "smartbroker-plus-sdk"
PROBE = Path(__file__).with_name("_probe.py")
INSTALL_HINT = "pip install 'smartbroker-plus-sdk[cli]'"
_PIP_TAIL_LINES = 40
_DROPPED_VARIABLES = frozenset(("FORCE_COLOR", "PYTHONPATH", "PYTHONHOME"))
_PIP_PREFIX = "PIP_"
_KEPT_PIP_VARIABLES = frozenset(
    (
        "PIP_INDEX_URL",
        "PIP_EXTRA_INDEX_URL",
        "PIP_TRUSTED_HOST",
        "PIP_CERT",
        "PIP_CLIENT_CERT",
        "PIP_PROXY",
        "PIP_TIMEOUT",
        "PIP_RETRIES",
        "PIP_FIND_LINKS",
        "PIP_NO_INDEX",
    )
)


def _is_inherited(key: str) -> bool:
    if key in _DROPPED_VARIABLES:
        return False
    return not key.startswith(_PIP_PREFIX) or key in _KEPT_PIP_VARIABLES


def scrubbed_environment() -> dict[str, str]:
    """Return the caller's environment minus what could redirect the smoke test.

    PYTHONPATH would let a worktree's exported src/ shadow the installed
    package, and a pip setting such as PIP_TARGET would install outside the
    venv; only pip's index and network settings are passed through.

    Returns:
        The environment every artifact command runs with.
    """
    environment = {
        key: value for key, value in os.environ.items() if _is_inherited(key)
    }
    environment["NO_COLOR"] = "1"
    return environment


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=scrubbed_environment(),
        cwd=cwd,
        check=False,
    )


def _executable(venv: Path, name: str) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / f"{name}.exe"
    return venv / "bin" / name


class InstalledArtifact:
    """One wheel or sdist installed, with or without the CLI extra.

    Attributes:
        kind: ``"wheel"`` or ``"sdist"``.
        artifact: The built file that was installed.
        venv: The virtual environment it was installed into.
        workdir: An empty directory every command runs from.
    """

    def __init__(self, *, kind: str, artifact: Path, venv: Path, workdir: Path) -> None:
        """Wrap an environment that already holds the installed artifact.

        Args:
            kind: ``"wheel"`` or ``"sdist"``.
            artifact: The built file that was installed.
            venv: The virtual environment holding the install.
            workdir: An empty directory commands run from.
        """
        self.kind = kind
        self.artifact = artifact
        self.venv = venv
        self.workdir = workdir
        self._report: dict[str, object] | None = None

    @classmethod
    def create(
        cls,
        *,
        kind: str,
        extra: str,
        artifact: Path,
        root: Path,
        constraints: Path,
    ) -> "InstalledArtifact":
        """Create a fresh venv under ``root`` and install ``artifact`` into it.

        Args:
            kind: ``"wheel"`` or ``"sdist"``.
            extra: ``"sdk"`` or ``"cli"``.
            artifact: The built file to install.
            root: An empty directory to hold the venv and the working directory.
            constraints: The committed lock every install is constrained by.

        Returns:
            The installed artifact.
        """
        venv = root / "venv"
        workdir = root / "work"
        workdir.mkdir()
        suffix = "[cli]" if extra == "cli" else ""
        requirement = f"{DISTRIBUTION}{suffix} @ {artifact.resolve().as_uri()}"
        python = str(_executable(venv, "python"))
        steps = (
            [sys.executable, "-m", "venv", str(venv)],
            [
                python,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "-c",
                str(constraints),
                requirement,
            ],
        )
        for step in steps:
            completed = _run(step, workdir)
            if completed.returncode != 0:
                output = (completed.stdout + completed.stderr).splitlines()
                tail = "\n".join(output[-_PIP_TAIL_LINES:])
                pytest.fail(f"{kind}-{extra} setup failed: {step[:4]}\n{tail}")
        return cls(kind=kind, artifact=artifact, venv=venv, workdir=workdir)

    @property
    def version(self) -> str:
        """The version encoded in the artifact's file name."""
        name = self.artifact.name
        if self.kind == "sdist":
            name = name.removesuffix(".tar.gz")
        return name.split("-")[1]

    @property
    def python(self) -> Path:
        """The venv's interpreter."""
        return _executable(self.venv, "python")

    def console_script(self, name: str) -> Path:
        """Return the path of the console script ``name`` inside the venv.

        Args:
            name: The console script's name.

        Returns:
            Its path inside the venv.
        """
        return _executable(self.venv, name)

    def run(self, *command: str) -> subprocess.CompletedProcess[str]:
        """Run ``command`` from the working directory in a scrubbed environment.

        Args:
            *command: The program and its arguments.

        Returns:
            The completed process, with decoded output.
        """
        return _run(list(command), self.workdir)

    def run_console_script(
        self, name: str, *args: str
    ) -> subprocess.CompletedProcess[str]:
        """Run the venv's console script ``name`` with ``args``.

        Args:
            name: The console script's name.
            *args: Its arguments.

        Returns:
            The completed process.
        """
        return self.run(str(self.console_script(name)), *args)

    def run_module(self, module: str, *args: str) -> subprocess.CompletedProcess[str]:
        """Run ``python -I -m module`` with the venv's interpreter.

        Args:
            module: The module to run.
            *args: Its arguments.

        Returns:
            The completed process.
        """
        return self.run(str(self.python), "-I", "-m", module, *args)

    def probe(self) -> dict[str, object]:
        """Return the installed facts the probe script reports, computed once.

        Returns:
            The probe's JSON report.
        """
        if self._report is not None:
            return self._report
        completed = self.run(str(self.python), "-I", str(PROBE))
        if completed.returncode != 0:
            pytest.fail(f"probe failed:\n{completed.stderr}")
        report: dict[str, object] = json.loads(completed.stdout)
        self._report = report
        return report
