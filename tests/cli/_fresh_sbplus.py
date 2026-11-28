"""Run ``sbplus`` in a process of its own, against a loopback fake broker.

The in-process :class:`tests.cli._harness.Sbplus` puts the loggers back
after every run, but the wire dump's body limit is process-global state with
no public reset: once a trace tier lifts it, every later run in the same
process would inherit the lifted limit. A run that applies the trace tier
therefore goes through :class:`FreshSbplus`, which starts
``python -m smartbroker_plus_sdk`` as a child process, exactly as an
operator's shell does, so nothing it changes outlives it.

The child reaches the network through :class:`tests._loopback_broker.LoopbackBroker`.
Seed its credential with ``base_url=fresh_sbplus.base_url``, so the active
credential points the child at the loopback server and never at a real host.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Optional

_OPERATOR_ENV_PREFIXES = ("SMARTBROKER_", "SBP_")
_COLOUR_ENV = ("FORCE_COLOR", "CLICOLOR_FORCE")
_CHILD_TIMEOUT_S = 60


class FreshSbplus:
    """Runs ``python -m smartbroker_plus_sdk *argv`` as a child process.

    Every ``SMARTBROKER_*`` and ``SBP_*`` variable of this process is
    unset in the child, ``SMARTBROKER_CACHE_DIR`` is the test's cache
    directory, ``COLUMNS`` is 300 and colour is off. Pass the variables a
    test needs through ``env``.

    Args:
        cache_dir: The directory the child reads its credential from.
        base_url: The loopback broker's origin, for seeding.
    """

    def __init__(self, cache_dir: Path, base_url: str) -> None:
        self._cache_dir = cache_dir
        self.base_url = base_url

    def __call__(
        self, *argv: str, env: Optional[Mapping[str, str]] = None
    ) -> subprocess.CompletedProcess[str]:
        """Run ``sbplus *argv`` in a fresh process and wait for it.

        Args:
            *argv: The command line after ``sbplus``.
            env: Extra environment variables for this run.

        Returns:
            The exit code and the decoded stdout and stderr.
        """
        child_env = {
            key: env_value
            for key, env_value in os.environ.items()
            if not key.startswith(_OPERATOR_ENV_PREFIXES) and key not in _COLOUR_ENV
        }
        child_env.update(
            {
                "SMARTBROKER_CACHE_DIR": str(self._cache_dir),
                "COLUMNS": "300",
                "NO_COLOR": "1",
            }
        )
        child_env.update(env or {})
        return subprocess.run(
            [sys.executable, "-m", "smartbroker_plus_sdk", *argv],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=child_env,
            stdin=subprocess.DEVNULL,
            timeout=_CHILD_TIMEOUT_S,
            check=False,
        )
