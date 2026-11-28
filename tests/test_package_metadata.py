"""The package metadata states the stability the 1.0 public surface promises."""

import re
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
CONSTRAINTS = REPO_ROOT / "requirements" / "constraints.txt"
_LOCKED_HTTPX = re.compile(r"^httpx==(\S+)", re.MULTILINE)


def _classifiers() -> list[str]:
    with PYPROJECT.open("rb") as handle:
        return list(tomllib.load(handle)["project"]["classifiers"])


def _project_table() -> dict[str, object]:
    with PYPROJECT.open("rb") as handle:
        return dict(tomllib.load(handle)["project"])


def test_the_package_declares_production_stable() -> None:
    # given / when
    classifiers = _classifiers()

    # then
    statuses = [
        entry for entry in classifiers if entry.startswith("Development Status ::")
    ]
    assert statuses == ["Development Status :: 5 - Production/Stable"]


def test_the_license_is_declared_as_an_spdx_expression() -> None:
    # given / when
    project = _project_table()

    # then
    assert project["license"] == "MIT"
    assert project["license-files"] == ["LICENSE"]


def test_no_license_classifier_restates_the_spdx_expression() -> None:
    # given / when
    classifiers = _classifiers()

    # then
    assert [entry for entry in classifiers if entry.startswith("License ::")] == []


def _declared_httpx() -> SpecifierSet:
    dependencies = _project_table()["dependencies"]
    assert isinstance(dependencies, list)
    matches = [Requirement(entry) for entry in dependencies]
    return next(entry.specifier for entry in matches if entry.name == "httpx")


def _locked_httpx() -> Version:
    match = _LOCKED_HTTPX.search(CONSTRAINTS.read_text(encoding="utf-8"))
    assert match is not None
    return Version(match.group(1))


def _is_bounded_to_minor_line(specifier: SpecifierSet, locked: Version) -> bool:
    next_minor = f"{locked.major}.{locked.minor + 1}"
    upper_bounds = [spec for spec in specifier if spec.operator == "<"]
    return (
        locked in specifier
        and [str(spec) for spec in upper_bounds] == [f"<{next_minor}"]
        and not any(spec.operator in {"<=", "!=", "==", "~="} for spec in specifier)
        and any(spec.operator == ">=" for spec in specifier)
    )


def test_httpx_is_bounded_to_its_locked_minor_line() -> None:
    # given / when
    specifier = _declared_httpx()

    # then
    assert _is_bounded_to_minor_line(specifier, _locked_httpx())


@pytest.mark.parametrize(
    "declared,locked,expected",
    [
        pytest.param(">=0.28.2,<0.29", "0.28.2", True, id="next-patch-bump"),
        pytest.param(">=0.29.0,<0.30", "0.29.0", True, id="deliberate-widening"),
        pytest.param(">=0.28.1,<0.30", "0.28.1", False, id="spans-two-minors"),
        pytest.param(">=0.28.1", "0.28.1", False, id="unbounded"),
        pytest.param(">=0.28.2,<0.29", "0.28.1", False, id="lock-below-floor"),
        pytest.param("<0.29", "0.28.1", False, id="no-floor"),
    ],
)
def test_the_minor_line_policy(declared: str, locked: str, expected: bool) -> None:
    # given / when
    verdict = _is_bounded_to_minor_line(SpecifierSet(declared), Version(locked))

    # then
    assert verdict is expected
