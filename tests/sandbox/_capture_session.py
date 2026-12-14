"""Per-run state shared by the response-capture script's modules.

Holds the session that collects descriptor failures and memoises spot
prices, the stop request that the capture honours between complete order
flows, and the raw-directory contract the recorder hook reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal, Optional

from ._stop_request import StopRequest

_ENV_CAPTURE_DIR = "SB_SANDBOX_CAPTURE_DIR"
# Raw responses are unredacted: they live in a private temporary directory
# that is removed when the capture ends. The prefix makes one left behind
# by a killed run recognisable.
_RAW_DIR_PREFIX = "sandbox-capture-raw-"

# The operator's SIGTERM or SIGHUP, honoured between complete order flows.
_STOP_REQUEST = StopRequest()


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
    TTL, no module-level global (PRD old#320 D7).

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
