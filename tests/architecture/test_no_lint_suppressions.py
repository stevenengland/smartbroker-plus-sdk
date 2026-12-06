"""Architecture invariant: a lint finding is fixed, never hidden.

shellcheck honours a ``disable=`` directive in a script or in a workflow's
``run:`` block and reads an rc file from the tree; actionlint reads a
configuration file under ``.github/``. Each would let a finding disappear one
pull request at a time, so none may be tracked. ``shell=`` and ``source=``
directives state facts and stay allowed. Only scripts and workflows are read,
so prose that describes the rule does not trip the guard. A workflow is read as
the decoded YAML values, which is what actionlint hands to shellcheck, so a
directive built by line folding or escapes is still found.
"""

import pathlib
import re
import subprocess

import pytest
import yaml

from tests.architecture._tracked_files import tracked_files

_ROOT = pathlib.Path(__file__).parents[2]
_DISABLE_DIRECTIVE = re.compile(r"#\s*shellcheck\b[^\n]*\bdisable=")
# Compared in lower case: on a case-insensitive file system another spelling
# resolves to the same file the linter opens.
_RC_FILE_NAMES = frozenset((".shellcheckrc", "shellcheckrc"))
_ACTIONLINT_CONFIGS = frozenset((".github/actionlint.yaml", ".github/actionlint.yml"))


def _scripts(root: pathlib.Path) -> list[str]:
    return [path for path in tracked_files("*.sh", root=root) if path.endswith(".sh")]


def _workflows(root: pathlib.Path) -> list[str]:
    return [
        path
        for path in tracked_files(".github/workflows", root=root)
        if path.endswith((".yml", ".yaml"))
    ]


def _linted_sources(root: pathlib.Path) -> list[str]:
    return _scripts(root) + _workflows(root)


def _read(root: pathlib.Path, relative: str) -> str:
    return (root / relative).read_text(encoding="utf-8", errors="replace")


def _script_directive_lines(text: str) -> list[int]:
    return [
        number
        for number, line in enumerate(text.splitlines(), start=1)
        if _DISABLE_DIRECTIVE.search(line)
    ]


def _workflow_directive_lines(text: str) -> list[int]:
    return [
        event.start_mark.line + 1
        for event in yaml.parse(text, Loader=yaml.SafeLoader)
        if isinstance(event, yaml.ScalarEvent)
        and _DISABLE_DIRECTIVE.search(event.value)
    ]


def _disable_directives(root: pathlib.Path) -> list[str]:
    """``path:line`` of every disable directive in the tracked scripts and workflows under ``root``."""
    found = [
        f"{relative}:{number}"
        for relative in _scripts(root)
        for number in _script_directive_lines(_read(root, relative))
    ]
    found.extend(
        f"{relative}:{number}"
        for relative in _workflows(root)
        for number in _workflow_directive_lines(_read(root, relative))
    )
    return found


def _is_linter_configuration(relative: str) -> bool:
    lowered = relative.lower()
    return (
        pathlib.PurePosixPath(lowered).name in _RC_FILE_NAMES
        or lowered in _ACTIONLINT_CONFIGS
    )


def _linter_configurations(root: pathlib.Path) -> list[str]:
    return [
        relative
        for relative in tracked_files(root=root)
        if _is_linter_configuration(relative)
    ]


def _git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, timeout=20
    )


def test_the_guard_reads_the_tracked_scripts_and_workflows() -> None:
    sources = _linted_sources(_ROOT)

    assert ".devcontainer/harden-sudo.sh" in sources
    assert ".github/workflows/code_testing.yml" in sources


@pytest.mark.parametrize(
    "line",
    [
        "# shellcheck disable=SC2086",
        "#shellcheck disable=SC2016,SC2086",
        "# shellcheck source=lib.sh disable=SC1091",
        "          # shellcheck disable=SC2086",
    ],
)
def test_the_guard_recognises_a_disable_directive(line: str) -> None:
    assert _DISABLE_DIRECTIVE.search(line)


