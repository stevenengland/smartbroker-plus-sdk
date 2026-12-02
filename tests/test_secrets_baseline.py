"""Guards for the secret-scanning stage's two documented arrangements.

``.secrets.baseline`` is an allowlist of *audited* false positives: every
finding it suppresses is supposed to have been read by a human and marked
``is_secret: false``. Nothing enforced that. The re-anchor command the
documentation prescribes — ``detect-secrets scan --baseline
.secrets.baseline`` — writes entries with no verdict at all, and
``detect-secrets-hook`` then exits ``0`` on a live credential.

Each rule below is a pure function over already-parsed input. The fixture
cases pin the rule; the live-tree cases pin the state. A rule verified only
against the current tree would be a rule nobody has tested.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

import pytest
import yaml

from tests._workflows import WORKFLOWS

Finding = Dict[str, Any]
Results = Dict[str, List[Finding]]

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE = REPO_ROOT / ".secrets.baseline"
HOOK_CONFIG_PATH = REPO_ROOT / ".pre-commit-config.yaml"
SECURITY_WORKFLOW = WORKFLOWS / "code_security.yml"
HOOK_REPO_URL = "https://github.com/Yelp/detect-secrets"

CANDIDATE_DIGEST = "0" * 40

AUDITED = {"type": "Hex High Entropy String", "line_number": 7, "is_secret": False}
UNAUDITED = {
    "type": "Hex High Entropy String",
    "line_number": 12,
    "hashed_secret": CANDIDATE_DIGEST,
}
FLAGGED = {"type": "Secret Keyword", "line_number": 3, "is_secret": True}

MINIMUM_FINDINGS = 25

LITERAL_PIN_WORKFLOW = """\
      - name: Install dependencies
        run: python -m pip install "detect-secrets==1.5.0"
"""

INTERPOLATED_WORKFLOW = """\
      - name: Install dependencies
        run: |
          rev=$(awk '/detect-secrets/ && /rev:/ {print $2; exit}'
                .pre-commit-config.yaml)
          python -m pip install "detect-secrets==${rev#v}"
"""

HARDCODED_REV_WORKFLOW = """\
      - name: Install dependencies
        # the version lives in .pre-commit-config.yaml
        run: |
          rev=v1.5.0
          python -m pip install "detect-secrets==${rev#v}"
