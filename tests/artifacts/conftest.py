"""Locate the built artifacts and install each scenario once per session."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.artifacts._installed_artifact import (  # private-import-allow: test-suite-internal helper
    InstalledArtifact,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CONSTRAINTS = REPO_ROOT / "requirements" / "constraints.txt"
DIST_ENV = "SB_ARTIFACT_DIST"
_PATTERNS = {"wheel": "*.whl", "sdist": "*.tar.gz"}


def _dist_dir() -> Path:
    return Path(os.environ.get(DIST_ENV) or REPO_ROOT / "dist")


def locate_artifact(kind: str) -> Path:
    """Return the single built artifact of ``kind``.

    Args:
        kind: ``"wheel"`` or ``"sdist"``.

    Returns:
        The artifact's path.
    """
    dist = _dist_dir()
    found = sorted(dist.glob(_PATTERNS[kind]))
    if not found:
        pytest.fail(
            f"no {kind} in {dist}; run `python tools/build.py` first or set {DIST_ENV}"
        )
    if len(found) > 1:
        pytest.fail(f"more than one {kind} in {dist}: {[p.name for p in found]}")
    return found[0]


@pytest.fixture(scope="session")
def artifact_environment(
    tmp_path_factory: pytest.TempPathFactory,
) -> Callable[[str, str], InstalledArtifact]:
    """Provide each ``(kind, extra)`` installation, created on first use.

    Args:
        tmp_path_factory: Pytest's session-scoped temporary directory factory.

    Returns:
        A function mapping ``(kind, extra)`` to its installed artifact.
    """
    created: dict[tuple[str, str], InstalledArtifact] = {}

    def provide(kind: str, extra: str) -> InstalledArtifact:
        key = (kind, extra)
        if key not in created:
            created[key] = InstalledArtifact.create(
                kind=kind,
                extra=extra,
                artifact=locate_artifact(kind),
                root=tmp_path_factory.mktemp(f"{kind}-{extra}"),
                constraints=CONSTRAINTS,
            )
        return created[key]

    return provide


@pytest.fixture(scope="session")
def artifact_path() -> Callable[[str], Path]:
    """Return a lookup from artifact kind (``wheel``/``sdist``) to its built file.

    Returns:
        The artifact locator.
    """
    return locate_artifact
