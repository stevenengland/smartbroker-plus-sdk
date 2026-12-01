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

import json
import logging
import os
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Callable, Literal, Mapping, Optional, Sequence, cast

from pydantic import ValidationError

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import NotFoundError
from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderListFilters,
    OrderStateScope,
)
from smartbroker_plus_sdk import trading
from smartbroker_plus_sdk.exceptions import (
    InvalidLimitStepError,
    SmartbrokerApiError,
    StopLimitTooLowError,
)
from ._capture_manifest import (
    CAPTURE_DESCRIPTORS,
    CaptureEntry,
    run_stamped_descriptors,
)
from ._guards import SpotResolutionError, resolve_spot
from ._response_recorder import record_response
from ._response_redactor import load_redaction_config, redact
from ._url_redactor import CompiledTemplate, load_url_templates, redact_urls
from ._sandbox_client import build_mutating_client
from ._stop_request import StopRequest
from .mutating._bracketing import RestingSellDescriptor, bracket_resting_sell
from tools.env_file import read_env_file
from tools.sandbox_target import is_sandbox_url
from .mutating._round_trip import submit_with_retry
from .mutating._cleanup_registry import CleanupRegistry
from .mutating._descriptors import MarketDescriptor, OrderDescriptor, QuoteDescriptor

_REQUIRED_ENV_VARS = (
    "SB_SANDBOX_BASE_URL",
    "SB_SANDBOX_CLIENT_ID",
    "SB_SANDBOX_CLIENT_SECRET",
    "SB_SANDBOX_MUTATING_PORTFOLIO_ID",
)

_ENV_CAPTURE_DIR = "SB_SANDBOX_CAPTURE_DIR"
# Raw responses are unredacted: they live in a private temporary directory
# that is removed when the capture ends. The prefix makes one left behind
# by a killed run recognisable.
_RAW_DIR_PREFIX = "sandbox-capture-raw-"
_RAW_DIR_MODE = 0o700

_ENDPOINT_STEM_MARKERS: tuple[tuple[str, str], ...] = (
    ("orders_calculate_basic", "POST_calculate"),
    ("orders_calculate_realtime", "POST_calculate"),
    ("orders_create_basic", "POST_place"),
    ("orders_create_realtime", "POST_place"),
    ("modification-properties", "GET_modification-properties"),
    ("modification-history", "GET_modification-history"),
    ("calculate-modification", "POST_calculate_modification"),
    ("_modify.json", "POST_modify"),
)

_logger = logging.getLogger("sandbox.capture")


Stage = Literal[
    "resolve",
    "calculate",
    "place",
    "modify",
    "settle",
    "buy",
    "cancel",
    "closing-sell",
]

# A capture-manifest entry: ``(model bucket, direction, descriptor)``.
_CaptureEntry = CaptureEntry
# ``(model, direction) -> raw-capture directory`` callback.
_CaptureDirFactory = Callable[[tuple[str, str]], str]

# Filling models (MARKET, QUOTE) settle synchronously on the sandbox;
# the harness polls a placed order until terminal before moving on.
_SETTLE_TERMINAL_STATES: frozenset[str] = frozenset({"EXECUTED", "CANCELLED"})
_SETTLE_MAX_POLLS = 10
_SETTLE_INTERVAL_S = 2.0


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
        """Drop the memoised spot cache on session teardown.

        ``failures`` is deliberately *not* cleared: the entry point reads
        it after teardown to compute the run's exit code, so wiping it
        here would mask every descriptor failure.
        """
        self.spot_cache.clear()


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