@pytest.mark.parametrize(
    "line",
    ["# shellcheck shell=bash", "# shellcheck source=lib.sh", 'echo "disable=1"'],
)
def test_the_guard_leaves_fact_stating_directives_alone(line: str) -> None:
    assert not _DISABLE_DIRECTIVE.search(line)


@pytest.mark.parametrize(
    ("relative", "banned"),
    [
        (".shellcheckrc", True),
        ("tools/shellcheckrc", True),
        (".devcontainer/.shellcheckrc", True),
        (".github/actionlint.yaml", True),
        (".github/actionlint.yml", True),
        (".github/Actionlint.YAML", True),
        ("scripts/.ShellCheckRC", True),
        ("docs/actionlint.yaml", False),
        (".github/workflows/code_testing.yml", False),
    ],
)
def test_the_guard_names_every_linter_configuration_file(
    relative: str, banned: bool
) -> None:
    assert _is_linter_configuration(relative) is banned


def test_the_guard_reports_tracked_offenders_and_ignores_untracked_ones(
    tmp_path: pathlib.Path,
) -> None:
    # given: a repository with tracked and untracked offenders of both kinds
    _git(tmp_path, "init", "--quiet")
    files = {
        "scripts/tracked.sh": "#!/bin/sh\n# shellcheck disable=SC2086\necho $1\n",
        ".github/workflows/tracked.yml": "jobs:\n  a:\n    steps:\n      - run: |\n          # shellcheck disable=SC2086\n",
        "tools/.ShellCheckrc": "disable=SC2086\n",
        "scripts/untracked.sh": "#!/bin/sh\n# shellcheck disable=SC2086\n",
        ".shellcheckrc": "disable=SC2086\n",
    }
    for relative, text in files.items():
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    _git(
        tmp_path,
        "add",
        "scripts/tracked.sh",
        ".github/workflows/tracked.yml",
        "tools/.ShellCheckrc",
    )

    # when / then
    assert _disable_directives(tmp_path) == [
        "scripts/tracked.sh:2",
        ".github/workflows/tracked.yml:4",
    ]
    assert _linter_configurations(tmp_path) == ["tools/.ShellCheckrc"]


@pytest.mark.parametrize(
    "step",
    [
        "      - run: >-\n          # shellcheck\n          disable=SC2086\n\n          echo $HOME",
        r'      - run: "# shellcheck \x64isable=SC2086\necho $HOME"',
        "      - run: '# shellcheck\n          disable=SC2086'",
    ],
    ids=["folded", "escaped", "single-quoted"],
)
def test_the_guard_reads_the_script_actionlint_hands_to_shellcheck(
    tmp_path: pathlib.Path, step: str
) -> None:
    # given: a workflow whose directive only exists once YAML decodes the run value
    _git(tmp_path, "init", "--quiet")
    workflow = tmp_path / ".github/workflows/encoded.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text(
        f"jobs:\n  a:\n    steps:\n{step}\n", encoding="utf-8", newline="\n"
    )
    _git(tmp_path, "add", ".github/workflows/encoded.yml")

    # when / then
    assert _disable_directives(tmp_path) == [".github/workflows/encoded.yml:4"]


def test_no_tracked_script_or_workflow_disables_a_shellcheck_check() -> None:
    offenders = _disable_directives(_ROOT)

    assert not offenders, (
        f"a shellcheck finding is suppressed at {offenders}. Fix the finding in place; "
        "if it cannot be fixed cleanly, raise it with the maintainer instead of disabling it."
    )


def test_no_linter_configuration_file_is_tracked() -> None:
    offenders = _linter_configurations(_ROOT)

    assert not offenders, (
        f"{offenders} would change what shellcheck or actionlint report. "
        "The lint result must depend on the checked-in sources alone; delete the file."
    )