"""

LITERAL_PIN = re.compile(r"detect-secrets==\d")
HARDCODED_REV = re.compile(r"^\s*rev=v?\d", re.MULTILINE)
VERSION_TAG = re.compile(r"^v\d+\.\d+\.\d+$")
HOOK_CONFIG = ".pre-commit-config.yaml"


def load_baseline() -> Dict[str, Any]:
    """Read the committed baseline.

    Returns:
        The parsed ``.secrets.baseline`` document.
    """
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def hook_rev() -> str:
    """Read the detect-secrets ``rev:`` out of the pre-commit configuration.

    This is the single place the scanned-with version is declared; the
    security workflow derives its install pin from it.

    Returns:
        The ``rev:`` value, or an empty string when the hook is absent.
    """
    config = yaml.safe_load(HOOK_CONFIG_PATH.read_text(encoding="utf-8"))
    for repo in config["repos"]:
        if repo["repo"] == HOOK_REPO_URL:
            return repo["rev"]
    return ""


def unaudited_findings(baseline: Dict[str, Any]) -> List[str]:
    """Locate every finding the baseline suppresses without an audit verdict.

    A verdict is only an audit if it is exactly ``is_secret: false``. A
    missing key means nobody looked; ``true`` means somebody looked and found
    a credential. Neither may be suppressed.

    Args:
        baseline: The parsed ``.secrets.baseline`` document.

    Returns:
        One ``path:line`` locator per offending finding, in file order. The
        candidate value itself is never included — a failure message is not
        a place to reprint a suspected secret.
    """
    offenders = []
    for path, findings in baseline["results"].items():
        for finding in findings:
            if finding.get("is_secret") is not False:
                offenders.append("{0}:{1}".format(path, finding["line_number"]))
    return offenders


def single_source_failures(workflow_text: str) -> List[str]:
    """Check that the workflow reads the detect-secrets version, not repeats it.

    A different detect-secrets version means a different plugin set, and the
    committed baseline is keyed to the set that produced it. The hook ``rev:``
    is the one place the version is allowed to live.

    Args:
        workflow_text: The raw text of the security-scan workflow.

    Returns:
        One message per way the workflow breaks the arrangement, empty when
        it holds. The rule matches a pin only when a digit follows the
        operator, so the shell interpolation it exists to protect is not
        itself flagged.
    """
    failures = []
    if LITERAL_PIN.search(workflow_text):
        failures.append("installs a literal detect-secrets version pin")
    if HARDCODED_REV.search(workflow_text):
        failures.append("assigns the rev literally instead of reading it")
    if HOOK_CONFIG not in _uncommented(workflow_text):
        failures.append(
            "never reads the version from {0}".format(HOOK_CONFIG),
        )
    return failures


def _uncommented(workflow_text: str) -> str:
    """Drop whole-line comments from a workflow before matching against it.

    A filename named only in a comment documents the arrangement; it does not
    implement it, and the guard must not accept prose in place of a command.

    Args:
        workflow_text: The raw text of the security-scan workflow.

    Returns:
        The same text with every comment-only line removed.
    """
    kept = [
        line for line in workflow_text.splitlines() if not line.lstrip().startswith("#")
    ]
    return "\n".join(kept)


def is_version_tag(rev: str) -> bool:
    """Check that a pre-commit ``rev:`` names a three-component release tag.

    Args:
        rev: The ``rev:`` value read from the hook configuration.

    Returns:
        Whether the rev is a tag the installed version can be derived from.
    """
    return bool(VERSION_TAG.match(rev))


def finding_count(baseline: Dict[str, Any]) -> int:
    """Count the findings the baseline suppresses.

    Args:
        baseline: The parsed ``.secrets.baseline`` document.

    Returns:
        The total number of findings across every file.
    """
    return sum(len(findings) for findings in baseline["results"].values())


def has_findings(baseline: Dict[str, Any]) -> bool:
    """Check that the baseline suppresses enough findings to be the real one.

    Every other rule here passes trivially over an empty ``results`` map, so
    the audit guarantee would hold vacuously against a truncated baseline.
    The threshold is a floor, not a census.

    Args:
        baseline: The parsed ``.secrets.baseline`` document.

    Returns:
        Whether the baseline carries at least the expected floor of findings.
    """
    return finding_count(baseline) >= MINIMUM_FINDINGS


def baseline_version_matches(baseline: Dict[str, Any], rev: str) -> bool:
    """Check that the baseline was scanned with the version the hook pins.

    A different detect-secrets version means a different plugin set, and the
    baseline records the set that produced it. Bumping the hook ``rev:``
    without re-scanning leaves the allowlist keyed to a scanner nobody runs
    any more.

    Args:
        baseline: The parsed ``.secrets.baseline`` document.
        rev: The ``rev:`` value read from the hook configuration.

    Returns:
        Whether the two declare the same version.
    """
    return bool(rev) and rev.lstrip("v") == baseline.get("version")


def _baseline(results: Results) -> Dict[str, Any]:
    return {"version": "1.5.0", "plugins_used": [], "results": results}


def test_a_finding_without_an_audit_verdict_is_rejected() -> None:
    # given the shape `detect-secrets scan --baseline` writes
    baseline = _baseline({"src/app.py": [UNAUDITED]})
    # when the audit rule runs over it
    failures = unaudited_findings(baseline)
    # then the entry is reported rather than silently trusted
    assert failures == ["src/app.py:12"]


def test_a_finding_audited_as_a_real_secret_is_rejected() -> None:
    # given a baseline entry a human marked as an actual credential
    baseline = _baseline({"src/app.py": [FLAGGED]})
    # when the audit rule runs over it
    failures = unaudited_findings(baseline)
    # then suppressing it is refused
    assert failures == ["src/app.py:3"]


def test_one_unaudited_finding_among_audited_ones_is_named() -> None:
    # given a baseline where a re-anchor appended an unaudited entry
    baseline = _baseline({"src/app.py": [AUDITED, UNAUDITED]})
    # when the audit rule runs over it
    failures = unaudited_findings(baseline)
    # then only the offender is named, by location
    assert failures == ["src/app.py:12"]
    # and the candidate it stands for is not reprinted alongside it
    assert CANDIDATE_DIGEST not in " ".join(failures)


def test_a_fully_audited_baseline_is_accepted() -> None:
    # given a baseline whose every finding carries a false verdict
    baseline = _baseline({"src/app.py": [AUDITED], "docs/guide.md": [AUDITED]})
    # when the audit rule runs over it
    # then it reports nothing
    assert unaudited_findings(baseline) == []


def test_an_empty_results_map_does_not_satisfy_the_audit_rule() -> None:
    # given a baseline suppressing nothing at all
    baseline = _baseline({})
    # when both rules run over it
    # then the audit rule passes vacuously, which is precisely what the
    # count check exists to catch
    assert unaudited_findings(baseline) == []
    assert finding_count(baseline) < MINIMUM_FINDINGS


def test_an_empty_results_map_is_refused_by_the_non_vacuity_rule() -> None:
    # given a baseline suppressing nothing at all
    baseline = _baseline({})
    # when the non-vacuity rule runs over it
    # then it is refused, so the audit rule cannot pass over an empty map
    assert not has_findings(baseline)


def test_a_baseline_scanned_with_another_version_is_rejected() -> None:
    # given a hook rev bumped without the baseline being re-scanned
    baseline = _baseline({"src/app.py": [AUDITED]})
    # when the version rule compares the two
    # then the drift is reported rather than trusted
    assert not baseline_version_matches(baseline, "v1.6.0")


def test_a_baseline_matching_the_hook_rev_is_accepted() -> None:
    # given a baseline and a rev naming the same detect-secrets release
    baseline = _baseline({"src/app.py": [AUDITED]})
    # when the version rule compares the two
    # then the `v` prefix is the only difference it tolerates
    assert baseline_version_matches(baseline, "v1.5.0")


def test_a_workflow_that_hardcodes_the_rev_is_rejected() -> None:
    # given a workflow assigning the version it claims to read
    workflow = HARDCODED_REV_WORKFLOW
    # when the single-source rule runs over it
    # then the literal assignment is reported, and naming the file in a
    # comment does not stand in for reading it
    failures = single_source_failures(workflow)
    assert "assigns the rev literally instead of reading it" in failures
    assert "never reads the version from .pre-commit-config.yaml" in failures


def test_a_literal_version_pin_in_the_workflow_is_rejected() -> None:
    # given a workflow that repeats the version instead of reading it
    workflow = LITERAL_PIN_WORKFLOW
    # when the single-source rule runs over it
    failures = single_source_failures(workflow)
    # then the hardcoded pin is reported
    assert "installs a literal detect-secrets version pin" in failures


def test_the_repositorys_own_interpolated_install_is_accepted() -> None:
    # given the shell form this repository actually uses
    workflow = INTERPOLATED_WORKFLOW
    # when the single-source rule runs over it
    # then the rule does not flag the very interpolation it protects
    assert single_source_failures(workflow) == []


def test_a_workflow_that_never_reads_the_hook_config_is_rejected() -> None:
    # given a workflow installing detect-secrets without consulting the hook
    workflow = INTERPOLATED_WORKFLOW.replace(".pre-commit-config.yaml", "setup.cfg")
    # when the single-source rule runs over it
    # then the missing source of truth is reported
    assert single_source_failures(workflow) == [
        "never reads the version from .pre-commit-config.yaml",
    ]


@pytest.mark.parametrize(
    "rev",
    [
        pytest.param("main", id="branch-name"),
        pytest.param("v1.5", id="two-component"),
        pytest.param("", id="empty"),
    ],
)
def test_a_hook_rev_that_is_not_a_version_tag_is_rejected(rev: str) -> None:
    # given a pre-commit rev naming something other than a release
    # when the rev rule runs over it
    # then it is refused, because the baseline is keyed to a plugin set
    assert not is_version_tag(rev)


def test_every_finding_in_the_committed_baseline_is_audited() -> None:
    # given the baseline this repository commits
    baseline = load_baseline()
    # when the audit rule runs over it
    # then nothing is suppressed that a human has not read and cleared
    assert unaudited_findings(baseline) == []
    assert has_findings(baseline)


def test_the_committed_hook_rev_names_a_release_tag() -> None:
    # given the detect-secrets rev this repository pins
    rev = hook_rev()
    # when the rev rule runs over it
    # then a plugin set can be derived from it
    assert is_version_tag(rev)


def test_the_committed_baseline_was_scanned_with_the_pinned_version() -> None:
    # given the baseline and the rev this repository commits
    baseline = load_baseline()
    # when the version rule compares the two
    # then the allowlist is keyed to the plugin set that is actually run
    assert baseline_version_matches(baseline, hook_rev())


def test_the_security_workflow_reads_the_version_it_installs() -> None:
    # given the workflow that runs the second copy of the scan
    workflow = SECURITY_WORKFLOW.read_text(encoding="utf-8")
    # when the single-source rule runs over it
    # then the version is read from the hook rather than repeated
    assert single_source_failures(workflow) == []
