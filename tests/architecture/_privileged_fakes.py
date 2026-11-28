"""Stand-ins for the privileged commands ``harden-sudo.sh`` calls.

Run as ``python -I _privileged_fakes.py <command> <args...>`` through the shims
:func:`install` writes. Every fake works inside one sandbox directory, named by
``HARDEN_SUDO_SANDBOX``, and records what it was asked to do there, so a test
can read back what the script handed to ``chpasswd`` or to ``sudo -S`` without
anything on this machine ever being touched.

The fake ``sudo`` runs the script's root shell for real, under ``/bin/sh``, after
rewriting every ``/etc/`` argument into the sandbox. It refuses a root shell
whose own text names ``/etc/``, because a path written there could not be
rewritten and would land on the machine running the tests.
"""

import json
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

SANDBOX_VARIABLE = "HARDEN_SUDO_SANDBOX"
COMMANDS = (
    "id",
    "flock",
    "passwd",
    "sudo",
    "chpasswd",
    "visudo",
    "mv",
    "rm",
    "usermod",
    "sed",
    "getent",
    "runuser",
)
_ENCODING = "utf-8"
_USER = "vscode"
_SHELL = "/bin/sh"
_REFUSED = 97

_Fake = Callable[[list[str]], int]


class RecordedCall(NamedTuple):
    """One call a fake received: the command, its arguments and its stdin."""

    cmd: str
    argv: list[str]
    stdin: str


def install(bin_dir: Path, sandbox: Path) -> None:
    """Write one executable shim per fake into ``bin_dir`` and seed ``sandbox``.

    Args:
        bin_dir: Directory that becomes the script's whole ``PATH``.
        sandbox: Directory standing in for ``/etc`` and holding the fakes' state.
    """
    bin_dir.mkdir(parents=True, exist_ok=True)
    for command in COMMANDS:
        shim = bin_dir / command
        shim.write_text(
            f'#!{_SHELL}\nexec "{sys.executable}" -I "{Path(__file__).resolve()}" {command} "$@"\n',
            encoding=_ENCODING,
        )
        shim.chmod(0o755)
    (sandbox / "etc" / "sudoers.d").mkdir(parents=True, exist_ok=True)
    (sandbox / "state").mkdir(exist_ok=True)
    live_rule(sandbox).write_text(
        f"{_USER} ALL=(root) NOPASSWD:ALL\n", encoding=_ENCODING
    )
    (sandbox / "etc" / "shadow-").write_text("", encoding=_ENCODING)


def live_rule(sandbox: Path) -> Path:
    """Return the sandbox's stand-in for ``/etc/sudoers.d/vscode``."""
    return sandbox / "etc" / "sudoers.d" / _USER


def state(sandbox: Path, name: str) -> Path:
    """Return the path of one piece of fake state, such as ``password``."""
    return sandbox / "state" / name


def calls(sandbox: Path) -> list[RecordedCall]:
    """Return every recorded call, oldest first."""
    log = state(sandbox, "log")
    if not log.exists():
        return []
    return [
        RecordedCall(*json.loads(line))
        for line in log.read_text(encoding=_ENCODING).splitlines()
    ]


def _sandbox() -> Path:
    return Path(os.environ[SANDBOX_VARIABLE])


def _record(command: str, argv: list[str], stdin: str = "") -> None:
    entry = json.dumps([command, argv, stdin])
    with state(_sandbox(), "log").open("a", encoding=_ENCODING) as log:
        log.write(f"{entry}\n")


def _read_line() -> str:
    """Read one line from stdin without buffering past it.

    The fake ``sudo`` hands the rest of its stdin to the command it runs, so it
    must not swallow more than the password line sudo itself would consume.
    """
    collected = b""
    while not collected.endswith(b"\n"):
        chunk = os.read(0, 1)
        if not chunk:
            break
        collected += chunk
    return collected.decode(_ENCODING, errors="replace")


def _inside(path: str) -> Path:
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(_sandbox().resolve()):
        sys.exit(f"fake refused a path outside the sandbox: {path}")
    return resolved


def _password() -> str | None:
    stored = state(_sandbox(), "password")
    return stored.read_text(encoding=_ENCODING) if stored.exists() else None


def _gated() -> bool:
    return "NOPASSWD" not in live_rule(_sandbox()).read_text(encoding=_ENCODING)


def _fake_id(argv: list[str]) -> int:
    print(_USER)
    return 0


def _fake_flock(argv: list[str]) -> int:
    return 0


