"""Tests for tools/pin_guard.py — the action-pinning check.

The rule is pinned from fixture workflow text rather than from the live
tree, so the tests keep meaning when the repository's own workflows change.
One test deliberately runs over the live tree: that is the invariant the
guard exists to hold.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import pin_guard

MUTABLE_TAG_WORKFLOW = """\
name: Label Creation
jobs:
  label:
    steps:
      - uses: crazy-max/ghaction-github-labeler@v6.0.0
"""

LABELER_SHA = "531ac1b8156c1bfa7c5b95d0dc70b3aef2f52ce2"  # pragma: allowlist secret

PINNED_WORKFLOW = f"""\
name: Label Creation
jobs:
  label:
    steps:
      - uses: crazy-max/ghaction-github-labeler@{LABELER_SHA}  # v6.0.0
      - uses: peter-evans/create-pull-request@{LABELER_SHA}
"""


ALLOWLISTED_WORKFLOW = """\
name: Release Publishing
jobs:
  publish:
    steps:
      - uses: actions/checkout@v7
      - uses: pypa/gh-action-pypi-publish@release/v1
"""


def _workflow(directory: Path, name: str, text: str) -> Path:
    workflow = directory / name
    workflow.write_text(text, encoding="utf-8")
    return workflow


def test_a_third_party_action_at_a_mutable_tag_is_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given a workflow referencing a third-party action by tag
    workflow = _workflow(tmp_path, "label_creation.yml", MUTABLE_TAG_WORKFLOW)
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then it fails and names the offending site
    assert exit_code == 1
    errors = capsys.readouterr().err
    assert f"{workflow}:5" in errors
    assert "crazy-max/ghaction-github-labeler@v6.0.0" in errors


def test_third_party_actions_pinned_to_commit_shas_are_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given a workflow whose third-party actions all name a 40-character SHA
    _workflow(tmp_path, "label_creation.yml", PINNED_WORKFLOW)
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then it succeeds and says so
    assert exit_code == 0
    assert "pinned" in capsys.readouterr().out


def test_allowlisted_actions_are_accepted_at_a_mutable_ref(tmp_path: Path) -> None:
    # given a workflow using only the two deliberately excluded references
    _workflow(tmp_path, "release_publishing.yml", ALLOWLISTED_WORKFLOW)
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then the exclusions are honoured despite the mutable refs
    assert exit_code == 0


@pytest.mark.parametrize(
    "ref",
    [
        pytest.param(f"{LABELER_SHA}f", id="one-too-long"),
        pytest.param(LABELER_SHA[:-1], id="one-too-short"),
        pytest.param(LABELER_SHA[:7], id="abbreviated"),
    ],
)
def test_a_hex_ref_that_is_not_forty_characters_is_rejected(
    ref: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given a workflow referencing an action by a hex string of the wrong length
    _workflow(
        tmp_path,
        "label_creation.yml",
        MUTABLE_TAG_WORKFLOW.replace("v6.0.0", ref),
    )
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then the reference is rejected
    assert exit_code == 1
    assert ref in capsys.readouterr().err


def test_a_repository_whose_name_extends_an_allowlisted_one_is_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given a workflow using a repository named like an allowlisted one
    lookalike = "pypa/gh-action-pypi-publish-lookalike@release/v1"
    _workflow(
        tmp_path,
        "release_publishing.yml",
        ALLOWLISTED_WORKFLOW.replace(
            "pypa/gh-action-pypi-publish@release/v1", lookalike
        ),
    )
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then the exclusion does not stretch to cover it
    assert exit_code == 1
    assert lookalike in capsys.readouterr().err


def test_a_space_before_the_key_separator_is_still_a_uses_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given a workflow whose unpinned step spaces the key off its colon
    _workflow(
        tmp_path,
        "label_creation.yml",
        MUTABLE_TAG_WORKFLOW.replace("uses:", "uses :"),
    )
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then the step is read as YAML reads it, not passed over
    assert exit_code == 1
    assert "crazy-max/ghaction-github-labeler@v6.0.0" in capsys.readouterr().err


def test_a_workflow_named_with_the_yaml_extension_is_scanned(
    tmp_path: Path,
) -> None:
    # given an unpinned workflow using the other extension GitHub accepts
    _workflow(tmp_path, "label_creation.yaml", MUTABLE_TAG_WORKFLOW)
    # when the guard runs over the directory
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then the file is scanned rather than passed over
    assert exit_code == 1


def test_an_action_in_this_repository_is_not_a_pinning_target(
    tmp_path: Path,
) -> None:
    # given a workflow using an action that lives in this repository
    _workflow(
        tmp_path,
        "code_testing.yml",
        MUTABLE_TAG_WORKFLOW.replace(
            "crazy-max/ghaction-github-labeler@v6.0.0", "./.github/actions/setup"
        ),
    )
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then the reference is left alone — it carries no upstream commit to pin
    assert exit_code == 0


def test_a_directory_holding_no_workflows_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # given a directory the guard finds no workflow files in
    # when the guard runs over it
    exit_code = pin_guard.main(["--workflows", str(tmp_path)])
    # then it says so rather than reporting everything as pinned
    assert exit_code == 1
    assert str(tmp_path) in capsys.readouterr().err


def test_this_repositorys_own_workflows_are_pinned() -> None:
    # given the workflows this repository actually runs
    # when the guard runs over them with its default target
    exit_code = pin_guard.main([])
    # then every third-party action they use names a commit SHA
    assert exit_code == 0
