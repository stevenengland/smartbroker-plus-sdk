"""Architecture invariant: password-gated sudo stays a human's opt-in step.

The ``vscode`` user has passwordless sudo, so any process in the dev container
-- an agent included -- can become root. ``.devcontainer/harden-sudo.sh`` lets
a human put sudo behind a password only they know, typed into a terminal and
never baked into an image layer. That only holds while the script refuses to
run without a terminal or as the wrong user, keeps the password out of a
trace, ships executable, and stays discoverable from the creation step and the
dev container README, including how to undo it.

No test here reaches the real ``sudo``, ``chpasswd``, ``visudo``, ``usermod``
or this machine's accounts. Every run gets a ``PATH`` holding nothing but what
the test put there -- the script names every command bare -- and the runs that
get past the guards find only the stand-ins in ``_privileged_fakes``, which
work inside the test's own directory.
"""

import os
import select
import subprocess
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Optional

import pytest

from tests.architecture._devcontainer_config import (  # private-import-allow: test-suite-internal helper
    DEVCONTAINER_DIR,
    REPO_ROOT,
)
from tests.architecture._shell import (  # private-import-allow: test-suite-internal helper
    BASH,
    needs_bash,
)
from tests.architecture import (  # private-import-allow: test-suite-internal helper
    _privileged_fakes as fakes,
)

_HARDEN = DEVCONTAINER_DIR / "harden-sudo.sh"
_HARDEN_PATH = ".devcontainer/harden-sudo.sh"
_POST_CREATE = DEVCONTAINER_DIR / "post-create.sh"
_README = DEVCONTAINER_DIR / "README.md"
_NO_TERMINAL = "must be run interactively in a terminal"
_SPACED_PASSWORD = "  two words  "
_DRIVE_TIMEOUT_SECONDS = 30


@pytest.fixture
def terminal() -> Iterator[int]:
    """Yield the terminal end of a pseudo-terminal, or skip where there is none."""
    pty = pytest.importorskip("pty", reason="pseudo-terminals are POSIX-only")
    try:
        controller, terminal_end = pty.openpty()
    except OSError as refused:
        pytest.skip(f"this platform refused a pseudo-terminal: {refused}")
    yield terminal_end
    os.close(controller)
    os.close(terminal_end)


