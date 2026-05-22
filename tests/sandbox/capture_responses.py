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
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Callable, Literal, Mapping, Optional, Sequence, cast

from pydantic import ValidationError

from smartbroker_plus_sdk import Order, SmartbrokerClient
from smartbroker_plus_sdk._exceptions import NotFoundError
from smartbroker_plus_sdk.exceptions import (
    InvalidLimitStepError,
    SmartbrokerApiError,
    StopLimitTooLowError,
)
from smartbroker_plus_sdk.trading import RealtimeOrderRequest
from tests.sandbox._guards import SpotResolutionError, resolve_spot
from tests.sandbox._response_recorder import record_response
from tests.sandbox._response_redactor import load_redaction_config, redact
from tests.sandbox._sandbox_client import (
    build_mutating_client,
    install_two_factor_source,
)
from tests.sandbox.bootstrap_token import _load_env_file, check_sand_guard
from tests.sandbox.mutating._assets import APPLE_EQUITY, MERCEDES_BENZ_EDG
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry
from tests.sandbox.mutating._descriptors import (
    MarketDescriptor,
    OrderDescriptor,
    QuoteDescriptor,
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


Stage = Literal["resolve", "calculate", "place", "modify"]

_MOD_PROPS_OPTIONAL: frozenset[str] = frozenset({"quote"})


@dataclass(frozen=True)
class DescriptorFailure:
    """One descriptor's recorded failure within a capture run.

    Attributes:
        descriptor: Stable descriptor name (e.g. ``"limit_sell_basic"``).
        stage: Where the failure was observed —
            ``"resolve"``, ``"calculate"``, ``"place"``, or ``"modify"``.
        message_key: Vendor ``messageKey`` when the SDK exception
            carried one, else ``None``.
        detail: Human-readable detail (``str(exc)``).
        resolved_spot: The realtime spot returned by the discovery
            primitive on the failed attempt, or ``None`` when no spot
            was resolved (resolver-less descriptors, or a failure
            before the resolver was invoked).
        submitted_price: The price literal stamped onto the rejected
            order payload (``stop_limit`` for stop variants, ``limit``
            for plain LIMIT, ``trailing_stop`` for trailing distance,
            ``None`` for MARKET/QUOTE). Distinguishes a resolve-to-place
            race from a framework defect when paired with
            ``resolved_spot``.
    """

    descriptor: str
    stage: Stage
    message_key: Optional[str]
    detail: str
    resolved_spot: Optional[Decimal] = None
    submitted_price: Optional[Decimal] = None


@dataclass
class CaptureSession:
    """Per-run state shared across descriptors.

    The ``spot_cache`` memoises realtime spot prices discovered via
    ``tests.sandbox._guards.resolve_spot``, keyed by
    ``(isin, exchange)``. Bounded by the run, dropped on teardown — no
    TTL, no module-level global (PRD #320 D7).

    ``failures`` collects per-descriptor failures so the entry point
    can return a non-zero exit code without aborting the run.
    """

    spot_cache: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    failures: list[DescriptorFailure] = field(default_factory=list)

    def clear(self) -> None:
        """Drop all memoised state on session teardown."""
        self.spot_cache.clear()
        self.failures.clear()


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
        "quote",
        QuoteDescriptor(
            name="quote_basic",
            direction="BUY",
            units=1.0,
            asset=MERCEDES_BENZ_EDG,
        ),
    ),
]
# LIMIT / STOP_LOSS / STOP_LIMIT / OCO / TRAILING_STOP_LOSS descriptors
# are temporarily pruned (tracked in #335). What looked like a vendor
# defect — "order cancellation is broken, so a placed SELL's reservation
# never releases" — was the harness cancelling by order id instead of
# order number; #362 fixed that. The remaining blocker is sandbox state:
# the only EDG-listed equity confirmed to accept SELL calc (MBG) is
# reservation-stuck from that era, and other EDG-listed equities probed
# on 2026-05-19 return ValidationError "Order invalid" on SELL or fail
# QUOTE-realtime spot discovery. Restore these descriptors once a fresh
# mutating run (with the #362 fix) confirms the SELL flow drains, or
# once vendor admin clears the stuck MBG reservation. See decisions.md
# entry on D2 narrowing for the architectural context.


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
    fresh temp capture dir, then writes the redacted corpus. Per-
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
    session = CaptureSession()

    raw_dirs: dict[str, str] = {}
    try:
        _drive_descriptors(
            client,
            portfolio_id,
            _CAPTURE_DESCRIPTORS,
            registry,
            session,
            capture_dir_factory=lambda model: raw_dirs.setdefault(
                model,
                tempfile.mkdtemp(),
            ),
        )
    finally:
        _teardown_capture_run(session, registry, client, httpx_client)

    written, captured = _write_redacted_corpora(raw_dirs, corpus_root, config)

    if not written:
        print("Error: capture produced no corpus files.", file=sys.stderr)
        return 1

    for model, stems in captured.items():
        print(f"{model}: {', '.join(stems) or '(none)'}")

    total = len(_CAPTURE_DESCRIPTORS)
    ok = total - len(session.failures)
    _logger.info("capture: %d/%d descriptors ok", ok, total)
    return 1 if session.failures else 0


