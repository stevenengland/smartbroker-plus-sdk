"""Architecture invariant: the tracked bootstrap depends on nothing local.

The dev container configuration once named a Compose file that only existed on
the machine of whoever wrote it, so a fresh clone could not resolve the stack
at all. The rule that prevents a repeat is not that tracked configuration may
only name tracked files — the Compose override is deliberately git-ignored,
because personal volume mounts must never reach a commit. The rule is that
every path the bootstrap depends on is either git-tracked or produced by the
tracked seed before Compose needs it.
"""

import json
import pathlib
import shlex
import subprocess
from collections.abc import Iterable

from tests.architecture._devcontainer_config import (  # private-import-allow: test-suite-internal helper
    DEVCONTAINER_DIR,
    REPO_ROOT,
    load_devcontainer_config,
)

_SEED = DEVCONTAINER_DIR / "init-override.sh"
_POST_CREATE = DEVCONTAINER_DIR / "post-create.sh"
_NOT_A_PATH = ("-", "/", "~", "$", ">", "<", "&", "|", "#")
_GLOB = ("*", "?", "[")


def _tracked_paths() -> set[str]:
    listed = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return set(listed.stdout.split())


def _seed_text() -> str:
    return _SEED.read_text(encoding="utf-8") if _SEED.is_file() else ""


def _relative(path: pathlib.Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _compose_dependencies() -> list[str]:
    config = load_devcontainer_config()
    listed = config.get("dockerComposeFile", [])
    entries = [listed] if isinstance(listed, str) else listed
    return [_relative(DEVCONTAINER_DIR / entry) for entry in entries]


def _post_create_dependencies() -> list[str]:
    command = load_devcontainer_config().get("postCreateCommand", "")
    return [command, *_path_operands(_POST_CREATE.read_text(encoding="utf-8"))]


def _path_operands(script: str) -> list[str]:
    """Return every repository-relative path the script hands to a command.

    Read as operands rather than matched as a shape: a script that invokes
    ``bash tools/local-bootstrap.sh`` depends on that file exactly as much as
    one that invokes something under ``.devcontainer/``, and a guard that knows
    only the second spelling passes while a clean clone fails.
    """
    return [
        token
        for line in script.splitlines()
        if not line.strip().startswith("#")
        for token in _tokens(line)
        if _is_repository_path(token)
    ]


def _tokens(line: str) -> list[str]:
    """Split one line the way a shell would, falling back on unparseable ones."""
    try:
        return shlex.split(line, comments=True)
    except ValueError:
        return line.split()


def _is_repository_path(token: str) -> bool:
    """True for an operand that names a path inside the repository.

    Absolute paths belong to the image, flags and redirections are not
    operands, and a glob names whatever happens to be on the machine -- none of
    them is a file this repository can promise a fresh clone.
    """
    if token.startswith(_NOT_A_PATH) or any(char in token for char in _GLOB):
        return False
    return "/" in token


def _offenders(dependencies: Iterable[str]) -> list[str]:
    tracked = _tracked_paths()
    seed_is_tracked = _relative(_SEED) in tracked
    seeded = _seed_text()
    found: list[str] = []
    for dependency in dependencies:
        if dependency in tracked:
            continue
        if seed_is_tracked and pathlib.PurePosixPath(dependency).name in seeded:
            continue
        found.append(dependency)
    return found


def test_every_compose_file_is_tracked_or_seeded() -> None:
    offenders = _offenders(_compose_dependencies())
    assert not offenders, (
        f"dockerComposeFile names {offenders}, which are neither git-tracked "
        "nor created by .devcontainer/init-override.sh. A fresh clone cannot "
        "resolve the stack. Track the file, or seed it from a tracked "
        "template the way docker-compose.override.yml is seeded."
    )


def test_the_creation_step_depends_only_on_tracked_paths() -> None:
    offenders = _offenders(_post_create_dependencies())
    assert not offenders, (
        f"the devcontainer creation step depends on {offenders}, which are "
        "not git-tracked. Container creation installs the project from these "
        "paths, so a fresh clone would fail before it could run the checks."
    )


def test_the_creation_step_installs_the_constrained_project_requirements() -> None:
    body = _POST_CREATE.read_text(encoding="utf-8")

    assert "requirements/dev.txt" in body
    assert "requirements/constraints.txt" in body
    assert "pre_commit install" in body


def test_the_guard_names_a_dependency_that_nothing_provides() -> None:
    planted = ".devcontainer/docker-compose.nobody-made-this.yml"

    assert _offenders([planted]) == [planted]


def _locked_features() -> set[str]:
    lock = DEVCONTAINER_DIR / "devcontainer-lock.json"
    return set(json.loads(lock.read_text(encoding="utf-8")).get("features", {}))


def test_the_feature_lock_pins_exactly_the_requested_features() -> None:
    requested = set(load_devcontainer_config().get("features", {}))

    assert _locked_features() == requested, (
        "devcontainer.json and devcontainer-lock.json disagree about the "
        f"feature set: requested {requested}, locked {_locked_features()}. "
        "A feature removed from one file must be removed from the other."
    )


def test_the_guard_sees_a_script_outside_the_devcontainer_directory() -> None:
    planted = "bash tools/local-bootstrap.sh\n"

    assert _path_operands(planted) == ["tools/local-bootstrap.sh"]
