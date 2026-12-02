"""Sandbox response-capture operator script.

Sandbox-guarded script that drives the SDK against the sandbox API and
writes the redacted response corpus under
``docs/api_official/captured_responses/``. Enforces the sandbox URL safety
check of ``tools/sandbox_target.py`` and the ``SB_SANDBOX_*`` env-var
contract before running.

Raw responses are recorded unredacted, so they exist only while a capture
runs: each is written into a private temporary directory, the redacted
corpus is written from it, and the directory is removed when the capture
ends, also when it fails or is interrupted.

Usage::

    python -m tests.sandbox.capture_responses

Run from the repo root so the script's ``tests.sandbox.*`` imports
resolve.

Required env vars (loaded from .env.sandbox or the environment):
    SB_SANDBOX_BASE_URL              — sandbox API base URL (must contain `.sand.`)
    SB_SANDBOX_CLIENT_ID             — OAuth2 client ID
    SB_SANDBOX_CLIENT_SECRET         — OAuth2 client secret
    SB_SANDBOX_MUTATING_PORTFOLIO_ID — portfolio ID used for mutating-tier captures
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk import SmartbrokerClient
from ._capture_manifest import (
    CAPTURE_DESCRIPTORS,
    CaptureEntry,
    run_stamped_descriptors,
)
from ._capture_session import _RAW_DIR_PREFIX, _STOP_REQUEST, CaptureSession
from ._corpus_writer import corpus_writing_context, write_redacted_corpora
from ._descriptor_driver import drive_descriptors
from ._readonly_capture import capture_readonly_surfaces
from ._response_recorder import record_response
from ._sandbox_client import build_mutating_client, close_httpx_client
from .mutating._cleanup_registry import CleanupRegistry
from tools.env_file import read_env_file
from tools.sandbox_target import is_sandbox_url

_REQUIRED_ENV_VARS = (
    "SB_SANDBOX_BASE_URL",
    "SB_SANDBOX_CLIENT_ID",
    "SB_SANDBOX_CLIENT_SECRET",
    "SB_SANDBOX_MUTATING_PORTFOLIO_ID",
)


_RAW_DIR_MODE = 0o700


_logger = logging.getLogger("sandbox.capture")


# A capture-manifest entry: ``(model bucket, direction, descriptor)``.
_CaptureEntry = CaptureEntry


# Capture manifest re-export so existing call sites and tests keep
# referring to ``capture_responses._CAPTURE_DESCRIPTORS``. The
# manifest itself lives in :mod:`tests.sandbox._capture_manifest` so
# the descriptor-class imports do not push this module over WPS203.
_CAPTURE_DESCRIPTORS: list[_CaptureEntry] = CAPTURE_DESCRIPTORS


def validate_env_vars(env: Optional[dict[str, str]] = None) -> None:
    """Abort with exit code ``2`` if required sandbox env vars are unset.

    Args:
        env: Environment mapping to check; defaults to os.environ.

    Raises:
        SystemExit: Exit code ``2`` after printing a clear message
            naming the first missing variable to stderr.
    """
    if env is None:
        env = dict(os.environ)
    for var in _REQUIRED_ENV_VARS:
        if not env.get(var):
            print(
                f"Error: {var} is not set. Export it or add it to .env.sandbox.",
                file=sys.stderr,
            )
            sys.exit(2)


def _capture_all(env: dict[str, str]) -> int:
    """Drive every order model through the recorder-hooked client.

    For each ``(model, descriptor)`` pair, best-effort drives
    ``calculate`` -> ``place`` -> ``modification-properties`` into its
    ``(model, direction)`` raw directory, then writes the redacted corpus.
    The raw directories share one private temporary directory, which is
    removed when the run ends, whether it returns or raises. Per-
    descriptor failures are collected on ``session.failures``; a
    failing descriptor never aborts the run. Total absence of
    captured files surfaces as exit code ``1`` (treated as a run-
    level failure, not an invocation error).

    Args:
        env: Resolved environment mapping.

    Returns:
        ``0`` when every descriptor succeeded and at least one corpus
        file was written; ``1`` when any descriptor failed or no
        corpus files were produced.
    """
    portfolio_id = env["SB_SANDBOX_MUTATING_PORTFOLIO_ID"]
    config_path = Path(__file__).parent / "_redaction.toml"
    repo_root = Path(__file__).parent.parent.parent
    corpus_root, config, url_templates = corpus_writing_context(config_path, repo_root)

    readonly_written = capture_readonly_surfaces(env)

    raw_dirs: dict[tuple[str, str], str] = {}
    with tempfile.TemporaryDirectory(prefix=_RAW_DIR_PREFIX) as raw_root:

        def _raw_dir_for(key: tuple[str, str]) -> str:
            if key not in raw_dirs:
                raw_dirs[key] = _make_raw_key_dir(raw_root, key)
            return raw_dirs[key]

        client, httpx_client = build_mutating_client(
            env=env,
            event_hooks={"response": [record_response]},
        )
        registry = CleanupRegistry(portfolio_id=portfolio_id)
        session = CaptureSession()
        try:
            drive_descriptors(
                client,
                portfolio_id,
                run_stamped_descriptors(env),
                registry,
                session,
                capture_dir_factory=_raw_dir_for,
            )
        finally:
            _teardown_capture_run(session, registry, client, httpx_client)

        written, captured = write_redacted_corpora(
            raw_dirs,
            corpus_root,
            config,
            url_templates,
        )
    written = readonly_written + written

    if not written:
        print("Error: capture produced no corpus files.", file=sys.stderr)
        return 1

    for path in readonly_written:
        print(f"readonly: {path.relative_to(corpus_root)}")
    for model, stems in captured.items():
        print(f"{model}: {', '.join(stems) or '(none)'}")

    total = len(_CAPTURE_DESCRIPTORS)
    ok = total - len(session.failures)
    _logger.info("capture: %d/%d descriptors ok", ok, total)
    return 1 if session.failures else 0


def _make_raw_key_dir(raw_root: str, key: tuple[str, str]) -> str:
    """Create the private raw-response directory for one ``(model, direction)``.

    Args:
        raw_root: The run's raw-response temporary directory.
        key: The ``(model, direction)`` pair the directory collects.

    Returns:
        The directory path.
    """
    model, direction = key
    key_dir = Path(raw_root) / f"{model}-{direction}"
    key_dir.mkdir(mode=_RAW_DIR_MODE)
    return key_dir.as_posix()


def _teardown_capture_run(
    session: CaptureSession,
    registry: CleanupRegistry,
    client: SmartbrokerClient,
    httpx_client: object,
) -> None:
    """Drop per-run state, drain registry-tracked artefacts, close client.

    Bundles the teardown steps so the ``finally`` block in
    :func:`_capture_all` stays short enough to satisfy WPS243.

    The full cleanup chain (cancel placed orders → flatten any open
    depot positions → assert the registry is drained) mirrors the
    mutating conftest fixture. Bracket-driven SELL descriptors call
    ``register_open_position`` before placing the resting SELL, so a
    partial-bracket failure leaves inventory on the depot; without the
    flatten step that inventory would leak across re-runs and silently
    bleed the finite sandbox budget.

    Args:
        session: Per-run state; ``spot_cache`` is dropped.
        registry: Cleanup registry whose registered orders are cancelled
            and whose registered open positions are flattened.
        client: The recorder-hooked sync client used by the cancellation.
        httpx_client: The owning ``httpx`` client to close.
    """
    session.clear()
    registry.cancel_all(client, _logger)
    registry.flatten_positions(client, _logger)
    registry.assert_drained(client, _logger)
    close_httpx_client(httpx_client)


def _run_from_env(env: Optional[dict[str, str]] = None) -> int:
    """Entry point: read config from environment and run the capture driver.

    Returns:
        ``0`` on full success, ``1`` when any descriptor failed.

    Raises:
        SystemExit: Code ``2`` on invocation errors (missing required
            env var, sandbox URL guard violation).
    """
    if env is None:
        env = dict(os.environ)
        env_file = Path(__file__).parent.parent.parent / ".env.sandbox"
        if env_file.exists():
            for key, value in read_env_file(env_file).items():
                env.setdefault(key, value)

    validate_env_vars(env)
    base_url = env.get("SB_SANDBOX_BASE_URL", "")
    if not is_sandbox_url(base_url):
        print(
            f"Error: SB_SANDBOX_BASE_URL {base_url!r} is not an HTTPS URL at an "
            "approved sandbox origin. Refusing to capture against it.",
            file=sys.stderr,
        )
        sys.exit(2)
    return _capture_all(env)


def main() -> int:
    """Script entry point: configure logging, arm the signal handlers, run.

    Returns:
        The capture run's exit code, or ``128 + signum`` when a SIGTERM or
        SIGHUP arrived after the run's last stopping point.
    """
    logging.basicConfig(  # basicconfig-allow: standalone script entrypoint
        level=logging.INFO, format="%(message)s"
    )
    _STOP_REQUEST.arm()
    return _STOP_REQUEST.exit_status(_run_from_env())


if __name__ == "__main__":
    sys.exit(main())
