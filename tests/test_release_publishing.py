"""Only ``main`` publishes, and only a maintainer decides when.

A push to ``main`` that changes ``version.txt`` tags the commit and publishes
that version to PyPI and to Test PyPI; no other event tags a commit or
publishes to PyPI. A ``.devN`` test release is a manual dispatch of the
workflow from ``main``. It takes its version from ``tools/next_dev_version.py``,
which ``tests/tooling`` runs, never from shell inline in the workflow, which
these tests parse but cannot run. No expression in any workflow reads a
commit message: with squash and merge commits that text comes from the pull
request, so it is the contributor's choice, not the maintainer's.

A job whose ``if:`` calls a status function such as ``cancelled()`` loses the
implicit ``success()`` over everything it needs. A publish job that does so
must name the result of each job it needs, or it would publish past a failed
build or a failed test. The tagging job is exempt from that rule: its output
decides whether a push publishes, and the Test PyPI job's push alternative
names its result too.

Each publish job's ``if:`` is pinned as a whole: compared with whitespace
normalised, it must equal the condition spelled out here. Any weakening, such
as an ``&&`` turned into ``||``, an extra event alternative or ``always()``
for ``!cancelled()``, fails, and so does a rewrite that means the same; for a
publish gate that is a change worth a deliberate edit of this file.

Each publish job deploys to its own environment, and only those jobs can mint
the OIDC token that trusted publishing exchanges for an upload credential.
That the published bytes are the smoked ones is the digest hand-off's job,
pinned in ``tests/test_artifact_smoke_wiring.py``. Restricting the
environments to ``main`` and binding the trusted publishers to them are
repository and index settings: these tests pin what the workflow asks for,
not what those settings grant.

The commit-message rule is a plain function over a parsed workflow: its
fixture case pins the rule, its live-tree case pins the state.
"""

import re
from typing import Any, Dict, Iterator, List

from tests._release_workflow import BUILD, DETECT, PYPI, RELEASE, SMOKE, TEST_PYPI
from tests._release_workflow import publishers
from tests._workflows import WORKFLOWS, all_workflows, load_workflow

PUSH = "github.event_name == 'push'"
NOT_CANCELLED = "!cancelled()"
NEW_TAG = f"needs.{DETECT}.outputs.new_tag != ''"
DETECT_SUCCEEDED = f"needs.{DETECT}.result == 'success'"
DISPATCH = "github.event_name == 'workflow_dispatch'"
FROM_MAIN = "github.ref == 'refs/heads/main'"
DISPATCH_FROM_MAIN = f"{DISPATCH} && {FROM_MAIN}"
TEST_PYPI_CONDITION = (
    f"needs.{BUILD}.result == 'success'"
    f" && needs.{SMOKE}.result == 'success'"
    f" && {NOT_CANCELLED}"
    f" && (({PUSH} && {DETECT_SUCCEEDED} && {NEW_TAG}) || ({DISPATCH_FROM_MAIN}))"
)
PYPI_CONDITION = f"{PUSH} && {NEW_TAG}"
NEXT_DEV_VERSION = "python tools/next_dev_version.py"
HTTP_STATUS_CAPTURE = re.compile(r"\bstatus=\$\(curl\b.*%\{http_code\}")
KEY_SELECTION = re.compile(r"\b(jq|keys|keys_unsorted|last)\b")
MIN_DEV_NUMBER_INPUT = "min_dev_number"
MIN_DEV_NUMBER_ENV = "MIN_DEV_NUMBER"
CAPTURE = f"new_version=$({NEXT_DEV_VERSION} "
VERSION_WRITE = '"$new_version" > version.txt'
BUILD_SCRIPT = "python tools/build.py"
INTERPOLATION = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
COMMIT_TEXT = re.compile(r"\b(head_commit|commits)\b", re.IGNORECASE)


def _normalised(expression: object) -> str:
    text = " ".join(str(expression).split())
    return re.sub(r"\s+\)", ")", re.sub(r"\(\s+", "(", text))


def _release() -> Dict[str, Any]:
    return load_workflow(WORKFLOWS / RELEASE)


def _version_rewrite(workflow: Dict[str, Any]) -> Dict[str, Any]:
    return next(
        step
        for step in workflow["jobs"][BUILD]["steps"]
        if "version.txt" in str(step.get("run", ""))
    )


def _expressions(node: Any) -> Iterator[str]:
    """Yield every expression a workflow evaluates: conditions and interpolations."""
    if isinstance(node, dict):
        yield from _mapping_expressions(node)
    elif isinstance(node, list):
        for child in node:
            yield from _expressions(child)
    elif isinstance(node, str):
        yield from INTERPOLATION.findall(node)


def _mapping_expressions(mapping: Dict[str, Any]) -> Iterator[str]:
    for key, child in mapping.items():
        if key == "if":
            yield str(child)
        else:
            yield from _expressions(child)


def _reads_commit_text(workflow: Dict[str, Any]) -> List[str]:
    return [found for found in _expressions(workflow) if COMMIT_TEXT.search(found)]


def test_only_a_push_tags():
    # given
    jobs = _release()["jobs"]

    # when
    tagging = jobs[DETECT]["if"]

    # then
    assert tagging == PUSH


