"""Every workflow job that sets up Python names a version this suite vets.

Without ``python-version`` the setup action falls back to whatever the runner
image has on ``PATH``, so a runner upgrade silently moves the job onto a
Python its tools may not ship wheels for. A literal version must be the
devcontainer image's Python, the one ``tools/lock.py`` compiles the lock
under. The only expression allowed is the platform matrix in
``code_testing.yml``, which ``tests/test_supported_python_versions.py`` pins;
any other expression could resolve to a Python nothing checks.
"""

from typing import Any, Dict, Iterable, List, Tuple

from tests._workflows import Workflow, all_workflows
from tools import lock

SETUP_PYTHON = "actions/setup-python@"
PINNED_ELSEWHERE = {"code_testing.yml:platform_testing": "${{ matrix.py }}"}

Step = Dict[str, Any]
Versions = List[Tuple[str, str]]


def _python_version(step: Step) -> str:
    return str((step.get("with") or {}).get("python-version") or "")


def _setup_python_versions(workflows: Iterable[Tuple[str, Workflow]]) -> Versions:
    jobs = (
        (f"{name}:{job_id}", job)
        for name, workflow in workflows
        for job_id, job in workflow["jobs"].items()
    )
    return [
        (label, _python_version(step))
        for label, job in jobs
        for step in job.get("steps", [])
        if str(step.get("uses", "")).startswith(SETUP_PYTHON)
    ]


def _is_expression(version: str) -> bool:
    return version.startswith("${{")


def _unversioned(versions: Versions) -> List[str]:
    return [where for where, version in versions if not version]


def _unchecked_expressions(versions: Versions) -> Dict[str, str]:
    return {
        where: version
        for where, version in versions
        if _is_expression(version) and PINNED_ELSEWHERE.get(where) != version
    }


def _literals(versions: Versions) -> Dict[str, str]:
    return {
        where: version
        for where, version in versions
        if version and not _is_expression(version)
    }


def test_every_python_setup_names_a_version() -> None:
    # given
    versions = _setup_python_versions(all_workflows())

    # when
    unversioned = _unversioned(versions)

    # then
    assert versions
    assert unversioned == []


def test_the_only_expression_is_the_pinned_platform_matrix() -> None:
    # given
    versions = _setup_python_versions(all_workflows())

    # when
    unchecked = _unchecked_expressions(versions)

    # then
    assert unchecked == {}


def test_a_literal_version_is_the_devcontainer_python() -> None:
    # given
    expected = lock.devcontainer_python_minor()

    # when
    literals = _literals(_setup_python_versions(all_workflows()))

    # then
    assert literals
    assert {
        where: version for where, version in literals.items() if version != expected
    } == {}, f"the development Python is {expected}, set by .devcontainer/Dockerfile"


def _scan_workflow(python_version: Any) -> Dict[str, Any]:
    return {
        "jobs": {
            "scan": {
                "steps": [{"uses": "actions/setup-python@v7", "with": python_version}]
            }
        }
    }


def test_an_expression_from_anywhere_but_the_pinned_matrix_is_unchecked() -> None:
    # given
    versions = _setup_python_versions(
        [("scan.yml", _scan_workflow({"python-version": "${{ env.PY }}"}))]
    )

    # when
    unchecked = _unchecked_expressions(versions)

    # then
    assert unchecked == {"scan.yml:scan": "${{ env.PY }}"}


def test_an_empty_with_block_counts_as_naming_no_version() -> None:
    # given
    versions = _setup_python_versions([("scan.yml", _scan_workflow(None))])

    # when
    unversioned = _unversioned(versions)

    # then
    assert unversioned == ["scan.yml:scan"]
