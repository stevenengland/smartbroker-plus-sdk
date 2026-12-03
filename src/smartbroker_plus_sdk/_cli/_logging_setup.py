"""CLI verbosity-to-tier mapping.

Resolves the CLI ``-v`` count (and ``SBP_LOG`` as a fallback) to one of
the three SDK verbosity tiers. Tier application and the stderr handler
live in :mod:`smartbroker_plus_sdk._logging`; this module only owns the
CLI knob and library-mode configuration.

CLI ``-v`` count wins over ``SBP_LOG``, which is not read when a flag is
given. Four or more ``-v`` flags clamp silently to tier 3.

Without a tier no SDK record reaches stderr, so the one an operator must
see whatever the verbosity, the token cache's unlocked-write warning, is
routed to stderr on its own.
"""

from __future__ import annotations

from smartbroker_plus_sdk._auth._token_cache._cache_file_lock import (
    logger as cache_lock_logger,
)
from smartbroker_plus_sdk._cli._stderr_warning_handler import StderrWarningHandler
from smartbroker_plus_sdk._logging import apply_tier
from smartbroker_plus_sdk._sbp_log import resolve_sbp_log_tier


def configure_cli_logging(verbose: int) -> None:
    """Configure CLI logging based on verbosity level.

    CLI ``-v`` count wins over ``SBP_LOG``: with a flag given, ``SBP_LOG``
    is not read at all, so even an unknown value is ignored.  Counts above
    3 clamp to 3.

    Args:
        verbose: Verbosity level (count of ``-v`` flags).  ``0`` means
            "no explicit flag" — ``SBP_LOG`` is consulted as a fallback.
    """
    effective = verbose if verbose > 0 else resolve_sbp_log_tier()
    effective = min(effective, 3)
    if effective < 1:
        _show_cache_lock_warning()
        return
    apply_tier(effective)


def _show_cache_lock_warning() -> None:
    """Route the unlocked-write warning to stderr; a tier prints it itself."""
    if not any(
        isinstance(installed, StderrWarningHandler)
        for installed in cache_lock_logger.handlers
    ):
        cache_lock_logger.addHandler(StderrWarningHandler())