def test_each_publish_condition_is_exactly_the_intended_one():
    # given
    publishing = publishers(_release()["jobs"])

    # when
    conditions = {job_id: _normalised(job["if"]) for job_id, job in publishing.items()}

    # then
    assert conditions == {TEST_PYPI: TEST_PYPI_CONDITION, PYPI: PYPI_CONDITION}


def test_a_commit_message_is_found_in_a_condition_and_in_an_interpolation():
    # given
    workflow: Dict[str, Any] = {
        "jobs": {
            "gated": {
                "if": "contains(github.event.head_commit.message, 'release')",
                "steps": [{"run": "true"}],
            },
            "echoes": {
                "steps": [
                    {"run": "echo '${{ github.event.commits[0].message }}'"},
                ],
            },
            "by_event": {
                "if": "github.event_name == 'push'",
                "steps": [{"run": "echo '${{ github.sha }}'"}],
            },
        },
    }

    # when
    found = _reads_commit_text(workflow)

    # then
    assert found == [
        "contains(github.event.head_commit.message, 'release')",
        " github.event.commits[0].message ",
    ]


def test_no_workflow_reads_a_commit_message():
    # given
    workflows = dict(all_workflows())

    # when
    found = {name: _reads_commit_text(workflow) for name, workflow in workflows.items()}

    # then
    assert workflows
    assert {name: reads for name, reads in found.items() if reads} == {}


def test_a_test_release_is_a_dispatch_from_main():
    # given
    workflow = _release()

    # when
    triggers = workflow["on"]
    rewrite = _version_rewrite(workflow)

    # then
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"] == {"branches": ["main"]}
    assert rewrite["if"] == DISPATCH


def test_a_test_release_takes_its_version_from_the_script():
    # given
    rewrite = _version_rewrite(_release())

    # when
    script = str(rewrite["run"])

    # then
    assert NEXT_DEV_VERSION in script
    assert KEY_SELECTION.findall(script) == []


def test_a_test_release_hands_the_index_status_to_the_script():
    # given
    rewrite = _version_rewrite(_release())

    # when
    script = str(rewrite["run"])

    # then
    assert HTTP_STATUS_CAPTURE.search(script)
    assert f'{NEXT_DEV_VERSION} --http-status "$status"' in script
    assert INTERPOLATION.findall(script) == []


def test_a_test_release_takes_an_optional_minimum_dev_number():
    # given
    workflow = _release()

    # when
    inputs = workflow["on"]["workflow_dispatch"]["inputs"]

    # then
    assert set(inputs) == {MIN_DEV_NUMBER_INPUT}
    declared = inputs[MIN_DEV_NUMBER_INPUT]
    assert (declared["type"], declared["required"], declared["default"]) == (
        "string",
        False,
        "1",
    )


def test_a_refused_version_fails_the_step_before_anything_is_written_or_built():
    # given
    steps = _release()["jobs"][BUILD]["steps"]
    rewrite = _version_rewrite(_release())

    # when
    script = str(rewrite["run"])
    lines = script.splitlines()
    capture = next(i for i, line in enumerate(lines) if line.startswith(CAPTURE))
    write = next(i for i, line in enumerate(lines) if VERSION_WRITE in line)
    build = next(i for i, step in enumerate(steps) if BUILD_SCRIPT in str(step))

    # then
    assert rewrite.get("env", {}) == {
        MIN_DEV_NUMBER_ENV: f"${{{{ inputs.{MIN_DEV_NUMBER_INPUT} }}}}"
    }
    assert f'--min-dev-number="${MIN_DEV_NUMBER_ENV}"' in script
    assert rewrite["shell"] == "bash"
    assert capture < write
    assert steps.index(rewrite) < build


def test_every_publish_job_names_its_environment():
    # given
    publishing = publishers(_release()["jobs"])

    # when
    environments = {
        job_id: job.get("environment") for job_id, job in publishing.items()
    }

    # then
    assert environments == {TEST_PYPI: "testpypi", PYPI: "pypi"}


def test_only_publish_jobs_can_mint_an_oidc_token():
    # given
    workflows = dict(all_workflows())

    # when
    minting = {
        (name, job_id): job
        for name, workflow in workflows.items()
        for job_id, job in workflow["jobs"].items()
        if (job.get("permissions") or {}).get("id-token") == "write"
    }
    granted_to_all = [
        name
        for name, workflow in workflows.items()
        if (workflow.get("permissions") or {}).get("id-token") == "write"
    ]

    # then
    assert sorted(minting) == [(RELEASE, TEST_PYPI), (RELEASE, PYPI)]
    assert all("environment" in job for job in minting.values())
    assert granted_to_all == []


def test_write_permissions_sit_only_where_they_are_used():
    # given
    workflow = _release()

    # when
    writes = {
        job_id: sorted(
            scope
            for scope, level in (job.get("permissions") or {}).items()
            if level == "write"
        )
        for job_id, job in workflow["jobs"].items()
        if job.get("permissions")
    }

    # then
    assert workflow["permissions"] == {"contents": "read"}
    assert writes == {
        DETECT: ["contents"],
        TEST_PYPI: ["id-token"],
        PYPI: ["id-token"],
        "release-notes": ["contents"],
    }
