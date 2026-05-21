"""CLI verbosity-to-tier mapping.

Resolves the CLI ``-v`` count (and ``SBP_LOG`` as a fallback) to one of
the three SDK verbosity tiers. Tier application and the stderr handler
live in :mod:`smartbroker_plus_sdk._logging`; this module only owns the
CLI knob and library-mode configuration.

CLI ``-v`` count wins over ``SBP_LOG`` when both are set. Four or more
``-v`` flags clamp silently to tier 3.
"""

from __future__ import annotations

from smartbroker_plus_sdk._logging import apply_tier
from smartbroker_plus_sdk._sbp_log import resolve_sbp_log_tier


def configure_cli_logging(verbose: int) -> None:
    """Configure CLI logging based on verbosity level.

    CLI ``-v`` count wins over ``SBP_LOG``.  Counts above 3 clamp to 3.

    Args:
        verbose: Verbosity level (count of ``-v`` flags).  ``0`` means
            "no explicit flag" — ``SBP_LOG`` is consulted as a fallback.
    """
    env_tier = resolve_sbp_log_tier()
    effective = verbose if verbose > 0 else env_tier
    effective = min(effective, 3)
    if effective < 1:
        return
    apply_tier(effective)
