"""Built artifacts carry the metadata a consumer's tools rely on."""

import re
import tarfile
import tomllib
from email.message import Message
from email.parser import Parser
from pathlib import Path

import pytest
from packaging.requirements import Requirement

from tests.artifacts._installed_artifact import (  # private-import-allow: test-suite-internal helper
    ARTIFACT_KINDS,
)

pytestmark = pytest.mark.timeout(900)

REPO_ROOT = Path(__file__).resolve().parents[2]
_LOCKED_HTTPX = re.compile(r"^httpx==(\S+)", re.MULTILINE)


def _declared_httpx() -> Requirement:
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        dependencies = tomllib.load(handle)["project"]["dependencies"]
    return next(
        Requirement(entry)
        for entry in dependencies
        if Requirement(entry).name == "httpx"
    )


def _locked_httpx_version() -> str:
    lock = (REPO_ROOT / "requirements" / "constraints.txt").read_text(encoding="utf-8")
    match = _LOCKED_HTTPX.search(lock)
    assert match is not None
    return match.group(1)


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_the_artifact_ships_its_typing_marker(artifact_environment, kind):
    # given
    report = artifact_environment(kind, "sdk").probe()

    # when
    classifiers = report["classifiers"]

    # then
    assert report["py_typed"] is True
    assert "Typing :: Typed" in classifiers


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_the_httpx_requirement_is_the_declared_range(artifact_environment, kind):
    # given
    requires_dist = artifact_environment(kind, "sdk").probe()["requires_dist"]

    # when
    shipped = [
        Requirement(entry)
        for entry in requires_dist
        if Requirement(entry).name == "httpx"
    ]

    # then
    assert [requirement.specifier for requirement in shipped] == [
        _declared_httpx().specifier
    ]


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_a_clean_install_resolves_httpx_through_the_lock(artifact_environment, kind):
    # given
    report = artifact_environment(kind, "sdk").probe()

    # when
    installed_httpx = report["httpx_version"]

    # then
    assert installed_httpx == _locked_httpx_version()
    assert _declared_httpx().specifier.contains(str(installed_httpx))


def _sdist_pkg_info(sdist: Path) -> Message:
    with tarfile.open(sdist, "r:gz", encoding="utf-8") as archive:
        member = next(
            entry
            for entry in archive.getmembers()
            if entry.name.count("/") == 1 and entry.name.endswith("/PKG-INFO")
        )
        handle = archive.extractfile(member)
        assert handle is not None
        return Parser().parsestr(handle.read().decode("utf-8"))


def test_the_uploaded_sdist_declares_its_spdx_license(artifact_path):
    # given
    pkg_info = _sdist_pkg_info(artifact_path("sdist"))

    # when
    classifiers = pkg_info.get_all("Classifier") or []

    # then
    assert pkg_info.get_all("License-Expression") == ["MIT"]
    assert pkg_info.get_all("License-File") == ["LICENSE"]
    assert [entry for entry in classifiers if entry.startswith("License ::")] == []


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_the_license_is_an_spdx_expression(artifact_environment, kind):
    # given
    report = artifact_environment(kind, "sdk").probe()

    # when
    license_classifiers = [
        entry for entry in report["classifiers"] if entry.startswith("License ::")
    ]

    # then
    assert report["license_expression"] == ["MIT"]
    assert report["license_files"] == ["LICENSE"]
    assert license_classifiers == []


@pytest.mark.parametrize("kind", ARTIFACT_KINDS)
def test_the_artifact_declares_the_verified_python_range(artifact_environment, kind):
    # given
    report = artifact_environment(kind, "sdk").probe()

    # when
    classifiers = report["classifiers"]

    # then
    assert report["requires_python"] == [">=3.11"]
    for minor in ("3.11", "3.12", "3.13", "3.14"):
        assert f"Programming Language :: Python :: {minor}" in classifiers