_CorporaSummary = tuple[list[Path], dict[str, list[str]]]


def _write_redacted_corpora(
    raw_dirs: Mapping[str, str],
    corpus_root: Path,
    config: Mapping[str, str],
) -> _CorporaSummary:
    """Fan out per-model raw dirs through :func:`write_redacted_corpus`."""
    written: list[Path] = []
    captured: dict[str, list[str]] = {}
    for model, raw_dir in raw_dirs.items():
        paths = write_redacted_corpus(Path(raw_dir), model, corpus_root, config)
        written.extend(paths)
        captured[model] = [path.stem for path in paths]
    return written, captured


def _make_spot_resolver(
    client: SmartbrokerClient,
    portfolio_id: str,
    session: CaptureSession,
) -> Callable[[str, str, Decimal], Decimal]:
    """Bind a session-scoped spot resolver to a sync client.

    The returned callable matches the ``SpotResolver`` shape consumed
    by descriptors. Each invocation either reads from
    ``session.spot_cache`` or drives a QUOTE-calc against the vendor
    via ``tests.sandbox._guards.resolve_spot``.

    Args:
        client: The recorder-hooked sync client.
        portfolio_id: Mutating-tier portfolio id passed to the QUOTE
            calculation.
        session: Per-run state that owns the ``spot_cache`` dict.

    Returns:
        A ``(isin, exchange, units) -> Decimal`` callable suitable for
        the descriptor ``spot_resolver`` kwarg.
    """

    def resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        return resolve_spot(
            client,
            isin=isin,
            exchange=exchange,
            units=units,
            portfolio_id=portfolio_id,
            cache=session.spot_cache,
        )

    return resolver


def _teardown_capture_run(
    session: CaptureSession,
    registry: CleanupRegistry,
    client: SmartbrokerClient,
    httpx_client: object,
) -> None:
    """Drop per-run state, cancel placed orders, and close the client.

    Bundles the three teardown steps so the ``finally`` block in
    :func:`_capture_all` stays short enough to satisfy WPS243.

    Args:
        session: Per-run state; ``spot_cache`` is dropped.
        registry: Cleanup registry whose registered orders are cancelled.
        client: The recorder-hooked sync client used by the cancellation.
        httpx_client: The owning ``httpx`` client to close.
    """
    session.clear()
    registry.cancel_all(client, _logger)
    closer = getattr(httpx_client, "close", None)
    if callable(closer):
        closer()


def _drive_descriptors(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptors: Sequence[tuple[str, OrderDescriptor]],
    registry: CleanupRegistry,
    session: CaptureSession,
    capture_dir_factory: Optional[Callable[[str], str]] = None,
) -> None:
    """Iterate descriptors via :func:`_drive_model`.

    A failing descriptor records onto ``session.failures`` and never
    aborts the loop — every entry is attempted (PRD #320 D5).

    When ``capture_dir_factory`` is supplied, it is invoked per
    descriptor to obtain a fresh raw-capture directory; the path is
    wired via ``SB_SANDBOX_CAPTURE_DIR`` for the duration of the drive
    and removed from the environment afterwards.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptors: ``(model, descriptor)`` pairs to drive.
        registry: Cleanup registry to register placed orders with.
        session: Per-run state; ``failures`` is mutated in place.
        capture_dir_factory: Optional ``model -> raw_dir`` callback.
    """
    for model, descriptor in descriptors:
        if capture_dir_factory is None:
            _drive_model(client, portfolio_id, descriptor, model, registry, session)
            continue
        raw_dir = capture_dir_factory(model)
        os.environ[_ENV_CAPTURE_DIR] = raw_dir
        try:
            _drive_model(client, portfolio_id, descriptor, model, registry, session)
        finally:
            os.environ.pop(_ENV_CAPTURE_DIR, None)