def _run_hardening(
    only_path: Path,
    *bash_flags: str,
    stdin: Optional[int] = None,
    stdout: Optional[int] = None,
    shell_options: str = "",
) -> "subprocess.CompletedProcess[str]":
    """Run the script with ``only_path`` as its whole ``PATH``."""
    return subprocess.run(
        [str(BASH), *bash_flags, str(_HARDEN)],
        stdin=subprocess.DEVNULL if stdin is None else stdin,
        stdout=subprocess.PIPE if stdout is None else stdout,
        stderr=subprocess.PIPE,
        env={**os.environ, "PATH": str(only_path), "SHELLOPTS": shell_options},
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


@pytest.fixture
def sandbox(tmp_path: Path) -> Path:
    """Install the privileged stand-ins and return the directory they work in."""
    pytest.importorskip("pty", reason="pseudo-terminals are POSIX-only")
    fakes.install(tmp_path / "bin", tmp_path)
    return tmp_path


def _drive(
    sandbox: Path,
    answers: Sequence[tuple[str, str]],
    *script_args: str,
) -> tuple[int, str]:
    """Run the script on a pseudo-terminal, typing each answer at its prompt.

    stderr goes to the terminal too, as it does for a person: ``read -p``
    writes its prompt there.

    Returns:
        The exit status and everything the terminal showed.
    """
    import pty

    controller, terminal_end = pty.openpty()
    started = subprocess.Popen(
        [str(BASH), str(_HARDEN), *script_args],
        stdin=terminal_end,
        stdout=terminal_end,
        stderr=terminal_end,
        env={
            "PATH": str(sandbox / "bin"),
            "HOME": str(sandbox),
            fakes.SANDBOX_VARIABLE: str(sandbox),
        },
    )
    os.close(terminal_end)
    shown = _answer_prompts(controller, list(answers))
    os.close(controller)
    return started.wait(timeout=_DRIVE_TIMEOUT_SECONDS), shown


def _read_terminal(controller: int) -> Optional[str]:
    """Return what the terminal shows next: empty while quiet, ``None`` once closed."""
    readable, _, _ = select.select([controller], [], [], 0.1)
    if not readable:
        return ""
    try:
        chunk = os.read(controller, 4096)
    except OSError:
        return None
    return chunk.decode("utf-8", errors="replace") if chunk else None


def _answer_prompts(controller: int, answers: list[tuple[str, str]]) -> str:
    """Read the terminal until it closes, answering prompts in order."""
    shown = ""
    deadline = time.monotonic() + _DRIVE_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        chunk = _read_terminal(controller)
        if chunk is None:
            break
        shown += chunk
        if answers and answers[0][0] in shown:
            prompt, answer = answers.pop(0)
            shown = shown.replace(prompt, f"<{prompt.strip()}>", 1)
            os.write(controller, f"{answer}\n".encode("utf-8"))
    return shown


def _stdin_of(sandbox: Path, command: str) -> list[str]:
    return [call.stdin for call in fakes.calls(sandbox) if call.cmd == command]


def _commands_run(sandbox: Path) -> list[str]:
    return [call.cmd for call in fakes.calls(sandbox)]


def _type_new_password(password: str) -> list[tuple[str, str]]:
    return [("New sudo password:", password), ("Retype password:", password)]


def test_the_hardening_script_is_tracked_and_executable() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-s", _HARDEN_PATH],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )

    assert listed.stdout.startswith("100755 "), (
        f"{_HARDEN_PATH} must be git-tracked with mode 100755 so a fresh clone "
        f"can run it directly; git ls-files -s reported {listed.stdout!r}."
    )


@needs_bash
def test_the_hardening_script_refuses_to_run_without_a_terminal(
    tmp_path: Path,
) -> None:
    finished = _run_hardening(tmp_path)

    assert finished.returncode == 1
    assert _NO_TERMINAL in finished.stderr


@needs_bash
def test_the_hardening_script_refuses_a_terminal_it_can_only_write_to(
    tmp_path: Path,
    terminal: int,
) -> None:
    finished = _run_hardening(tmp_path, stdout=terminal)

    assert finished.returncode == 1
    assert _NO_TERMINAL in finished.stderr


@needs_bash
def test_the_hardening_script_refuses_a_terminal_it_can_only_read_from(
    tmp_path: Path,
    terminal: int,
) -> None:
    finished = _run_hardening(tmp_path, stdin=terminal)

    assert finished.returncode == 1
    assert _NO_TERMINAL in finished.stderr


@needs_bash
def test_the_hardening_script_refuses_to_run_as_another_user(
    tmp_path: Path,
    terminal: int,
) -> None:
    fake_id = tmp_path / "id"
    fake_id.write_text("#!/bin/sh\necho root\n", encoding="utf-8")
    fake_id.chmod(0o755)

    finished = _run_hardening(tmp_path, stdin=terminal, stdout=terminal)

    assert finished.returncode == 1
    assert "run this as 'vscode'" in finished.stderr


@needs_bash
@pytest.mark.parametrize(
    ("bash_flags", "shell_options"),
    [(("-x",), ""), ((), "xtrace")],
    ids=["bash -x", "inherited SHELLOPTS"],
)
def test_the_hardening_script_switches_command_tracing_off(
    tmp_path: Path,
    bash_flags: tuple[str, ...],
    shell_options: str,
) -> None:
    finished = _run_hardening(tmp_path, *bash_flags, shell_options=shell_options)

    traced = [line for line in finished.stderr.splitlines() if line.startswith("+")]
    assert traced == ["+ set +x"], (
        "A trace would print the password as it is assigned, so the script must "
        f"turn tracing off before anything else; it traced {traced!r}."
    )


@needs_bash
def test_a_password_with_surrounding_spaces_is_set_and_verified_unchanged(
    sandbox: Path,
) -> None:
    status, shown = _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    assert status == 0, shown
    assert "Done." in shown
    assert _stdin_of(sandbox, "chpasswd") == [f"vscode:{_SPACED_PASSWORD}\n"]
    assert _stdin_of(sandbox, "sudo -S") == [f"{_SPACED_PASSWORD}\n"], (
        "The password sudo is asked to accept must be the one that was set; a "
        "trimmed copy on either side locks sudo for good."
    )


@needs_bash
def test_the_gated_rule_keeps_no_sudo_timestamp(sandbox: Path) -> None:
    status, shown = _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    assert status == 0, shown
    assert fakes.live_rule(sandbox).read_text(encoding="utf-8").splitlines() == [
        "Defaults:vscode timestamp_timeout=0",
        "vscode ALL=(root) ALL",
    ]


@needs_bash
def test_the_password_never_reaches_an_argument_list(sandbox: Path) -> None:
    _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    arguments = [arg for call in fakes.calls(sandbox) for arg in call.argv]
    assert arguments
    assert all("two words" not in arg for arg in arguments)


@needs_bash
@pytest.mark.parametrize(
    ("prepare", "refusal"),
    [
        (
            lambda sandbox: fakes.state(sandbox, "shadow_field").write_text(
                "$y$j9T$salt$hash", encoding="utf-8"
            ),
            "already has a login password",
        ),
        (
            lambda sandbox: fakes.state(sandbox, "shadow_field").write_text(
                "", encoding="utf-8"
            ),
            "already has a login password",
        ),
        (
            lambda sandbox: fakes.state(sandbox, "extra_grants").write_text(
                "(root) NOPASSWD: /usr/bin/apt-get\n", encoding="utf-8"
            ),
            "other sudoers rules grant 'vscode' sudo too",
        ),
        (
            lambda sandbox: fakes.live_rule(sandbox).write_text(
                "vscode ALL=(ALL) NOPASSWD:ALL\n", encoding="utf-8"
            ),
            "is not the stock 'vscode ALL=(root) NOPASSWD:ALL'",
        ),
    ],
    ids=[
        "login password",
        "empty password",
        "another passwordless grant",
        "edited rule",
    ],
)
def test_a_set_up_outside_the_stock_one_is_refused_before_any_prompt(
    sandbox: Path,
    prepare: Callable[[Path], object],
    refusal: str,
) -> None:
    prepare(sandbox)

    status, shown = _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    assert status == 1
    assert refusal in shown
    assert "New sudo password" not in shown
    assert not {"chpasswd", "mv", "usermod"} & set(_commands_run(sandbox))


@needs_bash
def test_a_password_sudo_will_not_accept_is_rolled_back_by_the_root_shell(
    sandbox: Path,
) -> None:
    fakes.state(sandbox, "reject_password").touch()

    status, shown = _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    assert status == 1
    assert "sudo did not accept the password just set" in shown
    assert "are back in place" in shown
    assert (
        fakes.live_rule(sandbox).read_text(encoding="utf-8")
        == "vscode ALL=(root) NOPASSWD:ALL\n"
    )
    assert not fakes.state(sandbox, "password").exists()
    assert _commands_run(sandbox)[-2:] == ["usermod", "sed"], (
        "The rollback must lock the password and then scrub the hash usermod "
        "left in the shadow backup."
    )


@needs_bash
def test_the_rollback_scrubs_only_this_users_entry_in_the_shadow_backup(
    sandbox: Path,
) -> None:
    fakes.state(sandbox, "reject_password").touch()

    _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    scrub = [call.argv for call in fakes.calls(sandbox) if call.cmd == "sed"]
    assert scrub == [
        ["-i", "-e", "s/^vscode:[^:]*:/vscode:!:/", str(sandbox / "etc" / "shadow-")]
    ]


@needs_bash
def test_a_rerun_does_not_claim_sudo_works_without_checking(sandbox: Path) -> None:
    _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    status, shown = _drive(sandbox, [])

    assert status == 0
    assert "Nothing changed." in shown
    assert "did not check that the password opens sudo" in shown


@needs_bash
def test_undo_puts_the_stock_rule_back_and_scrubs_the_password(sandbox: Path) -> None:
    _drive(sandbox, _type_new_password(_SPACED_PASSWORD))

    status, shown = _drive(
        sandbox, [("Current sudo password:", _SPACED_PASSWORD)], "--undo"
    )

    assert status == 0, shown
    assert "sudo is passwordless again" in shown
    assert (
        fakes.live_rule(sandbox).read_text(encoding="utf-8")
        == "vscode ALL=(root) NOPASSWD:ALL\n"
    )
    assert _stdin_of(sandbox, "sudo -S")[-1] == f"{_SPACED_PASSWORD}\n"
    assert _commands_run(sandbox)[-2:] == ["usermod", "sed"]


@needs_bash
def test_undo_with_the_wrong_password_changes_nothing(sandbox: Path) -> None:
    _drive(sandbox, _type_new_password(_SPACED_PASSWORD))
    gated_rule = fakes.live_rule(sandbox).read_text(encoding="utf-8")

    status, shown = _drive(
        sandbox, [("Current sudo password:", _SPACED_PASSWORD.strip())], "--undo"
    )

    assert status == 1
    assert "sudo did not accept the password" in shown
    assert fakes.live_rule(sandbox).read_text(encoding="utf-8") == gated_rule


def test_post_create_tells_the_user_how_to_gate_sudo() -> None:
    assert _HARDEN_PATH in _POST_CREATE.read_text(encoding="utf-8")


def test_the_devcontainer_readme_documents_the_undo() -> None:
    readme = _README.read_text(encoding="utf-8")

    assert "harden-sudo.sh --undo" in readme
    assert "vscode ALL=(root) NOPASSWD:ALL" in readme
    assert "Rebuild Container" in readme


def test_the_devcontainer_readme_warns_that_docker_needs_a_hand_after_a_restart() -> (
    None
):
    readme = _README.read_text(encoding="utf-8")

    assert "Docker stops working after every container restart" in readme
    assert "/usr/local/share/docker-init.sh" in readme
