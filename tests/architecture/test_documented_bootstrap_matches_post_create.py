"""Architecture invariant: the documented setup matches the executed one.

The dev container is a convenience, not a gate, so ``docs/development.md``
documents a system-Python path as well. That path is prose, and prose is not
executed by anything: the day an install step is added to ``post-create.sh``
alone, the documented path becomes wrong for exactly the contributor who
cannot fall back on the container.

The comparison runs one way. Every step the container executes must be
documented; the documented path may carry extra steps, because it has to build
the environment the container already is.
"""

import re
from collections.abc import Iterable

from tests.architecture._devcontainer_config import (  # private-import-allow: test-suite-internal helper
    DEVCONTAINER_DIR,
    REPO_ROOT,
)

_GUIDE = REPO_ROOT / "docs" / "development.md"
_POST_CREATE = DEVCONTAINER_DIR / "post-create.sh"
_SECTION = "## System Python (Without VS Code)"
_FENCE = "```"
_INSTALL_STEP = re.compile(r"^python -m (?:pip|pre_commit)\b")


def _section_lines() -> list[str]:
    lines = _GUIDE.read_text(encoding="utf-8").splitlines()
    if _SECTION not in lines:
        return []
    start = lines.index(_SECTION) + 1
    rest = lines[start:]
    end = next(
        (offset for offset, line in enumerate(rest) if line.startswith("## ")),
        len(rest),
    )
    return rest[:end]


def _fenced(lines: Iterable[str]) -> list[str]:
    inside = False
    collected: list[str] = []
    for line in lines:
        if line.startswith(_FENCE):
            inside = not inside
            continue
        if inside:
            collected.append(line.strip())
    return collected


def _executed_install_steps() -> list[str]:
    body = _POST_CREATE.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in body if _INSTALL_STEP.match(line.strip())]


def _undocumented(executed: Iterable[str], documented: Iterable[str]) -> list[str]:
    published = set(documented)
    return [step for step in executed if step not in published]


def test_the_guide_documents_a_system_python_path() -> None:
    assert _fenced(_section_lines()), (
        f"docs/development.md must carry a {_SECTION!r} section with a fenced "
        "command block. Renaming that heading breaks the guard that keeps the "
        "documented steps honest."
    )


def test_every_executed_install_step_is_documented() -> None:
    missing = _undocumented(_executed_install_steps(), _fenced(_section_lines()))
    assert not missing, (
        f".devcontainer/post-create.sh runs {missing}, which the "
        f"{_SECTION!r} section of docs/development.md does not document. A "
        "contributor on system Python would end up with a different "
        "environment from the container."
    )


def test_the_documented_path_reaches_the_repository_checks() -> None:
    documented = _fenced(_section_lines())

    assert "python ./tools/checks.py --short" in documented
    assert "python ./tools/tests.py --short" in documented


def test_the_guard_notices_an_undocumented_install_step() -> None:
    planted = "python -m pip install nothing-real"

    assert _undocumented([planted], ["python -m pip install -e ."]) == [planted]
