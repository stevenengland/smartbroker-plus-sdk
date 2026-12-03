"""Tests for tools/lock.py — the compiled-lock helper.

The compiler is stubbed: these tests are about how the helper reports a
compiler failure, not about resolving dependencies. The Python-minor guard
is stubbed too, so the suite behaves the same on every supported interpreter.

The last tests cover where the helper's ``--check`` runs in CI, which is the
part of its contract that keeps a stale compiled lock off the default branch.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, List

import pytest
import yaml
from mockito import ANY, when

from tests._workflows import WORKFLOWS
from tools import lock

REPAIR_COMMAND = "python tools/lock.py"
REQUIRED_JOB = "check_and_coverage"
CODE_TESTING_WORKFLOW = WORKFLOWS / "code_testing.yml"


def _workflow_jobs() -> Dict[str, Any]:
    workflow = yaml.safe_load(CODE_TESTING_WORKFLOW.read_text(encoding="utf-8"))
    return workflow["jobs"]


def _run_commands(job: Dict[str, Any]) -> List[str]:
    return [step.get("run", "") for step in job["steps"]]


@pytest.fixture(autouse=True)
def _skip_python_minor_guard() -> None:  # pyright: ignore[reportUnusedFunction]
    when(lock)._guard_python_minor().thenReturn(None)


def _write_drifted_lock(output_file: Path) -> None:
    output_file.write_text("# not what is committed\n", encoding="utf-8")


def _write_committed_lock_under_the_scratch_path(output_file: Path) -> None:
    """Compile the committed content, but headed by the scratch output path.

    That is what pip-compile really writes into the scratch file: the generated
    header records the ``--output-file`` it was given, so an up-to-date lock is
    only recognised as one after the path is normalised back.
    """
    committed = lock.CONSTRAINTS.read_text(encoding="utf-8")
    output_file.write_text(
        committed.replace(lock._named(lock.CONSTRAINTS), output_file.as_posix()),
        encoding="utf-8",
    )


def _compiler_fails() -> None:
    when(lock)._compile(...).thenRaise(
        subprocess.CalledProcessError(returncode=2, cmd=["pip-compile"]),
    )


def test_expected_compiler_failure_reports_the_lock_and_the_repair_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given the compiler cannot resolve the source inputs
    _compiler_fails()
    # when the lock is regenerated
    exit_code = lock.main([])
    # then the failure is concise, non-zero and repair-oriented
    assert exit_code != 0
    errors = capsys.readouterr().err
    assert "requirements/constraints.txt" in errors
    assert REPAIR_COMMAND in errors
    assert "Traceback" not in errors


def test_the_diagnostic_names_files_the_way_the_documentation_does(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given the compiler cannot resolve the source inputs
    _compiler_fails()
    # when the lock is regenerated
    lock.main([])
    # then every file is named in the repository's own spelling — on Windows
    # a path built from the separator would read requirements\constraints.txt
    errors = capsys.readouterr().err
    for source_input in (
        "requirements/constraints.txt",
        "pyproject.toml",
        "requirements/dev-compile.in",
        "requirements/overrides.in",
    ):
        assert source_input in errors
    assert "\\" not in errors


def test_expected_compiler_failure_under_check_does_not_raise(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given the compiler cannot resolve the source inputs
    _compiler_fails()
    # when the lock is checked
    exit_code = lock.main(["--check"])
    # then the same concise diagnostic is produced instead of a traceback
    assert exit_code != 0
    assert REPAIR_COMMAND in capsys.readouterr().err


def test_unexpected_programming_errors_stay_visible() -> None:
    # given a fault that is not an expected compiler failure
    when(lock)._compile(...).thenRaise(TypeError("bad call"))
    # when the lock is regenerated
    # then the error is not swallowed by the compiler-failure diagnostic
    with pytest.raises(TypeError):
        lock.main([])


def test_a_stale_lock_is_reported_as_stale(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given the compiler produces a result differing from the committed lock
    when(lock)._compile(ANY).thenAnswer(_write_drifted_lock)
    # when the lock is checked
    exit_code = lock.main(["--check"])
    # then the staleness — not a compiler failure — is reported
    assert exit_code == 1
    assert "stale" in capsys.readouterr().err


def test_an_up_to_date_lock_passes_the_check(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given the compiler reproduces the committed lock under the scratch path
    when(lock)._compile(ANY).thenAnswer(_write_committed_lock_under_the_scratch_path)
    # when the lock is checked
    exit_code = lock.main(["--check"])
    # then the scratch path is normalised away and no drift is reported
    assert exit_code == 0
    assert capsys.readouterr().err == ""


def _record_compiler_commands() -> List[List[str]]:
    commands: List[List[str]] = []

    def record(command: List[str], **_: Any) -> None:
        commands.append(command)

    when(subprocess).run(...).thenAnswer(record)
    return commands


def test_named_packages_are_re_resolved_on_regeneration() -> None:
    # given the compiler invocation is recorded instead of run
    commands = _record_compiler_commands()
    # when the lock is regenerated with two packages named for upgrade
    exit_code = lock.main(
        ["--upgrade-package", "anyio", "--upgrade-package", "black"],
    )
    # then each is handed to pip-compile, which re-resolves only those
    assert exit_code == 0
    assert len(commands) == 1
    command = commands[0]
    assert "--upgrade-package=anyio" in command
    assert "--upgrade-package=black" in command


def test_a_plain_regeneration_upgrades_nothing() -> None:
    # given the compiler invocation is recorded instead of run
    commands = _record_compiler_commands()
    # when the lock is regenerated without naming a package
    lock.main([])
    # then every seeded pin is kept
    assert len(commands) == 1
    assert not any(arg.startswith("--upgrade-package") for arg in commands[0])


def test_upgrading_a_package_is_refused_under_check(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given the compiler invocation is recorded instead of run
    commands = _record_compiler_commands()
    # when a check is asked to upgrade a package
    with pytest.raises(SystemExit) as refused:
        lock.main(["--check", "--upgrade-package", "anyio"])
    # then it is a usage error: a check that moves a pin always reports drift
    assert refused.value.code != 0
    assert "--upgrade-package" in capsys.readouterr().err
    assert commands == []


def test_the_required_job_checks_the_lock_before_the_constrained_install() -> None:
    # given the job branch protection requires
    commands = _run_commands(_workflow_jobs()[REQUIRED_JOB])
    # when its steps are read in order
    compiler = next(
        i for i, run in enumerate(commands) if "pip install pip-tools" in run
    )
    checked = next(
        i for i, run in enumerate(commands) if "tools/lock.py --check" in run
    )
    installed = next(
        i for i, run in enumerate(commands) if "requirements/dev.txt" in run
    )
    # then the pinned compiler goes in first and the lock is checked before
    # the full environment, where pip's resolver would obscure the cause
    assert compiler < checked < installed


def test_the_lock_check_is_not_duplicated_by_a_second_job() -> None:
    # given every job in the workflow
    jobs = _workflow_jobs()
    # when the lock check is located
    checking = [
        name
        for name, job in jobs.items()
        if any("tools/lock.py --check" in run for run in _run_commands(job))
    ]
    # then only the required job runs it
    assert checking == [REQUIRED_JOB]
