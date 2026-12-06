"""Tests for tools/checks.py — the shellcheck and actionlint tools.

Every test builds a temporary git repository and runs the real git,
shellcheck and actionlint. What is under test is which tracked files reach
each linter and what the runner reports; a stubbed linter would prove
neither. A missing binary is a broken dev install, so nothing here skips.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from tools import checks

_REPO_ROOT = Path(__file__).resolve().parents[1]

# Every test spawns git and a real linter; on the Windows and macOS runners
# that dwarfs the suite's 5 s default.
pytestmark = pytest.mark.timeout(30)

SCRIPT_CLEAN = """\
#!/usr/bin/env bash
echo "$1"
"""

SCRIPT_UNQUOTED = """\
#!/usr/bin/env bash
echo $1
"""

SCRIPT_SOURCING_A_HELPER = """\
#!/usr/bin/env bash
# shellcheck source=scripts/helpers
source "$(dirname "$0")/helpers"
greet
"""

HELPER = """\
greet() {
  echo "hello"
}
"""

WORKFLOW_CLEAN = """\
on: push
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: echo "ok"
"""

WORKFLOW_BROKEN = """\
on: push
jobs:
  build:
    runs-on: ubuntu-latest
    needs: [missing]
    steps:
      - run: echo "ok"
"""

WORKFLOW_UNQUOTED_RUN = """\
on: push
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - run: echo $HOME
"""

NARROWING_TREE = {
    ".github/workflows/picked.yml": WORKFLOW_BROKEN,
    ".github/workflows/sibling.yml": WORKFLOW_BROKEN,
    "scripts/unquoted.sh": SCRIPT_UNQUOTED,
}


def _git(repo: Path, *args: str) -> None:
    # Bounded, so a hung git fails here with its command line rather than at
    # the module's outer timeout.
    subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, timeout=20
    )


def _write(root: Path, relative: str, text: str) -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def _tracked_repo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: dict[str, str]
) -> Path:
    """A git repository at ``tmp_path / "repo"`` with ``files`` staged, made the working directory.

    The repository sits one level below ``tmp_path`` so that a test can put
    configuration in a parent directory, outside the checkout.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--quiet")
    for relative, text in files.items():
        _write(repo, relative, text)
    _git(repo, "add", "--all")
    monkeypatch.chdir(repo)
    return repo


def _path_without_git(tmp_path: Path) -> str:
    """A PATH holding a copy of the real shellcheck and nothing else, so git is really absent.

    Copying the installed executable needs no symlink privilege on Windows and
    keeps the linter real; the actionlint tool checks for shellcheck before it
    asks git anything, so it needs shellcheck present to reach the git check.
    """
    installed = shutil.which("shellcheck")
    assert installed, "shellcheck is not installed: install the dev requirements"
    directory = tmp_path / "path-without-git"
    directory.mkdir()
    shutil.copy2(installed, directory / Path(installed).name)
    return str(directory)


def test_shellcheck_fails_on_a_finding_and_names_each_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given: findings in a script whose name has a space, and in one whose
    # name would read as a shellcheck option if passed bare
    _tracked_repo(
        tmp_path,
        monkeypatch,
        {
            "scripts/clean.sh": SCRIPT_CLEAN,
            "scripts/needs quotes.sh": SCRIPT_UNQUOTED,
            "--source-path=lib.sh": SCRIPT_UNQUOTED,
        },
    )

    # when
    rc = checks.call_shellcheck(["."], short=True)

    # then
    out = capsys.readouterr().out
    assert rc == 1
    assert "scripts/needs quotes.sh" in out
    assert "--source-path=lib.sh" in out
    assert "SC2086" in out


