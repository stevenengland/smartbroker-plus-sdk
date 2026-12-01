"""Run ``sbplus`` against the Smartbroker+ sandbox described by ``.env.sandbox``.

Usage, from the repository root::

    python -m tools.sandbox_cli -o json positions list 2>/tmp/sbplus.err \\
      | python3 skills/sbplus/redact.py

The launcher pins the target to the sandbox and nothing else. It reads
``.env.sandbox`` with the same literal reader as the sandbox test tier, drops
every ``SMARTBROKER_*`` variable and ``SBP_LOG`` inherited from the shell, and
runs the CLI against the sandbox token cache (see ``tools/sandbox_target.py``)
with no credential selectors: in that directory the sandbox login is the only
and active credential, so every command, ``auth`` included, acts on it. It
does not redact: stdout and stderr pass through byte for byte, so callers
still pipe stdout through ``skills/sbplus/redact.py`` (adding ``--text`` for
``auth status``, which prints text), send stderr to a file
that only the operator reads, and an
``orders calculate`` response written to a file stays fit for
``orders place``.

It aborts before the CLI starts when:

* the file is missing, unreadable or not UTF-8, or a required key is empty;
* ``SB_SANDBOX_BASE_URL`` or a set ``SB_SANDBOX_AUTH_BASE_URL`` is not an
  HTTPS URL at an approved sandbox origin, or ``SB_SANDBOX_ENV`` names
  another environment. The test tier's ``SB_SANDBOX_ALLOW_NON_SAND`` bypass
  is not honoured;
* the sandbox cache does not hold exactly the configured credential, issued
  by the configured server (see ``tools/sandbox_credential.py``);
* the arguments ask for verbose output (``-v``, ``--verbose``), which dumps
  unredacted bodies, or for ``auth login``, which is the operator's browser
  flow (``python -m tools.sandbox_login``), or try to re-target the CLI with
  a global such as ``--base-url``;
* an ``auth`` subcommand other than ``status``, ``refresh`` or ``logout`` is
  asked for, or one of those is given an alias or ``--all``.

Exit codes: the CLI's own, or 64 when the arguments are refused and 78 when
the sandbox configuration is unusable.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Sequence

from tools.env_file import read_env_file
from tools.sandbox_credential import SandboxCredentialError, check_sandbox_cache
from tools.sandbox_target import (
    ACCOUNT_VAR,
    AUTH_BASE_URL_VAR,
    BASE_URL_VAR,
    CLIENT_ID_VAR,
    CLIENT_SECRET_VAR,
    ENV_VAR,
    PORTFOLIO_VAR,
    SANDBOX,
    is_sandbox_url,
    sandbox_cache_dir,
    scrubbed_environment,
    session_variables,
)

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env.sandbox"

EXIT_REFUSED = 64
EXIT_CONFIG = 78

REQUIRED_VARS = (
    BASE_URL_VAR,
    CLIENT_ID_VAR,
    CLIENT_SECRET_VAR,
    PORTFOLIO_VAR,
    ACCOUNT_VAR,
)

_PREFIX = "sandbox_cli: "

_VALUE_GLOBALS = frozenset({"-o", "--output", "--timeout"})
_TARGET_GLOBALS = (
    "--base-url",
    "--client-id",
    "--client-secret",
    "--env",
    "--auth-base-url",
    "--redirect-uri",
    "--cache-dir",
)
_AUTH = "auth"
_LOGIN = "login"
_AUTH_ALLOWED = ("status", "refresh", "logout")


class LauncherError(Exception):
    """The launcher refuses to start the CLI.

    Args:
        message: What is wrong; names keys and flags, never values.
        exit_code: The process exit code to report.
    """

    def __init__(self, message: str, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


@dataclass(frozen=True)
class SandboxConfig:
    """The validated ``SB_SANDBOX_*`` values the CLI is pointed at."""

    values: Mapping[str, str]

    @property
    def base_url(self) -> str:
        """The sandbox API base URL."""
        return self.values[BASE_URL_VAR]

    @property
    def client_id(self) -> str:
        """The sandbox OAuth client id."""
        return self.values[CLIENT_ID_VAR]

    @property
    def auth_base_url(self) -> str:
        """The auth server override, or an empty string."""
        return self.values.get(AUTH_BASE_URL_VAR, "")


def load_config(path: Path, required: Sequence[str] = REQUIRED_VARS) -> SandboxConfig:
    """Read and validate the sandbox environment file.

    Args:
        path: The ``.env.sandbox`` file.
        required: The keys that must be set and non-empty.

    Returns:
        The validated configuration.

    Raises:
        LauncherError: The file is missing, a required key is empty, or a
            URL or environment does not name the sandbox.
    """
    if not path.is_file():
        raise LauncherError(
            f"{path.name} not found at the repository root", EXIT_CONFIG
        )
    try:
        values = read_env_file(path)
    except (OSError, UnicodeError) as exc:
        raise LauncherError(
            f"{path.name} could not be read: {type(exc).__name__}", EXIT_CONFIG
        ) from exc
    empty = [key for key in required if not values.get(key)]
    if empty:
        raise LauncherError(
            f"empty or missing in {path.name}: {', '.join(empty)}", EXIT_CONFIG
        )
    config = SandboxConfig(values=values)
    _require_sandbox(config)
    return config


def _require_sandbox(config: SandboxConfig) -> None:
    urls = {BASE_URL_VAR: config.base_url, AUTH_BASE_URL_VAR: config.auth_base_url}
    for name, url in urls.items():
        if url and not is_sandbox_url(url):
            raise LauncherError(
                f"{name} is not an HTTPS URL at an approved sandbox origin",
                EXIT_CONFIG,
            )
    if config.values.get(ENV_VAR, SANDBOX) not in {"", SANDBOX}:
        raise LauncherError(
            f"{ENV_VAR} names an environment other than '{SANDBOX}'", EXIT_CONFIG
        )


def screen_arguments(argv: Sequence[str]) -> None:
    """Refuse the arguments that could leave the sandbox or leak unredacted.

    Args:
        argv: The arguments meant for ``sbplus``.

    Raises:
        LauncherError: The arguments are refused.
    """
    for token in argv:
        _refuse_token(token)
    command = _positionals(argv)
    if command and command[0] == _AUTH:
        _screen_auth(argv, command[1:])


def _refuse_token(token: str) -> None:
    name = token.partition("=")[0]
    is_short_cluster = token.startswith("-") and not token.startswith("--")
    if name == "--verbose" or (is_short_cluster and "v" in token):
        raise LauncherError(
            "verbose output is refused: it dumps unredacted bodies", EXIT_REFUSED
        )
    if name in _TARGET_GLOBALS:
        raise LauncherError(
            f"{name} is refused: the launcher pins the sandbox target", EXIT_REFUSED
        )


def _positionals(argv: Sequence[str]) -> list[str]:
    found: list[str] = []
    skip_value = False
    for token in argv:
        if skip_value:
            skip_value = False
        elif token in _VALUE_GLOBALS and not found:
            skip_value = True
        elif not token.startswith("-"):
            found.append(token)
    return found


def _screen_auth(argv: Sequence[str], rest: Sequence[str]) -> None:
    if not rest:
        raise LauncherError(
            f"name an auth subcommand: {', '.join(_AUTH_ALLOWED)}", EXIT_REFUSED
        )
    subcommand = rest[0]
    if subcommand == _LOGIN:
        raise LauncherError(
            "auth login is refused: the operator logs in with "
            "'python -m tools.sandbox_login'",
            EXIT_REFUSED,
        )
    if subcommand not in _AUTH_ALLOWED:
        raise LauncherError(
            f"auth {subcommand} is refused; allowed: {', '.join(_AUTH_ALLOWED)}",
            EXIT_REFUSED,
        )
    if "--all" in argv or "--" in argv or len(rest) > 1:
        raise LauncherError(
            f"auth {subcommand} takes no alias or --all here: "
            "it acts on the sandbox login",
            EXIT_REFUSED,
        )


def build_environment(
    environ: Mapping[str, str],
    config: SandboxConfig,
    cache_dir: Path,
) -> dict[str, str]:
    """Return the CLI's environment: inherited, scrubbed, then pinned to the sandbox.

    No credential selector is set. The CLI takes the credential from the
    sandbox cache's active pointer and its issuer from the preferences stored
    with it, which :func:`tools.sandbox_credential.check_sandbox_cache` has
    checked against the configuration. A selector would add nothing: the CLI
    refreshes a credential only at its stored issuer and refuses an API
    command whose ``SMARTBROKER_ENV`` names another.

    Args:
        environ: The inherited environment.
        config: The validated sandbox configuration.
        cache_dir: The sandbox token cache directory.

    Returns:
        The environment for the CLI process.
    """
    env = scrubbed_environment(environ)
    env.pop("FORCE_COLOR", None)
    env["NO_COLOR"] = "1"
    env["SMARTBROKER_NON_INTERACTIVE"] = "1"
    env.update(session_variables(config.values, cache_dir))
    return env


def prepare(
    argv: Sequence[str],
    env_file: Path,
    environ: Mapping[str, str],
) -> tuple[list[str], dict[str, str]]:
    """Validate everything and return the CLI command line and environment.

    Args:
        argv: The arguments meant for ``sbplus``.
        env_file: The sandbox environment file.
        environ: The inherited environment.

    Returns:
        The command to run and its environment.

    Raises:
        LauncherError: The launcher refuses to start the CLI.
    """
    screen_arguments(argv)
    config = load_config(env_file)
    cache_dir = sandbox_cache_dir(environ)
    try:
        check_sandbox_cache(
            config.base_url, config.client_id, config.auth_base_url, cache_dir
        )
    except SandboxCredentialError as exc:
        raise LauncherError(str(exc), EXIT_CONFIG) from exc
    command = [sys.executable, "-m", "smartbroker_plus_sdk", *argv]
    return command, build_environment(environ, config, cache_dir)


def main(
    argv: Optional[Sequence[str]] = None,
    env_file: Path = ENV_FILE,
    environ: Optional[Mapping[str, str]] = None,
) -> int:
    """Run the CLI against the sandbox and return its exit code.

    Args:
        argv: Arguments for ``sbplus``; defaults to ``sys.argv[1:]``.
        env_file: The sandbox environment file.
        environ: The inherited environment; defaults to ``os.environ``.

    Returns:
        The CLI's exit code, or the launcher's when it refuses to start it.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    inherited = dict(os.environ) if environ is None else environ
    try:
        command, env = prepare(args, env_file, inherited)
    except LauncherError as exc:
        sys.stderr.write(f"{_PREFIX}{exc}\n")
        return exc.exit_code
    return subprocess.run(command, env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
