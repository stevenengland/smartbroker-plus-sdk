"""CI installs and smokes the exact artifacts it builds and releases.

The release builds in a job that installs nothing but the build tooling, so no
development dependency runs where the published bytes are made. The checks,
the tests and the artifact tier run in a separate job against the uploaded
``dist``, and the publish jobs download that same ``dist``: one upload per run,
by one job, under one name.

One uploader and no ``overwrite`` do not make the downloaded bytes the built
ones: a job's runtime token, not the ``GITHUB_TOKEN``, can replace an
artifact. So the build job records the sha256 of every file in ``dist`` as a
job output, and every release job that downloads ``dist`` checks it against
that manifest (same files, same digests, nothing extra) before it uses it. The
verify step is written once, as a YAML anchor the other jobs alias, so a fix
to it cannot miss a copy. A publish job is exactly download, verify, publish.
What the two digest scripts do is run, not read, in
``tests/test_release_dist_digests.py``.
"""

import re
from typing import Any, Callable, Dict, List

from tests._release_workflow import (
    BUILD,
    PUBLISH_ACTION,
    PYPI,
    RELEASE,
    TEST_PYPI,
    jobs,
    publishers,
)
from tests._release_workflow import SMOKE as SMOKE_JOB

SMOKE = "python ./tools/tests.py tests/artifacts"
BUILD_COMMAND = "python tools/build.py"
BUILD_TOOLING = "pip install build twine -c requirements/constraints.txt"
INSTALLER = re.compile(r"\b(pip|pip3|pipx|uv)\b")
_Steps = List[Dict[str, Any]]
MANIFEST_OUTPUT = "dist_sha256"
MANIFEST_ENV = "DIST_SHA256"
MANIFEST_REFERENCE = f"${{{{ needs.{BUILD}.outputs.{MANIFEST_OUTPUT} }}}}"
DIGEST_STEP = "digests"
VERIFY = "sha256sum --check --strict"
CHECKOUT = "actions/checkout@"


def _steps(workflow: str, job: str) -> List[Dict[str, Any]]:
    return list(jobs(workflow)[job]["steps"])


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


def _verifies(step: Dict[str, Any]) -> bool:
    return step.get("env", {}).get(
        MANIFEST_ENV
    ) == MANIFEST_REFERENCE and VERIFY in str(step.get("run", ""))


def _downloaders(workflow_jobs: Dict[str, Dict[str, Any]]) -> Dict[str, _Steps]:
    return {
        job_id: list(job["steps"])
        for job_id, job in workflow_jobs.items()
        if any(_uses_dist("download-artifact")(step) for step in job.get("steps", []))
    }


def test_the_required_job_smokes_the_artifacts_it_builds():
    # given
    steps = _steps("code_testing.yml", "check_and_coverage")

    # when
    build, smoke = _index(steps, _runs(BUILD_COMMAND)), _index(steps, _runs(SMOKE))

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
    assert not any(step.get("run", "") == BUILD_COMMAND for step in steps)


def test_the_release_builds_with_only_the_build_tooling():
    # given
    steps = _steps(RELEASE, BUILD)

    # when
    installs = [
        line.strip()
        for step in steps
        for line in str(step.get("run", "")).splitlines()
        if INSTALLER.search(line)
    ]

    # then
    assert installs == [BUILD_TOOLING]


def test_the_release_uploads_what_it_builds():
    # given
    steps = _steps(RELEASE, BUILD)

    # when
    build = _index(steps, _runs(BUILD_COMMAND))
    upload = _index(steps, _uses_dist("upload-artifact"))

    # then
    assert build < upload


def test_only_the_release_build_uploads_the_release_artifacts():
    # given
    release_jobs = jobs(RELEASE)

    # when
    uploads = [
        (job_id, step.get("with", {}).get("overwrite", False))
        for job_id, job in release_jobs.items()
        for step in job.get("steps", [])
        if _uses_dist("upload-artifact")(step)
    ]

    # then
    assert uploads == [(BUILD, False)]


def test_the_release_smokes_the_artifacts_it_built():
    # given
    smoke_job = jobs(RELEASE)[SMOKE_JOB]
    steps = list(smoke_job["steps"])

    # when
    download = _index(steps, _uses_dist("download-artifact"))
    smoke = _index(steps, _runs(SMOKE))

    # then
    assert BUILD in smoke_job["needs"]
    assert download < smoke
    assert not any(step.get("run", "") == BUILD_COMMAND for step in steps)


def test_the_release_publishes_the_artifacts_it_smoked():
    # given
    release_jobs = jobs(RELEASE)

    # when
    publishing = publishers(release_jobs)

    # then
    assert publishing
    for job in publishing.values():
        steps = job["steps"]
        assert {BUILD, SMOKE_JOB} <= set(job["needs"])
        assert len(steps) == 3
        assert _uses_dist("download-artifact")(steps[0])
        assert _verifies(steps[1])
        assert str(steps[2].get("uses", "")).startswith(PUBLISH_ACTION)


def test_the_release_build_exports_the_digests_of_what_it_uploads():
    # given
    build_job = jobs(RELEASE)[BUILD]
    steps = list(build_job["steps"])

    # when
    digests = _index(steps, lambda step: step.get("id") == DIGEST_STEP)
    script = str(steps[digests].get("run", ""))

    # then
    assert build_job["outputs"][MANIFEST_OUTPUT] == (
        f"${{{{ steps.{DIGEST_STEP}.outputs.manifest }}}}"
    )
    assert _index(steps, _runs(BUILD_COMMAND)) < digests
    assert digests < _index(steps, _uses_dist("upload-artifact"))
    assert "${{" not in script


def test_every_release_job_verifies_dist_before_using_it():
    # given
    downloaders = _downloaders(jobs(RELEASE))

    # when
    verified_next = {
        job_id: _verifies(steps[_index(steps, _uses_dist("download-artifact")) + 1])
        for job_id, steps in downloaders.items()
    }

    # then
    assert verified_next == {
        SMOKE_JOB: True,
        TEST_PYPI: True,
        PYPI: True,
    }


def test_the_verify_step_is_defined_once_and_reads_the_manifest_from_its_environment():
    # given
    release_jobs = jobs(RELEASE)

    # when
    steps = [
        step
        for job in release_jobs.values()
        for step in job.get("steps", [])
        if _verifies(step)
    ]

    # then
    assert len(steps) == 3
    assert all(step is steps[0] for step in steps)
    script = str(steps[0]["run"])
    assert "${{" not in script
    assert f'"${MANIFEST_ENV}"' in script


def test_the_release_checkouts_keep_no_credentials():
    # given
    release_jobs = jobs(RELEASE)

    # when
    persisted = {
        job_id: step.get("with", {}).get("persist-credentials")
        for job_id in (BUILD, SMOKE_JOB)
        for step in release_jobs[job_id]["steps"]
        if str(step.get("uses", "")).startswith(CHECKOUT)
    }

    # then
    assert persisted == {BUILD: False, SMOKE_JOB: False}


def test_the_release_upload_fails_without_files():
    # given
    steps = _steps(RELEASE, BUILD)

    # when
    upload = steps[_index(steps, _uses_dist("upload-artifact"))]

    # then
    assert upload["with"].get("if-no-files-found") == "error"