def test_shellcheck_passes_clean_scripts_follows_sources_and_ignores_untracked_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given: a script sourcing a helper that is not itself a *.sh input, so
    # only --external-sources lets shellcheck follow it (else SC1091); and an
    # untracked script with a finding
    repo = _tracked_repo(
        tmp_path,
        monkeypatch,
        {
            "scripts/clean.sh": SCRIPT_CLEAN,
            "scripts/main.sh": SCRIPT_SOURCING_A_HELPER,
            "scripts/helpers": HELPER,
        },
    )
    _write(repo, "scratch/untracked.sh", SCRIPT_UNQUOTED)

    # when
    rc = checks.call_shellcheck(["."], short=True)

    # then
    assert rc == 0
    assert capsys.readouterr().out.splitlines() == ["[ok] shellcheck"]


@pytest.mark.parametrize(
    ("tool", "runner"),
    [("actionlint", checks.call_actionlint), ("shellcheck", checks.call_shellcheck)],
)
def test_the_full_run_includes_the_linters(
    tool: str, runner: checks.ToolRunner
) -> None:
    assert checks.CHECKS[tool] is runner


def test_a_narrowed_run_lints_only_the_selected_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given: two scripts with findings, only one of them selected
    _tracked_repo(
        tmp_path,
        monkeypatch,
        {"scripts/picked.sh": SCRIPT_UNQUOTED, "scripts/sibling.sh": SCRIPT_UNQUOTED},
    )

    # when: through the command line, so the tool selector is parsed too
    rc = checks.main(["--short", "shellcheck", "scripts/picked.sh"])

    # then
    out = capsys.readouterr().out
    assert rc == 1
    assert "scripts/picked.sh" in out
    assert "sibling.sh" not in out


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--short", "shellcheck", "pkg/mod.py"], "[ok] shellcheck (no files)"),
        (["shellcheck", "pkg/mod.py"], "** SHELLCHECK ** (no files)"),
    ],
)
def test_a_narrowed_run_with_no_script_says_so(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    expected: str,
) -> None:
    # given
    _tracked_repo(
        tmp_path,
        monkeypatch,
        {"scripts/unquoted.sh": SCRIPT_UNQUOTED, "pkg/mod.py": "VALUE = 1\n"},
    )

    # when
    rc = checks.main(argv)

    # then
    assert rc == 0
    assert capsys.readouterr().out.splitlines() == [expected]


@pytest.mark.parametrize(
    "source", ["SHELLCHECK_OPTS", "a .shellcheckrc above the repository"]
)
def test_configuration_outside_the_checkout_hides_no_shellcheck_finding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    source: str,
) -> None:
    # given: a finding, and an exclusion of exactly that finding from outside the repository
    _tracked_repo(tmp_path, monkeypatch, {"scripts/unquoted.sh": SCRIPT_UNQUOTED})
    if source == "SHELLCHECK_OPTS":
        monkeypatch.setenv("SHELLCHECK_OPTS", "--exclude=SC2086")
    else:
        _write(tmp_path, ".shellcheckrc", "disable=SC2086\n")

    # when
    rc = checks.call_shellcheck(["."], short=True)

    # then
    out = capsys.readouterr().out
    assert rc == 1
    assert "scripts/unquoted.sh" in out
    assert "SC2086" in out


@pytest.mark.parametrize("short", [True, False])
@pytest.mark.parametrize("tool", ["actionlint", "shellcheck"])
def test_a_linter_refuses_when_git_is_not_installed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool: str,
    short: bool,
) -> None:
    # given
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", _path_without_git(tmp_path))

    # when
    rc = checks.CHECKS[tool](["."], short)

    # then
    assert rc == 127
    assert capsys.readouterr().out.splitlines() == [
        f"[fail] {tool} (git not installed)"
    ]


@pytest.mark.parametrize("tool", ["actionlint", "shellcheck"])
def test_a_linter_refuses_to_run_from_a_subdirectory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool: str,
) -> None:
    # given: from scripts/, git lists paths relative to scripts/, so a rule
    # written against repository paths would match nothing and read as a pass
    repo = _tracked_repo(
        tmp_path,
        monkeypatch,
        {
            "scripts/unquoted.sh": SCRIPT_UNQUOTED,
            ".github/workflows/broken.yml": WORKFLOW_BROKEN,
        },
    )
    monkeypatch.chdir(repo / "scripts")

    # when
    rc = checks.CHECKS[tool](["."], True)

    # then
    assert rc == 1
    assert capsys.readouterr().out.splitlines() == [
        f"[fail] {tool} (run from the repository root)"
    ]


