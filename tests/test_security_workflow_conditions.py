"""The security workflow must not be skippable by a pull request title."""

from typing import Any, Dict, Iterator

from tests._workflows import WORKFLOWS, load_workflow

TITLE_CONTEXT = "github.event.pull_request.title"


def _conditions(workflow: Dict[str, Any]) -> Iterator[str]:
    for job in workflow["jobs"].values():
        nodes = [job, *job.get("steps", [])]
        for node in nodes:
            condition = node.get("if")
            if condition is not None:
                yield str(condition)


def test_security_scans_do_not_read_the_pull_request_title() -> None:
    workflow = load_workflow(WORKFLOWS / "code_security.yml")

    reading_the_title = [c for c in _conditions(workflow) if TITLE_CONTEXT in c]

    assert reading_the_title == []
