"""SBP_LOG environment-variable resolver.

Single source of truth for parsing and resolving the ``SBP_LOG`` env var.
Both the CLI entry point and library-mode first-touch configuration import
from here — no duplicate parsing elsewhere.
"""

from __future__ import annotations

import os
import sys

_ENV_VAR = "SBP_LOG"

_tier_map: dict[str, int] = {"info": 1, "debug": 2, "trace": 3}


def parse_sbp_log_tier(raw: str) -> int:
    """Parse a raw SBP_LOG value to a verbosity tier (1-3).

    Exits non-zero with a locked message to stderr on unknown values.

    Args:
        raw: The raw string value (e.g. ``"info"``, ``"DEBUG"``).

    Returns:
        Tier integer: 1 for info, 2 for debug, 3 for trace.
    """
    normalized = raw.lower()
    if normalized not in _tier_map:
        sys.stderr.write(
            f"SBP_LOG: unknown value '{raw}' (expected info|debug|trace)\n"
        )
        sys.exit(1)
    return _tier_map[normalized]


def resolve_sbp_log_tier() -> int:
    """Read SBP_LOG from the environment and return the tier.

    Returns:
        0 if the variable is unset or empty; 1–3 for valid values.
        Exits non-zero if the variable is set to an unknown value.
    """
    env_raw = os.environ.get(_ENV_VAR)
    if not env_raw:
        return 0
    return parse_sbp_log_tier(env_raw)