def _fake_passwd(argv: list[str]) -> int:
    status = "L" if _password() is None else "P"
    print(f"{_USER} {status} 2026-11-20 0 99999 7 -1")
    return 0


def _fake_chpasswd(argv: list[str]) -> int:
    line = _read_line()
    _record("chpasswd", argv, line)
    state(_sandbox(), "password").write_text(
        line.rstrip("\n").split(":", 1)[1], encoding=_ENCODING
    )
    return 0


def _fake_visudo(argv: list[str]) -> int:
    _record("visudo", argv)
    return 0


def _fake_mv(argv: list[str]) -> int:
    _record("mv", argv)
    source, target = argv[-2:]
    _inside(source).replace(_inside(target))
    return 0


def _fake_rm(argv: list[str]) -> int:
    _record("rm", argv)
    paths = [arg for arg in argv if not arg.startswith("-")]
    for path in paths:
        _inside(path).unlink(missing_ok=True)
    return 0


def _fake_usermod(argv: list[str]) -> int:
    _record("usermod", argv)
    state(_sandbox(), "password").unlink(missing_ok=True)
    return 0


def _fake_sed(argv: list[str]) -> int:
    _record("sed", argv)
    _inside(argv[-1])
    return 0


def _fake_getent(argv: list[str]) -> int:
    field_file = state(_sandbox(), "shadow_field")
    field = field_file.read_text(encoding=_ENCODING) if field_file.exists() else "!"
    print(f"{_USER}:{field}:20777:0:99999:7:::")
    return 0


def _fake_runuser(argv: list[str]) -> int:
    command = argv[argv.index("--") + 1 :]
    os.execvp(command[0], command)


def _sudo_listing() -> int:
    grant = "(root) ALL" if _gated() else "(root) NOPASSWD: ALL"
    extra_file = state(_sandbox(), "extra_grants")
    extra = (
        extra_file.read_text(encoding=_ENCODING).splitlines()
        if extra_file.exists()
        else []
    )
    print(f"Matching Defaults entries for {_USER} on fake:\n    env_reset\n")
    print(f"User {_USER} may run the following commands on fake:")
    for line in (grant, *extra):
        print(f"    {line}")
    return 0


def _sudo_authenticates(options: list[str]) -> bool:
    if "-S" not in options:
        if _gated() and "-n" in options:
            print("sudo: a password is required", file=sys.stderr)
            return False
        return True
    attempt = _read_line()
    _record("sudo -S", options, attempt)
    rejects = state(_sandbox(), "reject_password").exists()
    if rejects or attempt.rstrip("\n") != _password():
        print("sudo: 1 incorrect password attempt", file=sys.stderr)
        return False
    return True


def _sudo_root_shell(command: list[str]) -> int:
    script = command[2]
    if "/etc/" in script:
        print("fake sudo: the root shell names /etc/ itself", file=sys.stderr)
        return _REFUSED
    sandbox = str(_sandbox())
    mapped = [sandbox + arg if arg.startswith("/etc/") else arg for arg in command[3:]]
    os.execv(_SHELL, [_SHELL, "-c", script, *mapped])


def _split_sudo(argv: list[str]) -> tuple[list[str], list[str]]:
    options: list[str] = []
    remaining = list(argv)
    while remaining and remaining[0].startswith("-"):
        option = remaining.pop(0)
        options.append(option)
        if option in {"-p", "-U"}:
            options.append(remaining.pop(0))
    return options, remaining


def _sudo_runs(options: list[str], command: list[str]) -> int:
    if not _sudo_authenticates(options):
        return 1
    if command == ["true"]:
        return 0
    if command[:2] == ["sh", "-c"]:
        return _sudo_root_shell(command)
    print(f"fake sudo: unexpected command {command!r}", file=sys.stderr)
    return _REFUSED


def _fake_sudo(argv: list[str]) -> int:
    options, command = _split_sudo(argv)
    if "-l" in options:
        return _sudo_listing()
    if command:
        return _sudo_runs(options, command)
    return 0


_FAKES: Mapping[str, _Fake] = MappingProxyType(
    {
        "id": _fake_id,
        "flock": _fake_flock,
        "passwd": _fake_passwd,
        "sudo": _fake_sudo,
        "chpasswd": _fake_chpasswd,
        "visudo": _fake_visudo,
        "mv": _fake_mv,
        "rm": _fake_rm,
        "usermod": _fake_usermod,
        "sed": _fake_sed,
        "getent": _fake_getent,
        "runuser": _fake_runuser,
    }
)


if __name__ == "__main__":
    sys.exit(_FAKES[sys.argv[1]](sys.argv[2:]))
