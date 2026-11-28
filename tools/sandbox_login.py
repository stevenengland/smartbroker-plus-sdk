"""Log the operator in to the Smartbroker+ sandbox, into the sandbox token cache.

Usage, from the repository root, by the operator (it opens a browser)::

    python -m tools.sandbox_login            # or: --manual

This is the one supported way to onboard the sandbox. It runs
``sbplus auth login`` for the credential ``.env.sandbox`` describes, against
the directory :func:`tools.sandbox_target.sandbox_cache_dir` names, so the
login writes the token, the stored issuer and the active pointer that both
the guarded launcher (``tools/sandbox_cli.py``) and the sandbox test tier
read. The operator's own ``sbplus`` logins live elsewhere and are never
touched.

It validates the configuration as the launcher does and aborts with exit 78
before the CLI starts when the file is unusable or a URL is not an approved
sandbox origin, and with exit 64 for any argument but ``--manual``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Optional, Sequence

from tools.sandbox_cli import ENV_FILE, EXIT_REFUSED, LauncherError, load_config
from tools.sandbox_target import (
    BASE_URL_VAR,
    CLIENT_ID_VAR,
    CLIENT_SECRET_VAR,
    sandbox_cache_dir,
    scrubbed_environment,
    selector_variables,
    session_variables,
)

REQUIRED_VARS = (BASE_URL_VAR, CLIENT_ID_VAR, CLIENT_SECRET_VAR)

_ALLOWED_ARGUMENTS = frozenset({"--manual"})
_PREFIX = "sandbox_login: "


def prepare(
    argv: Sequence[str],
    env_file: Path,
    environ: Mapping[str, str],
) -> tuple[list[str], dict[str, str]]:
    """Validate everything and return the login command line and environment.

    Args:
        argv: The arguments given to the login; only ``--manual`` is allowed.
        env_file: The sandbox environment file.
        environ: The inherited environment.

    Returns:
        The command to run and its environment.

    Raises:
        LauncherError: The login refuses to start.
    """
    refused = [token for token in argv if token not in _ALLOWED_ARGUMENTS]
    if refused:
        raise LauncherError(
            f"only --manual is accepted; refused: {', '.join(refused)}", EXIT_REFUSED
        )
    config = load_config(env_file, required=REQUIRED_VARS)
    env = scrubbed_environment(environ)
    env.update(selector_variables(config.values))
    env.update(session_variables(config.values, sandbox_cache_dir(environ)))
    command = [sys.executable, "-m", "smartbroker_plus_sdk", "auth", "login", *argv]
    return command, env


def main(
    argv: Optional[Sequence[str]] = None,
    env_file: Path = ENV_FILE,
    environ: Optional[Mapping[str, str]] = None,
) -> int:
    """Run the sandbox login and return its exit code.

    Args:
        argv: Arguments for the login; defaults to ``sys.argv[1:]``.
        env_file: The sandbox environment file.
        environ: The inherited environment; defaults to ``os.environ``.

    Returns:
        The CLI's exit code, or the login's own when it refuses to start.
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
