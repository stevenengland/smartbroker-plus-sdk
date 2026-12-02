"""Readonly and error-provoking capture surfaces of the capture script.

Each surface issues one SDK call through a recorder-hooked client into a
private raw directory, then redacts the response into its corpus family.
None of them places an order.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Callable, Mapping, Optional

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderListFilters,
    OrderStateScope,
)
from smartbroker_plus_sdk import trading
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from ._capture_session import _ENV_CAPTURE_DIR, _RAW_DIR_PREFIX, _STOP_REQUEST
from ._corpus_writer import (
    corpus_writing_context,
    write_error_corpus,
    write_readonly_tradeability_turbo_corpus,
    write_readonly_v2_list_corpus,
    write_redacted_corpus,
)
from ._response_recorder import record_response
from ._sandbox_client import build_mutating_client, close_httpx_client

_logger = logging.getLogger("sandbox.capture")


# Vendor turbo-certificate example ISIN (b2b_api_doc Change Notes). It is the
# only turbo-cert that resolves on the sandbox; the unqualified test account
# is FTG-blocked, so ``isTurboCertificate`` is observable but
# ``TURBOCERTIFICATE_NOT_ALLOWED`` is a documented Known Absence.
_TURBO_CERT_ISIN = "DE000GQ749P5"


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
            close_httpx_client(httpx_client)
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
    corpus_root, config, url_templates = corpus_writing_context(config_path, repo_root)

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
    corpus_root, config, url_templates = corpus_writing_context(config_path, repo_root)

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
    corpus_root, config, url_templates = corpus_writing_context(config_path, repo_root)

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
    corpus_root, config, url_templates = corpus_writing_context(config_path, repo_root)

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


def capture_readonly_surfaces(env: dict[str, str]) -> list[Path]:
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