@pytest.mark.parametrize("tool", ["actionlint", "shellcheck"])
@pytest.mark.parametrize(
    "where", ["outside a repository", "a path outside the repository"]
)
def test_a_linter_fails_when_git_cannot_list_the_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tool: str,
    where: str,
) -> None:
    # given
    if where == "outside a repository":
        # pytest's basetemp lies inside the suite's own checkout; the ceiling
        # keeps git from finding that repository above tmp_path
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
        paths = ["."]
    else:
        # at the root of a repository, so the listing itself is what fails
        _tracked_repo(tmp_path, monkeypatch, {"scripts/unquoted.sh": SCRIPT_UNQUOTED})
        paths = ["../elsewhere.sh"]

    # when
    rc = checks.CHECKS[tool](paths, True)

    # then
    assert rc == 1
    assert capsys.readouterr().out.splitlines() == [
        f"[fail] {tool} (git ls-files failed)"
    ]


@pytest.mark.parametrize(
    ("tool", "relative", "text"),
    [
        ("actionlint", ".github/workflows/unquoted.yml", WORKFLOW_UNQUOTED_RUN),
        ("shellcheck", "scripts/unquoted.sh", SCRIPT_UNQUOTED),
    ],
)
def test_a_verbose_run_streams_the_linter_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    tool: str,
    relative: str,
    text: str,
) -> None:
    # given
    _tracked_repo(tmp_path, monkeypatch, {relative: text})

    # when
    rc = checks.CHECKS[tool](["."], False)

    # then: the linter writes to the inherited stdout itself, so only
    # file-descriptor capture sees its report; order across the two writers
    # is not asserted
    out = capfd.readouterr().out
    assert rc == 1
    assert f"** {tool.upper()} **" in out
    assert relative in out
    assert "SC2086" in out
    assert f"[fail] {tool} (exit 1)" in out


def test_actionlint_fails_on_a_broken_workflow_and_names_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given: the broken one uses the .yaml spelling, which counts too
    _tracked_repo(
        tmp_path,
        monkeypatch,
        {
            ".github/workflows/clean.yml": WORKFLOW_CLEAN,
            ".github/workflows/broken.yaml": WORKFLOW_BROKEN,
        },
    )

    # when
    rc = checks.call_actionlint(["."], short=True)

    # then
    out = capsys.readouterr().out
    assert rc == 1
    assert ".github/workflows/broken.yaml" in out
    assert "clean.yml" not in out


def test_actionlint_reports_an_unquoted_variable_in_a_run_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given: a workflow valid in every other respect, so only the shellcheck
    # integration inside actionlint can fail it
    _tracked_repo(
        tmp_path, monkeypatch, {".github/workflows/unquoted.yml": WORKFLOW_UNQUOTED_RUN}
    )

    # when
    rc = checks.call_actionlint(["."], short=True)

    # then
    out = capsys.readouterr().out
    assert rc == 1
    assert ".github/workflows/unquoted.yml" in out
    assert "SC2086" in out


def test_actionlint_lints_only_tracked_workflows_directly_under_the_workflow_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given: broken YAML everywhere except the one real, tracked workflow
    repo = _tracked_repo(
        tmp_path,
        monkeypatch,
        {
            ".github/workflows/clean.yml": WORKFLOW_CLEAN,
            ".github/workflows/sub/nested.yml": WORKFLOW_BROKEN,
            ".github/release-drafter.yaml": WORKFLOW_BROKEN,
            "config/broken.yml": WORKFLOW_BROKEN,
        },
    )
    _write(repo, ".github/workflows/untracked.yml", WORKFLOW_BROKEN)

    # when
    rc = checks.call_actionlint(["."], short=True)

    # then
    assert rc == 0
    assert capsys.readouterr().out.splitlines() == ["[ok] actionlint"]