def _classify_endpoint(raw_filename: str) -> Optional[str]:
    """Map a recorder filename to a clean ``<METHOD>_<endpoint>`` stem.

    Recorder filenames look like
    ``POST_b2b_api_v1_portfolios_<id>_orders_calculate_basic.json``. Only
    the three order-flow endpoints belong in the corpus; everything else
    (portfolio listings and other surfaces) is skipped. Token and logout
    responses never reach the raw directory: the recorder does not write
    them.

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
    direction: str,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> list[Path]:
    """Write redacted order-flow responses from ``raw_dir`` into the corpus.

    Each ``*.json`` file in ``raw_dir`` is classified; order-flow files
    are parsed, run through field redaction then URL redaction, and
    written to ``corpus_root / model / direction / <stem>.json``.
    Non-order-flow files are skipped.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        model: Order-model corpus directory name (e.g. ``"market"``).
        direction: Order-direction sub-path (``"buy"`` or ``"sell"``).
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates from
            :func:`tests.sandbox._url_redactor.load_url_templates`. Pass
            an explicit empty sequence to skip URL redaction.

    Returns:
        The list of corpus file paths written, in directory-listing order.
    """
    written: list[Path] = []
    model_dir = corpus_root / model / direction
    for raw_file in sorted(raw_dir.glob("*.json")):
        stem = _classify_endpoint(raw_file.name)
        if stem is None:
            continue
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        redacted = redact_urls(redact(payload, config), url_templates)
        model_dir.mkdir(parents=True, exist_ok=True)
        dest = model_dir / f"{stem}.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        written.append(dest)
    return written


# Surface-family top-level corpus directory for the V2 order-list captures
# (PRD #480 D3 — non-order-model surfaces are laid out as their own family
# directory, by analogy with the ``<model>/<direction>/`` order-flow rule).
_ORDERS_V2_FAMILY = "orders_v2"

# Recorder-filename marker for the V2 portfolio-scoped order-list GET. The
# recorder keys files by ``{METHOD}_{path}.json``; the V2 list path is
# ``/b2b/api/v2/portfolios/{id}/orders/{scope}`` so its raw filename contains
# ``b2b_api_v2_portfolios`` and ends in ``_orders_{scope}.json``.
_V2_LIST_PATH_MARKER = "b2b_api_v2_portfolios"

# Surface-family top-level corpus directory for the turbo-certificate
# tradeability capture (PRD #480 — non-order-model surfaces laid out as
# their own family directory). The turbo sub-segment plays the
# ``<direction>`` role by analogy with the order-flow rule.
_TRADEABILITY_FAMILY = "tradeability"
_TRADEABILITY_TURBO_SEGMENT = "turbo"

# Recorder-filename marker for the V2 portfolio-scoped tradeability GET. The
# path is ``/b2b/api/v2/portfolios/{id}/tradeability/{isin}`` so its raw
# filename contains both ``b2b_api_v2_portfolios`` and ``tradeability``.
_TRADEABILITY_PATH_MARKER = "tradeability"

# Vendor turbo-certificate example ISIN (b2b_api_doc Change Notes). It is the
# only turbo-cert that resolves on the sandbox; the unqualified test account
# is FTG-blocked, so ``isTurboCertificate`` is observable but
# ``TURBOCERTIFICATE_NOT_ALLOWED`` is a documented Known Absence.
_TURBO_CERT_ISIN = "DE000GQ749P5"

# Surface-family top-level corpus directory for captured RFC 9457 error
# bodies (PRD #480 — error bodies get their own ``errors/`` family so they
# never collide with a model's success ``POST_calculate.json``). The
# ``<messageKey>`` plays the per-surface filename role.
_ERRORS_FAMILY = "errors"


def _error_message_key(payload: object) -> Optional[str]:
    """Return the vendor ``messageKey`` from an RFC 9457 body, else ``None``.

    The recorder writes every response body verbatim, including error
    bodies (observed reality). An RFC 9457 problem detail carries the
    vendor-specific key at ``properties.messageKey``.

    Args:
        payload: A parsed recorder response body.

    Returns:
        The ``messageKey`` string when the body is a problem detail that
        carries one, else ``None`` (a success body or any other shape).
    """
    if not isinstance(payload, dict):
        return None
    properties = payload.get("properties")
    if not isinstance(properties, dict):
        return None
    message_key = properties.get("messageKey")
    return message_key if isinstance(message_key, str) else None


def write_error_corpus(
    raw_dir: Path,
    message_key: str,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> Optional[Path]:
    """Redact the captured error body for ``message_key`` and write it.

    Scans ``raw_dir`` for a recorder response whose RFC 9457
    ``properties.messageKey`` equals ``message_key`` — matching on the
    body, not the filename, so any endpoint that surfaced the error
    qualifies. The first match is run through field redaction then URL
    redaction (notably scrubbing the ``instance`` URL) and written to
    ``corpus_root / errors / <message_key>.json``. Non-matching files
    (success bodies) are skipped; the recorder never writes token or
    logout responses into ``raw_dir``.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        message_key: Vendor ``messageKey`` to capture (e.g.
            ``"MININVAMOUNT_EXCEEDS_BP"``).
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates; pass an empty sequence to
            skip URL redaction.

    Returns:
        The corpus file path written, or ``None`` when ``raw_dir`` held no
        error body carrying ``message_key``.
    """
    dest_dir = corpus_root / _ERRORS_FAMILY
    for raw_file in sorted(raw_dir.glob("*.json")):
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        if _error_message_key(payload) != message_key:
            continue
        redacted = redact_urls(redact(payload, config), url_templates)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{message_key}.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        return dest
    return None


def _is_v2_list_file(raw_filename: str, scope: str) -> bool:
    """Return True when ``raw_filename`` is the V2 list GET for ``scope``.

    Args:
        raw_filename: Recorder-produced filename.
        scope: The order-state scope segment (``open``/``executed``/``all``).

    Returns:
        True when the file is the V2 portfolio-scoped list response for
        the given scope, else False.
    """
    return (
        raw_filename.startswith("GET_")
        and _V2_LIST_PATH_MARKER in raw_filename
        and raw_filename.endswith(f"_orders_{scope}.json")
    )


def write_readonly_v2_list_corpus(
    raw_dir: Path,
    scope: str,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> Optional[Path]:
    """Redact the captured V2 list response and write it into the corpus.

    The single V2-list GET response in ``raw_dir`` is parsed, run through
    field redaction then URL redaction, and written to
    ``corpus_root / orders_v2 / <scope> / GET_orders_<scope>.json``.
    Non-matching files (other surfaces) are skipped.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        scope: The order-state scope segment (``open``/``executed``/``all``).
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates; pass an empty sequence to
            skip URL redaction.

    Returns:
        The corpus file path written, or ``None`` when ``raw_dir`` held no
        V2-list response for ``scope``.
    """
    dest_dir = corpus_root / _ORDERS_V2_FAMILY / scope
    for raw_file in sorted(raw_dir.glob("*.json")):
        if not _is_v2_list_file(raw_file.name, scope):
            continue
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        redacted = redact_urls(redact(payload, config), url_templates)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"GET_orders_{scope}.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        return dest
    return None


def _is_tradeability_file(raw_filename: str) -> bool:
    """Return True when ``raw_filename`` is the V2 tradeability-check GET.

    Args:
        raw_filename: Recorder-produced filename.

    Returns:
        True when the file is a V2 portfolio-scoped tradeability response,
        else False (other surfaces are skipped).
    """
    return (
        raw_filename.startswith("GET_")
        and _V2_LIST_PATH_MARKER in raw_filename
        and _TRADEABILITY_PATH_MARKER in raw_filename
    )


def write_readonly_tradeability_turbo_corpus(
    raw_dir: Path,
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> Optional[Path]:
    """Redact the captured turbo tradeability response and write it to the corpus.

    The single tradeability-check GET response in ``raw_dir`` is parsed, run
    through field redaction then URL redaction, and written to
    ``corpus_root / tradeability / turbo / GET_tradeability_check.json``.
    Non-matching files (other surfaces) are skipped.

    Args:
        raw_dir: Directory of recorder-produced raw response files.
        corpus_root: Root of the captured-responses corpus tree.
        config: Field-to-placeholder redaction mapping.
        url_templates: Compiled URL templates; pass an empty sequence to
            skip URL redaction.

    Returns:
        The corpus file path written, or ``None`` when ``raw_dir`` held no
        tradeability response.
    """
    dest_dir = corpus_root / _TRADEABILITY_FAMILY / _TRADEABILITY_TURBO_SEGMENT
    for raw_file in sorted(raw_dir.glob("*.json")):
        if not _is_tradeability_file(raw_file.name):
            continue
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        redacted = redact_urls(redact(payload, config), url_templates)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / "GET_tradeability_check.json"
        rendered = json.dumps(redacted, indent=2, sort_keys=True)
        dest.write_text(f"{rendered}\n", encoding="utf-8")
        return dest
    return None


def _close_httpx_client(httpx_client: object) -> None:
    """Close an httpx client if it exposes a callable ``close``."""
    closer = getattr(httpx_client, "close", None)
    if callable(closer):
        closer()


def _corpus_writing_context(
    config_path: Path,
    repo_root: Path,
) -> tuple[Path, dict[str, str], list[CompiledTemplate]]:
    """Resolve the corpus root, redaction config and URL templates.

    Shared by the mutating driver and the readonly-capture seam so both
    write through the same redaction contract.

    Args:
        config_path: Path to ``_redaction.toml``.
        repo_root: Repository root used to resolve URL-spec files.

    Returns:
        ``(corpus_root, config, url_templates)``.
    """
    corpus_root = repo_root / "docs" / "api_official" / "captured_responses"
    config = load_redaction_config(config_path)
    url_templates = load_url_templates(_load_url_spec_files(config_path, repo_root))
    return corpus_root, config, url_templates


def _capture_raw(
    env: Mapping[str, str],
    drive: Callable[[SmartbrokerClient], None],
    write: Callable[[Path], Optional[Path]],
) -> Optional[Path]:
    """Record one readonly surface into a raw directory that never outlives it.

    The directory exists before the client is built, so a failure to make
    it leaves no client open. ``SB_SANDBOX_CAPTURE_DIR`` is set inside the
    ``try`` whose ``finally`` unsets it, and the corpus is written before
    the directory is removed, on return or on any exception.

    Args:
        env: Resolved environment mapping.
        drive: Issues the surface's SDK call through the recorder-hooked
            client.
        write: Redacts the raw directory into the corpus.

    Returns:
        The corpus file ``write`` produced, or ``None``.
    """
    with tempfile.TemporaryDirectory(prefix=_RAW_DIR_PREFIX) as raw_dir:
        client, httpx_client = build_mutating_client(
            env=dict(env),
            event_hooks={"response": [record_response]},
        )
        try:
            os.environ[_ENV_CAPTURE_DIR] = raw_dir
            drive(client)
        finally:
            os.environ.pop(_ENV_CAPTURE_DIR, None)
            _close_httpx_client(httpx_client)
        return write(Path(raw_dir))


def capture_readonly_v2_list(
    env: Mapping[str, str],
    *,
    scope: OrderStateScope = OrderStateScope.OPEN,
) -> Optional[Path]:
    """Drive the readonly V2 portfolio-scoped order list and write its fixture.

    Establishes the operator's readonly-capture seam: builds an
    authenticated client with the response recorder attached, issues a
    single ``GET /b2b/api/v2/portfolios/{id}/orders/{scope}`` with
    ``include_partial_executions=True`` and no account scope, then redacts
    and writes the response under the ``orders_v2/<scope>/`` corpus family.

    The readonly portfolio is taken from ``SB_SANDBOX_PORTFOLIO_ID`` when
    set, else ``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` (sharing the value is a
    valid configuration).

    Args:
        env: Resolved environment mapping.
        scope: Order-state scope to fetch; defaults to ``OPEN``.

    Returns:
        The corpus file path written, or ``None`` when the GET produced no
        recordable response.
    """
    portfolio_id = env.get("SB_SANDBOX_PORTFOLIO_ID") or env.get(
        "SB_SANDBOX_MUTATING_PORTFOLIO_ID", ""
    )
    config_path = Path(__file__).parent / "_redaction.toml"
    repo_root = Path(__file__).parent.parent.parent
    corpus_root, config, url_templates = _corpus_writing_context(config_path, repo_root)

    def _drive(client: SmartbrokerClient) -> None:
        client.orders.list(
            portfolio_id,
            scope=scope,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            include_partial_executions=True,
        )

    return _capture_raw(
        env,
        _drive,
        lambda raw_dir: write_readonly_v2_list_corpus(
            raw_dir,
            scope.value,
            corpus_root,
            config,
            url_templates,
        ),
    )


def capture_readonly_tradeability_turbo(
    env: Mapping[str, str],
    *,
    isin: str = _TURBO_CERT_ISIN,
) -> Optional[Path]:
    """Drive the readonly turbo-certificate tradeability check and write its fixture.

    Builds an authenticated client with the response recorder attached,
    issues a single ``GET /b2b/api/v2/portfolios/{id}/tradeability/{isin}``
    for a turbo-certificate ISIN, then redacts and writes the response under
    the ``tradeability/turbo/`` corpus family.

    The readonly portfolio is taken from ``SB_SANDBOX_PORTFOLIO_ID`` when
    set, else ``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` (sharing the value is a
    valid configuration).

    Args:
        env: Resolved environment mapping.
        isin: Turbo-certificate ISIN to check; defaults to the vendor
            example that resolves on the sandbox.

    Returns:
        The corpus file path written, or ``None`` when the GET produced no
        recordable response.
    """
    portfolio_id = env.get("SB_SANDBOX_PORTFOLIO_ID") or env.get(
        "SB_SANDBOX_MUTATING_PORTFOLIO_ID", ""
    )
    config_path = Path(__file__).parent / "_redaction.toml"
    repo_root = Path(__file__).parent.parent.parent
    corpus_root, config, url_templates = _corpus_writing_context(config_path, repo_root)

    def _drive(client: SmartbrokerClient) -> None:
        client.tradeability.check_tradeability(portfolio_id, isin)

    return _capture_raw(
        env,
        _drive,
        lambda raw_dir: write_readonly_tradeability_turbo_corpus(
            raw_dir,
            corpus_root,
            config,
            url_templates,
        ),
    )


# Default asset for the MININVAMOUNT_EXCEEDS_BP provocation. The error needs
# an asset whose minimum investment amount exceeds the test account's buying
# power; the vendor example equity is a placeholder — on the current sandbox
# account (buying power far above any resolvable asset minimum) it does not
# provoke the error, which is why the surface is a documented Known Absence
# (see the corpus README). A credentialed run against a low-buying-power
# account, or a high-minimum asset, captures the real body through this seam.
_MININVAMOUNT_ISIN = "DE0007100000"
_MININVAMOUNT_EXCHANGE = "GETTEX"
_MININVAMOUNT_MESSAGE_KEY = "MININVAMOUNT_EXCEEDS_BP"


def capture_error_mininvamount(
    env: Mapping[str, str],
    *,
    isin: str = _MININVAMOUNT_ISIN,
    exchange: str = _MININVAMOUNT_EXCHANGE,
) -> Optional[Path]:
    """Provoke and capture the ``MININVAMOUNT_EXCEEDS_BP`` error body.

    Issues a single ``calculate`` on the no-placement path for an
    asset whose minimum investment amount is expected to exceed the test
    account's buying power. When the vendor rejects the request, the
    recorder has already written the RFC 9457 error body verbatim
    (observed reality); the typed exception raised by the SDK is swallowed
    so the run continues, and the body is redacted and written under the
    ``errors/`` corpus family. When ``calculate`` succeeds (the asset
    minimum does not exceed buying power), nothing is captured and the
    surface stays a documented Known Absence.

    The portfolio is taken from ``SB_SANDBOX_PORTFOLIO_ID`` when set, else
    ``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` (sharing the value is a valid
    configuration).

    Args:
        env: Resolved environment mapping.
        isin: Instrument ISIN to calculate; defaults to the placeholder
            equity that does not provoke on the current account.
        exchange: Exchange short code for the calculate request.

    Returns:
        The corpus file path written, or ``None`` when no error body
        carrying ``MININVAMOUNT_EXCEEDS_BP`` was produced.
    """
    portfolio_id = env.get("SB_SANDBOX_PORTFOLIO_ID") or env.get(
        "SB_SANDBOX_MUTATING_PORTFOLIO_ID", ""
    )
    config_path = Path(__file__).parent / "_redaction.toml"
    repo_root = Path(__file__).parent.parent.parent
    corpus_root, config, url_templates = _corpus_writing_context(config_path, repo_root)

    def _drive(client: SmartbrokerClient) -> None:
        try:
            client.orders.calculate(
                portfolio_id,
                trading.OrderRequest(
                    direction=trading.OrderDirection.BUY,
                    isin=isin,
                    exchange=exchange,
                    model=trading.OrderModel.MARKET,
                    units=1.0,
                    validity_type=trading.ValidityType.GOOD_FOR_THE_DAY,
                ),
            )
        except SmartbrokerApiError as exc:
            # Expected when provocation succeeds: the recorder already wrote the
            # error body. The typed exception is the SDK surfacing it; log and
            # continue so the capture run is not aborted.
            _logger.debug("mininvamount calculate rejected: %s", exc)

    return _capture_raw(
        env,
        _drive,
        lambda raw_dir: write_error_corpus(
            raw_dir,
            _MININVAMOUNT_MESSAGE_KEY,
            corpus_root,
            config,
            url_templates,
        ),
    )


# STOP_MARKET calculate is captured on the readonly, no-placement
# path: a BUY STOP_MARKET on the standard sandbox equity, carrying the stop
# price in ``stop_limit`` (the wire ``stopLimit``). BUY (not the resting-SELL
# bracket the other stop models use) because a SELL needs an existing holding;
# the BUY calculate returns a clean ``orderData`` without one, mirroring how
# ``market/buy`` and ``limit/buy`` are captured. The stop price sits well above
# the spot so the vendor accepts it as a valid buy-stop trigger at calculate
# time.
_STOP_MARKET_ISIN = "DE0007100000"
_STOP_MARKET_EXCHANGE = "GETTEX"
_STOP_MARKET_STOP_LIMIT = 200.0


def capture_readonly_stop_market_calculate(
    env: Mapping[str, str],
    *,
    isin: str = _STOP_MARKET_ISIN,
    exchange: str = _STOP_MARKET_EXCHANGE,
) -> Optional[Path]:
    """Drive a readonly STOP_MARKET calculate and write its fixture.

    Builds an authenticated client with the response recorder attached,
    issues a single ``POST /b2b/api/v1/portfolios/{id}/orders/calculate/basic``
    for a BUY STOP_MARKET order carrying a stop price, then redacts and writes
    the response under the ``stop_market/buy/`` corpus family.

    The readonly portfolio is taken from ``SB_SANDBOX_PORTFOLIO_ID`` when set,
    else ``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` (sharing the value is a valid
    configuration).

    Args:
        env: Resolved environment mapping.
        isin: Instrument ISIN to calculate; defaults to the standard
            sandbox equity.
        exchange: Exchange short code for the calculate request.

    Returns:
        The corpus file path written, or ``None`` when the calculate
        produced no recordable response.
    """
    portfolio_id = env.get("SB_SANDBOX_PORTFOLIO_ID") or env.get(
        "SB_SANDBOX_MUTATING_PORTFOLIO_ID", ""
    )
    config_path = Path(__file__).parent / "_redaction.toml"
    repo_root = Path(__file__).parent.parent.parent
    corpus_root, config, url_templates = _corpus_writing_context(config_path, repo_root)

    def _drive(client: SmartbrokerClient) -> None:
        try:
            client.orders.calculate(
                portfolio_id,
                trading.OrderRequest(
                    direction=trading.OrderDirection.BUY,
                    isin=isin,
                    exchange=exchange,
                    model=trading.OrderModel.STOP_MARKET,
                    units=1.0,
                    stop_limit=_STOP_MARKET_STOP_LIMIT,
                    validity_type=trading.ValidityType.GOOD_FOR_THE_DAY,
                ),
            )
        except SmartbrokerApiError as exc:
            _logger.debug("stop_market calculate rejected: %s", exc)

    def _write(raw_dir: Path) -> Optional[Path]:
        written = write_redacted_corpus(
            raw_dir,
            "stop_market",
            "buy",
            corpus_root,
            config,
            url_templates,
        )
        return written[0] if written else None

    return _capture_raw(env, _drive, _write)


_ReadonlySurface = Callable[[], Optional[Path]]


def _capture_readonly_surfaces(env: dict[str, str]) -> list[Path]:
    """Drive every readonly capture surface; collect the corpus paths written.

    The readonly seam runs ahead of the mutating drive in
    :func:`_capture_all`: it is cheap, places no orders, and seeds the
    ``orders_v2/`` family that the mutating run never touches. A surface
    that produces no response (empty ``raw_dir``) contributes nothing. A
    SIGTERM or SIGHUP stops the run before the next surface.

    Args:
        env: Resolved environment mapping.

    Returns:
        The corpus file paths written by the readonly surfaces.
    """
    surfaces: list[_ReadonlySurface] = [
        lambda: capture_readonly_v2_list(env, scope=OrderStateScope.EXECUTED),
        lambda: capture_readonly_tradeability_turbo(env),
        lambda: capture_readonly_stop_market_calculate(env),
        lambda: capture_error_mininvamount(env),
    ]
    written: list[Path] = []
    for capture in surfaces:
        _STOP_REQUEST.raise_if_requested()
        path = capture()
        if path is not None:
            written.append(path)
    return written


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
    corpus_root, config, url_templates = _corpus_writing_context(config_path, repo_root)

    readonly_written = _capture_readonly_surfaces(env)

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
            _drive_descriptors(
                client,
                portfolio_id,
                run_stamped_descriptors(env),
                registry,
                session,
                capture_dir_factory=_raw_dir_for,
            )
        finally:
            _teardown_capture_run(session, registry, client, httpx_client)

        written, captured = _write_redacted_corpora(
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


_CorporaSummary = tuple[list[Path], dict[str, list[str]]]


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


def _write_redacted_corpora(
    raw_dirs: Mapping[tuple[str, str], str],
    corpus_root: Path,
    config: Mapping[str, str],
    url_templates: Sequence[CompiledTemplate],
) -> _CorporaSummary:
    """Fan out per-``(model, direction)`` raw dirs through the corpus writer."""
    written: list[Path] = []
    captured: dict[str, list[str]] = {}
    for (model, direction), raw_dir in raw_dirs.items():
        paths = write_redacted_corpus(
            Path(raw_dir),
            model,
            direction,
            corpus_root,
            config,
            url_templates,
        )
        written.extend(paths)
        captured[f"{model}/{direction}"] = [path.stem for path in paths]
    return written, captured


def _load_url_spec_files(config_path: Path, repo_root: Path) -> list[Path]:
    """Resolve the repo-relative ``[url_redaction]`` spec files to absolute paths.

    The table classifies its specs explicitly: ``required_spec_files``
    are load-bearing for the corpus contract and fail closed when
    absent, while ``optional_spec_files`` cover an API being retired by
    the vendor and are skipped with a warning naming the missing file.

    The spec files are vendor material that is not distributed with this
    repository, so an absent required one is an un-hydrated checkout
    rather than a broken config and is reported as such.

    Args:
        config_path: Path to ``_redaction.toml``.
        repo_root: Repository root the entries are resolved against.

    Returns:
        Absolute paths of every spec file that is present, required
        specs first, in declaration order.

    Raises:
        ValueError: When the ``[url_redaction]`` table or its
            ``required_spec_files`` list is missing or malformed. URL
            redaction is load-bearing for the corpus contract, so
            silent degradation via a missing table is rejected at
            config load.
        FileNotFoundError: When a required spec file does not exist. The
            message names the missing path, the environment variable and
            the hydration script.
    """
    table = _read_url_redaction_table(config_path)
    required = _spec_entries(config_path, table, "required_spec_files")
    optional = _spec_entries(config_path, table, "optional_spec_files", default=[])
    resolved = [repo_root / entry for entry in required]
    for spec_file in resolved:
        if not spec_file.exists():
            raise FileNotFoundError(_absent_spec_message(spec_file))
    for entry in optional:
        spec_file = repo_root / entry
        if spec_file.exists():
            resolved.append(spec_file)
        else:
            _logger.warning("%s", _skipped_optional_spec_message(spec_file))
    return resolved


def _read_url_redaction_table(config_path: Path) -> dict[str, object]:
    """Read the ``[url_redaction]`` table, rejecting a config without one."""
    with open(config_path, "rb") as fh:
        data = tomllib.load(fh)
    table = data.get("url_redaction")
    if not isinstance(table, dict):
        raise ValueError(f"{config_path}: missing required [url_redaction] table")
    return table


def _spec_entries(
    config_path: Path,
    table: Mapping[str, object],
    key: str,
    *,
    default: Optional[list[str]] = None,
) -> list[str]:
    """Read one spec-file list from the table, or ``default`` when absent."""
    entries = table.get(key, default)
    if not isinstance(entries, list):
        raise ValueError(
            f"{config_path}: [url_redaction].{key} must be a list of paths"
        )
    return entries


def _skipped_optional_spec_message(spec_file: Path) -> str:
    """Build the notice for an optional vendor swagger spec that is absent."""
    return (
        f"optional vendor swagger spec not found, skipping: {spec_file}\n"
        "URL redaction continues with the specs that are present."
    )


def _absent_spec_message(spec_file: Path) -> str:
    """Build the actionable message for a missing vendor swagger spec."""
    return (
        f"vendor swagger spec not found: {spec_file}\n"
        "The vendor API documentation is not distributed with this "
        "repository. Hydrate it first:\n"
        "  SB_VENDOR_DOCS_REMOTE=<remote> ./tools/hydrate_vendor_docs.sh"
    )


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
        # Spot resolution issues a QUOTE realtime calc. Suppress
        # recording for its duration: the recorder classifies that calc
        # under the same ``POST_calculate`` stem as the descriptor's own
        # calc, so leaving it on would clobber the descriptor's corpus.
        saved_capture_dir = os.environ.pop(_ENV_CAPTURE_DIR, None)
        try:
            return resolve_spot(
                client,
                isin=isin,
                exchange=exchange,
                units=units,
                portfolio_id=portfolio_id,
                cache=session.spot_cache,
            )
        finally:
            if saved_capture_dir is not None:
                os.environ[_ENV_CAPTURE_DIR] = saved_capture_dir

    return resolver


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
    _close_httpx_client(httpx_client)


def _drive_descriptors(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptors: Sequence[_CaptureEntry],
    registry: CleanupRegistry,
    session: CaptureSession,
    capture_dir_factory: Optional[_CaptureDirFactory] = None,
) -> None:
    """Iterate descriptors via :func:`_drive_model`.

    A failing descriptor records onto ``session.failures`` and never
    aborts the loop — every entry is attempted (PRD #320 D5). A SIGTERM or
    SIGHUP stops the loop before the next descriptor, except before the
    SELL that closes a filling BUY.

    When ``capture_dir_factory`` is supplied, it is invoked per
    descriptor with the ``(model, direction)`` key to obtain a fresh
    raw-capture directory; the path is wired via
    ``SB_SANDBOX_CAPTURE_DIR`` for the duration of the drive and removed
    from the environment afterwards.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptors: ``(model, direction, descriptor)`` triples to drive.
        registry: Cleanup registry to register placed orders with.
        session: Per-run state; ``failures`` is mutated in place.
        capture_dir_factory: Optional ``(model, direction) -> raw_dir``
            callback.
    """
    for model, direction, descriptor in descriptors:
        if not _closes_a_fill(descriptor):
            _STOP_REQUEST.raise_if_requested()
        if capture_dir_factory is None:
            _dispatch_descriptor(
                client, portfolio_id, descriptor, model, registry, session
            )
            continue
        raw_dir = capture_dir_factory((model, direction))
        try:
            os.environ[_ENV_CAPTURE_DIR] = raw_dir
            _dispatch_descriptor(
                client, portfolio_id, descriptor, model, registry, session
            )
        finally:
            os.environ.pop(_ENV_CAPTURE_DIR, None)


def _closes_a_fill(descriptor: OrderDescriptor) -> bool:
    """Return ``True`` for the SELL that flattens the preceding filling BUY.

    The run must not stop between the two: the BUY's inventory is
    registered with no cleanup, so only its closing SELL removes it.
    """
    if isinstance(descriptor, (MarketDescriptor, QuoteDescriptor)):
        return descriptor.direction == "SELL"
    return False


def _dispatch_descriptor(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    model: str,
    registry: CleanupRegistry,
    session: CaptureSession,
) -> None:
    """Route ``descriptor`` to ``_drive_model`` or ``bracket_resting_sell``.

    Filling models (MARKET, QUOTE) and the resting LIMIT BUY stay on
    :func:`_drive_model`. Resting SELL descriptors take the
    self-bracketing path via :func:`bracket_resting_sell` so the
    capture loop can record the SELL leg without leaking inventory.
    A :class:`BracketFailure` from the bracket helper is folded into
    ``session.failures`` via :func:`_record_failure`.
    """
    if _is_resting_sell(descriptor):
        spot_resolver = _make_spot_resolver(client, portfolio_id, session)
        # ``_is_resting_sell`` narrows to a resting descriptor whose
        # ``asset`` / ``units`` / ``direction`` attributes satisfy
        # :class:`RestingSellDescriptor`; mypy needs the explicit cast.
        resting = cast(RestingSellDescriptor, descriptor)
        failure = bracket_resting_sell(
            client,
            portfolio_id,
            resting,
            registry,
            spot_resolver=spot_resolver,
            account_lookup=lambda _cls: None,
        )
        if failure is not None:
            _record_failure(
                session,
                descriptor.name,
                _AttemptFailure(stage=failure.stage, exc=failure.exc),
            )
        return
    _drive_model(client, portfolio_id, descriptor, model, registry, session)


def _is_resting_sell(descriptor: OrderDescriptor) -> bool:
    """Return True when ``descriptor`` is a resting model with direction SELL."""
    if _is_filling(descriptor):
        return False
    return getattr(descriptor, "direction", None) == "SELL"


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

    Post-placement the chain forks on descriptor kind:

    - Filling models (MARKET, QUOTE) — :func:`_poll_order_to_terminal`
      waits for the placed order to settle. The fill is left standing;
      a paired closing-SELL descriptor flattens the position.
    - Resting models (LIMIT) — ``modification-properties`` is captured
      and the order is cancelled inline, net-zero.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptor: The order descriptor for this model.
        model: Order-model name, used in log lines.
        registry: Cleanup registry to register placed orders with.
        session: Per-run state, exposing ``spot_cache`` and
            ``failures``.
    """
    _logger.debug("%s: driving %s", model, descriptor.name)
    spot_resolver = _make_spot_resolver(client, portfolio_id, session)
    order, err = _try_descriptor(client, portfolio_id, descriptor, spot_resolver)
    if err is not None and _is_retriable(err):
        _evict_spot_cache(session, descriptor)
        order, err = _try_descriptor(client, portfolio_id, descriptor, spot_resolver)
    if err is not None:
        _record_failure(session, descriptor.name, err)
        return
    assert order is not None  # err is None ⇒ order is set  # noqa: S101
    order_obj = cast(trading.Order, order)
    order_id = str(order_obj.id)
    order_number = str(order_obj.number)
    registry.register(
        order_id=order_id,
        order_number=order_number,
    )
    if _is_filling(descriptor):
        _poll_order_to_terminal(
            client, portfolio_id, order_number, descriptor.name, session
        )
        return
    try:
        client.order_modifications.get_modification_properties(
            portfolio_id=portfolio_id,
            order_id=order_id,
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        _record_failure(
            session,
            descriptor.name,
            _AttemptFailure(stage="modify", exc=exc),
        )
    _cancel_placed_order(client, portfolio_id, order_number, descriptor.name)


def _is_filling(descriptor: OrderDescriptor) -> bool:
    """Return ``True`` for models that fill on placement (MARKET, QUOTE).

    Filling descriptors round-trip through a closing SELL rather than a
    cancel; resting descriptors (LIMIT and the price-bearing variants)
    are cancelled inline.
    """
    return isinstance(descriptor, (MarketDescriptor, QuoteDescriptor))


def _poll_order_to_terminal(
    client: SmartbrokerClient,
    portfolio_id: str,
    order_number: str,
    descriptor_name: str,
    session: CaptureSession,
) -> None:
    """Poll a freshly placed filling order until it reaches a terminal state.

    MARKET and QUOTE orders settle synchronously on the sandbox
    (~2 s, T+0). The placed order is left to fill — the manifest pairs
    each BUY with a closing SELL, so the run's net cost shrinks to
    spread plus fees. ``orders.get`` is polled up to
    :data:`_SETTLE_MAX_POLLS` times at :data:`_SETTLE_INTERVAL_S`
    spacing; an order still non-terminal at the end of the window
    records a ``settle``-stage failure, leaving the run-final
    ``cancel_all`` as the safety net.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        order_number: The placed order's number, addressed by
            ``orders.get``.
        descriptor_name: Stable descriptor name, for failure telemetry.
        session: Per-run state; ``failures`` is mutated in place.
    """
    status: object = None
    for poll in range(_SETTLE_MAX_POLLS):
        try:
            fetched = client.orders.get(portfolio_id, order_number)
        except (SmartbrokerApiError, ValidationError) as exc:
            _record_failure(
                session,
                descriptor_name,
                _AttemptFailure(stage="settle", exc=exc),
            )
            return
        status = fetched.items[0].status
        if status in _SETTLE_TERMINAL_STATES:
            _logger.info("%s: settled to %s", descriptor_name, status)
            return
        if poll + 1 < _SETTLE_MAX_POLLS:
            time.sleep(_SETTLE_INTERVAL_S)
    window = _SETTLE_MAX_POLLS * _SETTLE_INTERVAL_S
    _record_failure(
        session,
        descriptor_name,
        _AttemptFailure(
            stage="settle",
            exc=RuntimeError(
                f"order {order_number} did not settle within {window:.0f}s "
                f"(last status {status})"
            ),
        ),
    )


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
    if isinstance(payload, trading.RealtimeOrderRequest):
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
        order = submit_with_retry(
            lambda: client.orders.place(portfolio_id, calc.order_data),
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("place", exc)
    return order, None


def _calc_place_realtime(
    client: SmartbrokerClient,
    portfolio_id: str,
    payload: trading.RealtimeOrderRequest,
) -> _RawAttemptResult:
    """Drive the realtime ``calculate_realtime`` → ``place_realtime`` chain."""
    try:
        rt_calc = client.orders.calculate_realtime(portfolio_id, payload)
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("calculate", exc)
    try:
        order = submit_with_retry(
            lambda: client.orders.place_realtime(portfolio_id, rt_calc.order_data),
        )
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


# The operator's SIGTERM or SIGHUP, honoured between complete order flows.
_STOP_REQUEST = StopRequest()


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
