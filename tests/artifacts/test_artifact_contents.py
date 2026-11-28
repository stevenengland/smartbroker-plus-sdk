"""The source distribution carries the package and its build inputs, nothing else."""

import tarfile
import zipfile
from pathlib import Path

ALLOWED_TOP_LEVEL = frozenset(
    (
        "LICENSE",
        "MANIFEST.in",
        "PKG-INFO",
        "README.md",
        "pyproject.toml",
        "setup.cfg",
        "src",
        "version.txt",
    )
)


def _sdist_members(sdist: Path) -> list[str]:
    with tarfile.open(sdist, "r:gz", encoding="utf-8") as archive:
        names = [member.name for member in archive.getmembers() if member.isfile()]
    return [name.split("/", 1)[1] for name in names if "/" in name]


def _wheel_package_files(wheel: Path) -> set[str]:
    with zipfile.ZipFile(wheel) as archive:
        return {
            name
            for name in archive.namelist()
            if name.startswith("smartbroker_plus_sdk/")
        }


def test_the_sdist_ships_no_test_modules(artifact_path):
    # given
    members = _sdist_members(artifact_path("sdist"))

    # when
    tests = [name for name in members if name.startswith("tests/")]

    # then
    assert tests == []


def test_the_sdist_top_level_is_the_curated_set(artifact_path):
    # given
    members = _sdist_members(artifact_path("sdist"))

    # when
    top_level = {name.split("/", 1)[0] for name in members}

    # then
    assert top_level == ALLOWED_TOP_LEVEL


def test_the_sdist_carries_every_module_the_wheel_ships(artifact_path):
    # given
    sdist_sources = {
        name.removeprefix("src/")
        for name in _sdist_members(artifact_path("sdist"))
        if name.startswith("src/smartbroker_plus_sdk/")
    }

    # when
    wheel_files = _wheel_package_files(artifact_path("wheel"))

    # then
    assert wheel_files <= sdist_sources