def test_a_narrowed_run_lints_only_the_selected_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given
    _tracked_repo(tmp_path, monkeypatch, NARROWING_TREE)

    # when
    rc = checks.call_actionlint([".github/workflows/picked.yml"], short=True)

    # then
    out = capsys.readouterr().out
    assert rc == 1
    assert ".github/workflows/picked.yml" in out
    assert "sibling.yml" not in out


def test_a_run_narrowed_to_a_script_hands_actionlint_no_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given
    _tracked_repo(tmp_path, monkeypatch, NARROWING_TREE)

    # when
    rc = checks.call_actionlint(["scripts/unquoted.sh"], short=True)

    # then
    assert rc == 0
    assert capsys.readouterr().out.splitlines() == ["[ok] actionlint (no files)"]


def test_actionlint_refuses_to_run_without_shellcheck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # given: a workflow whose only finding needs shellcheck, and a PATH with
    # nothing on it, so shellcheck is really absent on every platform
    _tracked_repo(
        tmp_path, monkeypatch, {".github/workflows/unquoted.yml": WORKFLOW_UNQUOTED_RUN}
    )
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    # when
    rc = checks.call_actionlint(["."], short=True)

    # then
    assert rc == 127
    assert capsys.readouterr().out.splitlines() == [
        "[fail] actionlint (shellcheck not installed)"
    ]


@pytest.mark.parametrize(
    "config", [".github/actionlint.yaml", ".github/actionlint.yml"]
)
@pytest.mark.parametrize("tracked", [True, False])
def test_actionlint_refuses_to_run_with_a_configuration_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    config: str,
    tracked: bool,
) -> None:
    # given: a configuration that would hide the run-block finding; "**"
    # matches the workflow however its path is spelled on the command line
    repo = _tracked_repo(
        tmp_path, monkeypatch, {".github/workflows/unquoted.yml": WORKFLOW_UNQUOTED_RUN}
    )
    _write(repo, config, 'paths:\n  "**":\n    ignore:\n      - "SC2086"\n')
    if tracked:
        _git(repo, "add", config)

    # when
    rc = checks.call_actionlint(["."], short=True)

    # then
    assert rc == 1
    assert capsys.readouterr().out.splitlines() == [
        f"[fail] actionlint ({config} is not allowed)"
    ]


@pytest.mark.parametrize(
    "source", ["SHELLCHECK_OPTS", "a .shellcheckrc above the repository"]
)
def test_configuration_outside_the_checkout_hides_no_run_block_finding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    source: str,
) -> None:
    # given
    _tracked_repo(
        tmp_path, monkeypatch, {".github/workflows/unquoted.yml": WORKFLOW_UNQUOTED_RUN}
    )
    if source == "SHELLCHECK_OPTS":
        monkeypatch.setenv("SHELLCHECK_OPTS", "--exclude=SC2086")
    else:
        _write(tmp_path, ".shellcheckrc", "disable=SC2086\n")

    # when
    rc = checks.call_actionlint(["."], short=True)

    # then
    out = capsys.readouterr().out
    assert rc == 1
    assert ".github/workflows/unquoted.yml" in out
    assert "SC2086" in out


@pytest.mark.parametrize(
    ("tool", "trigger", "value"),
    [
        ("actionlint", "files", r"^\.github/workflows/"),
        ("shellcheck", "types", ["shell"]),
    ],
)
def test_a_commit_hook_runs_each_linter_through_the_runner(
    tool: str, trigger: str, value: object
) -> None:
    # given
    config = yaml.safe_load(
        (_REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    )
    hooks = {
        hook["id"]: (repo["repo"], hook)
        for repo in config["repos"]
        for hook in repo["hooks"]
    }

    # when
    source, hook = hooks[tool]

    # then
    assert source == "local"
    assert hook["entry"].strip() == f"python3 ./tools/checks.py {tool}"
    assert hook["language"] == "system"
    assert hook["pass_filenames"] is False
    assert hook[trigger] == value
