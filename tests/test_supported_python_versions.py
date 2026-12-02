"""Every place that states the supported Python range states the same one."""

import re
import tomllib
from pathlib import Path
from urllib.parse import unquote

import yaml

from tests._workflows import WORKFLOWS

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
CODE_TESTING_WORKFLOW = WORKFLOWS / "code_testing.yml"
README = REPO_ROOT / "README.md"
SUPPORTED = ["3.11", "3.12", "3.13", "3.14"]
_PYTHON_CLASSIFIER = re.compile(r"^Programming Language :: Python :: (3\.\d+)$")
_PYTHON_BADGE = re.compile(r"img\.shields\.io/badge/python-([^-)]+)-")


def _project_table() -> dict[str, object]:
    with PYPROJECT.open("rb") as handle:
        return dict(tomllib.load(handle)["project"])


def test_classifiers_name_exactly_the_supported_versions() -> None:
    # given
    classifiers = _project_table()["classifiers"]
    assert isinstance(classifiers, list)

    # when
    matches = [_PYTHON_CLASSIFIER.match(str(entry)) for entry in classifiers]

    # then
    assert [match.group(1) for match in matches if match] == SUPPORTED


def test_requires_python_starts_at_the_oldest_supported_version() -> None:
    # given / when
    requires_python = _project_table()["requires-python"]

    # then
    assert requires_python == f">={SUPPORTED[0]}"


def test_the_platform_matrix_runs_every_supported_version() -> None:
    # given
    workflow = yaml.safe_load(CODE_TESTING_WORKFLOW.read_text(encoding="utf-8"))

    # when
    versions = workflow["jobs"]["platform_testing"]["strategy"]["matrix"]["py"]

    # then
    assert versions == SUPPORTED


def test_the_readme_badge_lists_every_supported_version() -> None:
    # given
    badge = _PYTHON_BADGE.search(README.read_text(encoding="utf-8"))

    # when
    assert badge is not None
    versions = unquote(badge.group(1)).split(" | ")

    # then
    assert versions == SUPPORTED


def test_the_readme_sentence_names_every_supported_version() -> None:
    # given
    expected = f"Python {', '.join(SUPPORTED[:-1])} and {SUPPORTED[-1]} are supported."

    # when
    readme = README.read_text(encoding="utf-8")

    # then
    assert expected in readme
