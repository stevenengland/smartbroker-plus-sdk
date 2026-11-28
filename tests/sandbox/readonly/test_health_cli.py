"""Readonly sandbox: ``sbplus health check`` against the live sandbox.

Spawns the installed CLI entry point against the same cached sandbox
credentials used by the in-process readonly tier and asserts that the
command exits 0 with a success render on stderr.
"""

from __future__ import annotations

import subprocess


def test_health_check_cli(sandbox_cli_env: dict[str, str]) -> None:
    env = sandbox_cli_env

    result = subprocess.run(
        ["sbplus", "health", "check"],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
        encoding="utf-8",
        errors="replace",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert "✓" in result.stderr
