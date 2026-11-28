"""CI installs and smokes the exact artifacts it builds and releases."""

from pathlib import Path
from typing import Any, Callable, Dict, List

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
SMOKE = "python ./tools/tests.py tests/artifacts"
BUILD = "python tools/build.py"


def _steps(workflow: str, job: str) -> List[Dict[str, Any]]:
    loaded = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    return list(loaded["jobs"][job]["steps"])


def _index(
    steps: List[Dict[str, Any]], matches: Callable[[Dict[str, Any]], bool]
) -> int:
    return next(position for position, step in enumerate(steps) if matches(step))


def _runs(command: str) -> Callable[[Dict[str, Any]], bool]:
    return lambda step: step.get("run", "") == command


def _uses_dist(action: str) -> Callable[[Dict[str, Any]], bool]:
    return lambda step: (
        str(step.get("uses", "")).startswith(f"actions/{action}@")
        and step.get("with", {}).get("name") == "dist"
    )


def test_the_required_job_smokes_the_artifacts_it_builds():
    # given
    steps = _steps("code_testing.yml", "check_and_coverage")

    # when
    build, smoke = _index(steps, _runs(BUILD)), _index(steps, _runs(SMOKE))

    # then
    assert build < smoke


def test_the_required_job_hands_the_smoked_artifacts_on():
    # given
    steps = _steps("code_testing.yml", "check_and_coverage")

    # when
    smoke = _index(steps, _runs(SMOKE))
    upload = _index(steps, _uses_dist("upload-artifact"))

    # then
    assert smoke < upload


def test_every_platform_row_smokes_the_same_artifacts():
    # given
    steps = _steps("code_testing.yml", "platform_testing")

    # when
    download = _index(steps, _uses_dist("download-artifact"))
    smoke = _index(steps, _runs(SMOKE))

    # then
    assert download < smoke
    assert not any(step.get("run", "") == BUILD for step in steps)


def test_the_release_smokes_what_it_uploads():
    # given
    steps = _steps("release_publishing.yml", "build-and-upload-artifacts")

    # when
    build = _index(steps, _runs(BUILD))
    smoke = _index(steps, _runs(SMOKE))
    upload = _index(steps, _uses_dist("upload-artifact"))

    # then
    assert build < smoke < upload
