"""The release workflow as its tests read it: the parsed YAML, its job ids and
which jobs publish.

``tests/test_release_publishing.py`` pins triggers, conditions and
permissions; ``tests/test_artifact_smoke_wiring.py`` pins the ``dist``
hand-off. Both read the workflow through this module, so renaming a job or
changing how a publisher is recognised is one edit.
"""

from pathlib import Path
from typing import Any, Dict

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
RELEASE = "release_publishing.yml"
DETECT = "detect-and-tag-new-version"
BUILD = "build-and-upload-artifacts"
SMOKE = "test-and-smoke"
TEST_PYPI = "pypi-test-publish"
PYPI = "pypi_publish"
PUBLISH_ACTION = "pypa/gh-action-pypi-publish@"

Job = Dict[str, Any]


def load_workflow(path: Path) -> Dict[str, Any]:
    """Parse the workflow file at ``path``."""
    loaded: Dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def jobs(workflow: str) -> Dict[str, Job]:
    """Return the jobs of the workflow file named ``workflow``."""
    return dict(load_workflow(WORKFLOWS / workflow)["jobs"])


def publishes(job: Job) -> bool:
    """Tell whether ``job`` runs the PyPI publish action."""
    return any(
        str(step.get("uses", "")).startswith(PUBLISH_ACTION)
        for step in job.get("steps", [])
    )


def publishers(workflow_jobs: Dict[str, Job]) -> Dict[str, Job]:
    """Return the jobs among ``workflow_jobs`` that publish."""
    return {job_id: job for job_id, job in workflow_jobs.items() if publishes(job)}