def _drive_model(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    model: str,
    registry: CleanupRegistry,
    session: CaptureSession,
) -> None:
    """Drive a single model through the order-flow chain.

    Stages: ``resolve`` (build payload, which may resolve realtime
    spot), ``calculate``, ``place``. Per-descriptor failures are
    appended to ``session.failures`` and logged at ``ERROR`` with the
    vendor ``messageKey`` when present (PRD #320).

    Bounded retry: if ``calculate`` or ``place`` raises
    :class:`~smartbroker_plus_sdk.exceptions.StopLimitTooLowError` or
    :class:`~smartbroker_plus_sdk.exceptions.InvalidLimitStepError`
    after a successful resolve, the dispatcher evicts the
    ``(isin, exchange)`` entry from ``session.spot_cache`` and
    re-issues the build+calc+place chain once. A second consecutive
    rejection aborts the descriptor and registers a failure.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptor: The order descriptor for this model.
        model: Order-model name, used in log lines.
        registry: Cleanup registry to register placed orders with.
        session: Per-run state, exposing ``spot_cache`` and
            ``failures``.
    """
    spot_resolver = _make_spot_resolver(client, portfolio_id, session)
    order, err = _try_descriptor(client, portfolio_id, descriptor, spot_resolver)
    if err is not None and _is_retriable(err):
        _evict_spot_cache(session, descriptor)
        order, err = _try_descriptor(client, portfolio_id, descriptor, spot_resolver)
    if err is not None:
        _record_failure(session, descriptor.name, err)
        return
    assert order is not None  # err is None ⇒ order is set  # noqa: S101
    order_obj = cast(Order, order)
    order_id = str(order_obj.id)
    order_number = str(order_obj.number)
    registry.register(order_id=order_id, order_number=order_number)
    try:
        client.order_modifications.get_modification_properties(
            portfolio_id=portfolio_id,
            order_id=order_id,
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        if model in _MOD_PROPS_OPTIONAL:
            _logger.debug(
                "%s: modification-properties unavailable (immutable model): %s",
                model,
                exc,
            )
        else:
            _record_failure(
                session,
                descriptor.name,
                _AttemptFailure(stage="modify", exc=exc),
            )
    _cancel_placed_order(client, portfolio_id, order_number, descriptor.name)


def _cancel_placed_order(
    client: SmartbrokerClient,
    portfolio_id: str,
    order_number: str,
    descriptor_name: str,
) -> None:
    """Cancel a freshly placed order so it does not block the next descriptor.

    Each placed SELL reserves the order's units on the sandbox account; if
    those reservations are not released between descriptors, subsequent
    SELL calcs reject with ``INSUFFICIENT_BALANCE`` even though the
    descriptor itself is well-formed. Inline cancellation runs after
    mod-props capture so the next descriptor sees a fresh balance. The
    registry's run-final ``cancel_all`` remains as a safety net, idempotent
    on 404.
    """
    try:
        client.orders.cancel(portfolio_id, order_number)
    except NotFoundError:
        _logger.debug(
            "%s: cancel %s already absent (404)", descriptor_name, order_number
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        _logger.warning(
            "%s: inline cancel of %s failed: %s",
            descriptor_name,
            order_number,
            exc,
        )


@dataclass(frozen=True)
class _AttemptFailure:
    """In-flight failure record carrying telemetry for the failure log.

    ``resolved_spot`` and ``submitted_price`` are captured per attempt
    so the bounded-retry path naturally reports the second attempt's
    values, not the rejected first attempt's.
    """

    stage: Stage
    exc: Exception
    resolved_spot: Optional[Decimal] = None
    submitted_price: Optional[Decimal] = None


_AttemptResult = tuple[Optional[object], Optional[_AttemptFailure]]


def _extract_submitted_price(payload: object) -> Optional[Decimal]:
    """Return the price literal stamped onto the rejected payload, if any.

    Precedence — ``stop_limit`` > ``limit`` > ``trailing_stop`` — picks
    the field a vendor STOPLIMIT_LOW / FALSELIMITSTEP rejection most
    likely refers to (stop-trigger for stop variants, limit for LIMIT,
    trailing distance as a last fallback). MARKET and QUOTE payloads
    carry none of these fields and return ``None``.
    """
    for attr in ("stop_limit", "limit", "trailing_stop"):
        value = getattr(payload, attr, None)
        if value is None:
            continue
        return Decimal(str(value))
    return None


def _try_descriptor(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    spot_resolver: Callable[[str, str, Decimal], Decimal],
) -> _AttemptResult:
    """Run one resolve→calculate→place attempt; classify failures by stage."""
    spot_box: list[Decimal] = []

    def _recording(isin: str, exchange: str, units: Decimal) -> Decimal:
        spot = spot_resolver(isin, exchange, units)
        spot_box.append(spot)
        return spot

    try:
        payload = descriptor.build_order_data(
            account_lookup=lambda _cls: None,
            spot_resolver=_recording,
        )
    except _RESOLVE_ERRORS as exc:
        return None, _AttemptFailure(
            stage="resolve",
            exc=exc,
            resolved_spot=spot_box[-1] if spot_box else None,
        )
    resolved_spot = spot_box[-1] if spot_box else None
    submitted_price = _extract_submitted_price(payload)
    if isinstance(payload, RealtimeOrderRequest):
        order, raw_err = _calc_place_realtime(client, portfolio_id, payload)
    else:
        order, raw_err = _calc_place_basic(client, portfolio_id, payload)
    if raw_err is None:
        return order, None
    stage, raw_exc = raw_err
    return None, _AttemptFailure(
        stage=stage,
        exc=raw_exc,
        resolved_spot=resolved_spot,
        submitted_price=submitted_price,
    )


_RawAttemptResult = tuple[Optional[object], Optional[tuple[Stage, Exception]]]


def _calc_place_basic(
    client: SmartbrokerClient,
    portfolio_id: str,
    payload: object,
) -> _RawAttemptResult:
    """Drive the basic ``calculate`` → ``place`` chain."""
    try:
        calc = client.orders.calculate(portfolio_id, payload)  # type: ignore[arg-type]
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("calculate", exc)
    try:
        order = client.orders.place(portfolio_id, calc.order_data)
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("place", exc)
    return order, None


def _calc_place_realtime(
    client: SmartbrokerClient,
    portfolio_id: str,
    payload: RealtimeOrderRequest,
) -> _RawAttemptResult:
    """Drive the realtime ``calculate_realtime`` → ``place_realtime`` chain."""
    try:
        rt_calc = client.orders.calculate_realtime(portfolio_id, payload)
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("calculate", exc)
    try:
        order = client.orders.place_realtime(portfolio_id, rt_calc.order_data)
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("place", exc)
    return order, None


_RESOLVE_ERRORS: tuple[type[Exception], ...] = (
    SmartbrokerApiError,
    ValidationError,
    ValueError,
    SpotResolutionError,
)


def _is_retriable(failure: _AttemptFailure) -> bool:
    """Return True iff this failure triggers the bounded retry path."""
    return failure.stage in ("calculate", "place") and isinstance(
        failure.exc,
        (StopLimitTooLowError, InvalidLimitStepError),
    )


def _evict_spot_cache(session: CaptureSession, descriptor: OrderDescriptor) -> None:
    """Drop the ``(isin, exchange)`` entry from the session cache.

    Used by the retry path so the next ``build_order_data`` call
    re-resolves the spot via the vendor rather than reusing the
    rejected price.
    """
    asset = getattr(descriptor, "asset", None)
    if asset is None:
        return
    session.spot_cache.pop((asset.isin, asset.exchange), None)


def _record_failure(
    session: CaptureSession,
    descriptor_name: str,
    attempt: _AttemptFailure,
) -> None:
    """Append a :class:`DescriptorFailure` and emit the ERROR log line.

    The log line carries the resolved spot and the submitted price
    literal when either is available, so a resolve-to-place race is
    distinguishable from a framework defect from the log alone
    (PRD #320 US5).
    """
    exc = attempt.exc
    stage = attempt.stage
    message_key: Optional[str] = None
    problem_detail = getattr(exc, "problem_detail", None)
    if problem_detail is not None:
        message_key = getattr(problem_detail, "message_key", None)
    failure = DescriptorFailure(
        descriptor=descriptor_name,
        stage=stage,
        message_key=message_key,
        detail=str(exc),
        resolved_spot=attempt.resolved_spot,
        submitted_price=attempt.submitted_price,
    )
    session.failures.append(failure)
    key_or_exc = message_key or type(exc).__name__
    if attempt.resolved_spot is None and attempt.submitted_price is None:
        _logger.error("%s: %s: %s: %s", descriptor_name, stage, key_or_exc, exc)
        return
    _logger.error(
        "%s: %s: %s: %s | spot=%s price=%s",
        descriptor_name,
        stage,
        key_or_exc,
        exc,
        _fmt_optional_decimal(attempt.resolved_spot),
        _fmt_optional_decimal(attempt.submitted_price),
    )


def _fmt_optional_decimal(value: Optional[Decimal]) -> str:
    """Render ``Decimal`` or ``-`` for the failure log line."""
    return "-" if value is None else str(value)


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
            _load_env_file(env_file, env)

    validate_env_vars(env)
    try:
        check_sand_guard(env.get("SB_SANDBOX_BASE_URL", ""))
    except SystemExit as exc:
        code = exc.code
        if isinstance(code, str):
            print(code, file=sys.stderr)
            sys.exit(2)
        raise
    return _capture_all(env)


if __name__ == "__main__":
    logging.basicConfig(  # basicconfig-allow: standalone script entrypoint
        level=logging.INFO, format="%(message)s"
    )
    sys.exit(_run_from_env())
