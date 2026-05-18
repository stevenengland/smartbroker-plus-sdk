"""Sandbox response-capture operator script.

Sandbox-guarded script that drives the SDK against the sandbox API and
writes the redacted response corpus under
``docs/api_official/captured_responses/``. Enforces the ``.sand.`` URL
safety check and the ``SB_SANDBOX_*`` env-var contract before running,
mirroring ``bootstrap_token.py``.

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

import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Mapping, Optional

from pydantic import ValidationError

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from smartbroker_plus_sdk.trading import RealtimeOrderRequest
from tests.sandbox._response_recorder import record_response
from tests.sandbox._response_redactor import load_redaction_config, redact
from tests.sandbox._sandbox_client import (
    build_mutating_client,
    install_two_factor_source,
)
from tests.sandbox.bootstrap_token import _load_env_file, check_sand_guard
from tests.sandbox.mutating._assets import (
    APPLE_EQUITY,
    APPLE_EQUITY_GETTEX,
    MERCEDES_BENZ_EDG,
)
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry
from tests.sandbox.mutating._descriptors import (
    LimitDescriptor,
    MarketDescriptor,
    OcoDescriptor,
    OrderDescriptor,
    QuoteDescriptor,
    StopLimitDescriptor,
    StopLossDescriptor,
    TrailingStopDescriptor,
)

_REQUIRED_ENV_VARS = (
    "SB_SANDBOX_BASE_URL",
    "SB_SANDBOX_CLIENT_ID",
    "SB_SANDBOX_CLIENT_SECRET",
    "SB_SANDBOX_MUTATING_PORTFOLIO_ID",
)

_ENV_CAPTURE_DIR = "SB_SANDBOX_CAPTURE_DIR"

_ENDPOINT_STEM_MARKERS: tuple[tuple[str, str], ...] = (
    ("orders_calculate_basic", "POST_calculate"),
    ("orders_calculate_realtime", "POST_calculate"),
    ("orders_create_basic", "POST_place"),
    ("orders_create_realtime", "POST_place"),
    ("modification-properties", "GET_modification-properties"),
)

_logger = logging.getLogger("sandbox.capture")

_CAPTURE_DESCRIPTORS: list[tuple[str, OrderDescriptor]] = [
    (
        "market",
        MarketDescriptor(
            name="market_buy_equity",
            direction="BUY",
            units=1.0,
            asset=APPLE_EQUITY,
        ),
    ),
    (
        "limit",
        LimitDescriptor(
            name="limit_buy_basic",
            direction="BUY",
            units=1.0,
            asset=APPLE_EQUITY,
            limit=150.0,
        ),
    ),
    (
        "stop_loss",
        StopLossDescriptor(
            name="stop_loss_basic",
            direction="BUY",
            units=1.0,
            asset=APPLE_EQUITY,
            stop_limit=100.0,
        ),
    ),
    (
        "stop_limit",
        StopLimitDescriptor(
            name="stop_limit_basic",
            direction="BUY",
            units=1.0,
            asset=APPLE_EQUITY,
            stop_limit=100.0,
            limit=95.0,
        ),
    ),
    (
        "oco",
        OcoDescriptor(
            name="oco_basic",
            direction="BUY",
            units=1.0,
            asset=APPLE_EQUITY_GETTEX,
            limit=135.0,
            stop_limit=280.0,
        ),
    ),
    (
        "quote",
        QuoteDescriptor(
            name="quote_basic",
            direction="BUY",
            units=1.0,
            asset=MERCEDES_BENZ_EDG,
        ),
    ),
    (
        "trailing_stop_loss",
        TrailingStopDescriptor(
            name="trailing_stop_loss_basic",
            direction="BUY",
            units=1.0,
            asset=APPLE_EQUITY,
            trailing_stop=10.0,
            trailing_stop_type="ABSOLUTE",
            stop_limit=15.0,
        ),
    ),
]


def validate_env_vars(env: Optional[dict[str, str]] = None) -> None:
    """Abort if required sandbox env vars are unset.

    Args:
        env: Environment mapping to check; defaults to os.environ.

    Raises:
        SystemExit: With a clear message naming the first missing variable.
    """
    if env is None:
        env = dict(os.environ)
    for var in _REQUIRED_ENV_VARS:
        if not env.get(var):
            sys.exit(f"Error: {var} is not set. Export it or add it to .env.sandbox.")


def _classify_endpoint(raw_filename: str) -> Optional[str]:
    """Map a recorder filename to a clean ``<METHOD>_<endpoint>`` stem.

    Recorder filenames look like
    ``POST_b2b_api_v1_portfolios_<id>_orders_calculate_basic.json``. Only
    the three order-flow endpoints belong in the corpus; everything else
    (portfolio listings, token calls) is skipped.

    Args:
        raw_filename: The recorder-produced filename.

    Returns:
        The corpus file stem, or ``None`` when the file is not part of
        the order-flow corpus.
    """
    for marker, stem in _ENDPOINT_STEM_MARKERS:
        if marker in raw_filename:
            return stem
    return None


def write_redacted_corpus(
    raw_dir: Path,
    model: str,
    corpus_root: Path,
    config: Mapping[str, str],
) -> list[Path]:
    """Write redacted order-flow responses from ``raw_dir`` into the corpus.

    Each ``*.json`` file in ``raw_dir`` is classified; order-flow files
    are parsed, redacted, and written to
    ``corpus_root / model / <stem>.json``. Non-order-flow files are
    skipped.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        model: Order-model corpus directory name (e.g. ``"market"``).
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.

    Returns:
        The list of corpus file paths written, in directory-listing order.
    """
    written: list[Path] = []
    model_dir = corpus_root / model
    for raw_file in sorted(raw_dir.glob("*.json")):
        stem = _classify_endpoint(raw_file.name)
        if stem is None:
            continue
        payload = json.loads(raw_file.read_text())
        redacted = redact(payload, config)
        model_dir.mkdir(parents=True, exist_ok=True)
        dest = model_dir / f"{stem}.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n")
        written.append(dest)
    return written


def _capture_all(env: dict[str, str]) -> int:
    """Drive every order model through the recorder-hooked client.

    For each ``(model, descriptor)`` pair, best-effort drives
    ``calculate`` -> ``place`` -> ``modification-properties`` into a
    fresh temp capture dir, then writes the redacted corpus. Endpoint
    failures are logged and never abort; only a total absence of
    captured files is a hard failure.

    Args:
        env: Resolved environment mapping.

    Returns:
        ``0`` on success.

    Raises:
        SystemExit: When the capture produced no corpus files at all.
    """
    portfolio_id = env["SB_SANDBOX_MUTATING_PORTFOLIO_ID"]
    corpus_root = (
        Path(__file__).parent.parent.parent
        / "docs"
        / "api_official"
        / "captured_responses"
    )
    config = load_redaction_config(Path(__file__).parent / "_redaction.toml")

    client, httpx_client = build_mutating_client(
        env=env,
        event_hooks={"response": [record_response]},
    )
    install_two_factor_source(
        client,
        base_url=env.get("SB_SANDBOX_BASE_URL", ""),
        client_id=env.get("SB_SANDBOX_CLIENT_ID", ""),
    )
    registry = CleanupRegistry(portfolio_id=portfolio_id)

    written: list[Path] = []
    captured: dict[str, list[str]] = {}
    try:
        for model, descriptor in _CAPTURE_DESCRIPTORS:
            model_paths = _capture_model(
                client, portfolio_id, descriptor, model, registry, corpus_root, config
            )
            written.extend(model_paths)
            captured[model] = [path.stem for path in model_paths]
    finally:
        registry.cancel_all(client, _logger)
        httpx_client.close()

    if not written:
        sys.exit("Error: capture produced no corpus files.")

    for model, stems in captured.items():
        print(f"{model}: {', '.join(stems) or '(none)'}")
    return 0


def _capture_model(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    model: str,
    registry: CleanupRegistry,
    corpus_root: Path,
    config: Mapping[str, str],
) -> list[Path]:
    """Drive one model into a fresh capture dir and write its corpus.

    The capture dir is wired via ``SB_SANDBOX_CAPTURE_DIR`` for the
    duration of the drive and removed from the environment afterwards so
    a stale value cannot leak into the next model.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptor: The order descriptor for this model.
        model: Order-model corpus directory name.
        registry: Cleanup registry to register placed orders with.
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.

    Returns:
        The corpus file paths written for this model.
    """
    temp_dir = tempfile.mkdtemp()
    os.environ[_ENV_CAPTURE_DIR] = temp_dir
    try:
        _drive_model(client, portfolio_id, descriptor, model, registry)
    finally:
        os.environ.pop(_ENV_CAPTURE_DIR, None)
    return write_redacted_corpus(Path(temp_dir), model, corpus_root, config)


def _drive_model(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    model: str,
    registry: CleanupRegistry,
) -> None:
    """Best-effort drive a single model through the order-flow chain.

    Each step is independently guarded: a ``SmartbrokerApiError`` is
    logged and the chain stops, leaving whatever the recorder captured
    (including the error body) intact.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptor: The order descriptor for this model.
        model: Order-model name, used in log lines.
        registry: Cleanup registry to register placed orders with.
    """
    payload = descriptor.build_order_data(account_lookup=lambda _cls: None)
    try:
        if isinstance(payload, RealtimeOrderRequest):
            rt_calc = client.orders.calculate_realtime(portfolio_id, payload)
            order = client.orders.place_realtime(portfolio_id, rt_calc.order_data)
        else:
            calc = client.orders.calculate(portfolio_id, payload)
            order = client.orders.place(portfolio_id, calc.order_data)
    except (SmartbrokerApiError, ValidationError) as exc:
        _logger.warning("%s: calculate/place failed: %s", model, exc)
        return
    registry.register(str(order.id))
    try:
        client.order_modifications.get_modification_properties(
            portfolio_id=portfolio_id,
            order_number=str(order.id),
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        _logger.warning("%s: modification-properties failed: %s", model, exc)


def _run_from_env(env: Optional[dict[str, str]] = None) -> None:
    """Entry point: read config from environment and run the capture driver."""
    if env is None:
        env = dict(os.environ)
        env_file = Path(__file__).parent.parent.parent / ".env.sandbox"
        if env_file.exists():
            _load_env_file(env_file, env)

    validate_env_vars(env)
    check_sand_guard(env.get("SB_SANDBOX_BASE_URL", ""))
    _capture_all(env)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    _run_from_env()
