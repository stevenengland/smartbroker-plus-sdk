"""The release's digest steps, run against a scratch ``dist``.

The build job records the sha256 of every built file as a job output, and each
job that downloads ``dist`` checks it against that manifest before using it.
Both steps are shell inline in the workflow, so these tests take the scripts
from the parsed YAML and run them the way the runner does: under the
``shell: bash`` command line, with ``GITHUB_OUTPUT`` and ``RUNNER_TEMP`` set.
The scripts are written for the ``ubuntu-latest`` runner (GNU ``find
-printf``, ``sha256sum``), so the tests run on Linux only.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List

import pytest

from tests._release_workflow import BUILD, RELEASE, SMOKE, Job, jobs

DIGEST_STEP = "digests"
VERIFY = "sha256sum --check --strict"
BUILT = {
    "made_up-1.0.0-py3-none-any.whl": b"wheel bytes",
    "made_up-1.0.0.tar.gz": b"sdist bytes",
}
EXTRA = "made_up-1.0.1-py3-none-any.whl"
GITHUB_OUTPUT = "github_output"
# What Actions runs for ``shell: bash``; the digest step relies on its -e.
RUNNER_BASH = ("bash", "--noprofile", "--norc", "-eo", "pipefail", "-c")

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="the steps run on the ubuntu-latest runner"
)


def _script(job: Job, matches: Callable[[Dict[str, object]], bool]) -> str:
    return next(str(step["run"]) for step in job["steps"] if matches(step))


def _digest_script() -> str:
    return _script(jobs(RELEASE)[BUILD], lambda step: step.get("id") == DIGEST_STEP)


def _verify_script() -> str:
    return _script(jobs(RELEASE)[SMOKE], lambda step: VERIFY in str(step.get("run")))


def _bash(script: str, workdir: Path, env: Dict[str, str]) -> int:
    finished = subprocess.run(
        [*RUNNER_BASH, script],
        cwd=workdir,
        env={**os.environ, **env},
        capture_output=True,
        check=False,
    )
    return finished.returncode


def _github_output(path: Path, name: str) -> str:
    """Read one multi-line ``name<<delimiter`` value the way GitHub does."""
    lines = path.read_text(encoding="utf-8").splitlines()
    key, delimiter = lines[0].split("<<", 1)
    assert key == name
    return "\n".join(lines[1 : lines.index(delimiter, 1)])


def _run_digest_step(workdir: Path) -> int:
    output = workdir / GITHUB_OUTPUT
    return _bash(_digest_script(), workdir, {"GITHUB_OUTPUT": str(output)})


def _record(workdir: Path) -> str:
    assert _run_digest_step(workdir) == 0
    return _github_output(workdir / GITHUB_OUTPUT, "manifest")


def _verify(workdir: Path, manifest: str) -> int:
    runner_temp = workdir / "runner_temp"
    runner_temp.mkdir(exist_ok=True)
    env = {"DIST_SHA256": manifest, "RUNNER_TEMP": str(runner_temp)}
    return _bash(_verify_script(), workdir, env)


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    dist.mkdir()
    for name, content in BUILT.items():
        (dist / name).write_bytes(content)
    return tmp_path


def test_the_build_records_every_built_file_and_the_check_accepts_them(
    workdir: Path,
) -> None:
    # when
    manifest = _record(workdir)

    # then
    recorded: List[str] = [line.split("  ", 1)[1] for line in manifest.splitlines()]
    assert sorted(recorded) == sorted(BUILT)
    assert _verify(workdir, manifest) == 0


def _change(dist: Path) -> None:
    (dist / next(iter(BUILT))).write_bytes(b"other bytes")


def _add(dist: Path) -> None:
    (dist / EXTRA).write_bytes(b"extra bytes")


def _remove(dist: Path) -> None:
    (dist / next(iter(BUILT))).unlink()


@pytest.mark.parametrize(
    "tamper", [_change, _add, _remove], ids=["changed", "extra", "missing"]
)
def test_a_dist_that_differs_from_the_build_fails_the_check(
    workdir: Path, tamper: Callable[[Path], None]
) -> None:
    # given
    manifest = _record(workdir)
    tamper(workdir / "dist")

    # when
    exit_code = _verify(workdir, manifest)

    # then
    assert exit_code != 0


def test_a_missing_manifest_fails_the_check(workdir: Path) -> None:
    # when
    exit_code = _verify(workdir, "")

    # then
    assert exit_code != 0


def test_an_empty_dist_fails_the_digest_step(workdir: Path) -> None:
    # given
    for built in (workdir / "dist").iterdir():
        built.unlink()

    # when
    exit_code = _run_digest_step(workdir)

    # then
    assert exit_code != 0
