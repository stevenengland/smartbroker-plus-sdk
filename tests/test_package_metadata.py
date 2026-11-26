"""The package metadata states the stability the 1.0 public surface promises."""

import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def _classifiers() -> list[str]:
    with PYPROJECT.open("rb") as handle:
        return list(tomllib.load(handle)["project"]["classifiers"])


def test_the_package_declares_production_stable() -> None:
    # given / when
    classifiers = _classifiers()

    # then
    statuses = [
        entry for entry in classifiers if entry.startswith("Development Status ::")
    ]
    assert statuses == ["Development Status :: 5 - Production/Stable"]
