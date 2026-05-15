"""Resolve sandbox-test 2FA tokens from env vars or the unified CLI cache.

Thin adapter: reads the environment and TTY state, then delegates to
:class:`~smartbroker_plus_sdk._auth._two_factor_token_source.TwoFactorTokenSource`.
"""

from __future__ import annotations

import os
import sys
from typing import Any, Mapping, Optional

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._two_factor_token_source import TwoFactorTokenSource

_ENV_TWO_FACTOR_TOKEN_ID = "SB_SANDBOX_TWO_FACTOR_TOKEN_ID"


def load_sandbox_two_factor_token(
    cache: FileTokenCache,
    mint_kwargs: Mapping[str, Any],
    env: Optional[Mapping[str, str]] = None,
    cache_key: str = "",
    interactive: Optional[bool] = None,
) -> str:
    """Resolve a sandbox 2FA token and return its ID.

    Reads ``SB_SANDBOX_TWO_FACTOR_TOKEN_ID`` as a pre-approved token ID,
    falling back to the canonical ``TwoFactorTokenSource`` cascade (cache
    → refresh → mint). ``interactive`` defaults to
    ``sys.stderr.isatty()``; non-interactive runs that reach the mint
    branch raise ``InteractiveApprovalRequired``.

    Args:
        cache: File-backed bearer cache; 2FA is nested under ``cache_key``.
        mint_kwargs: Must carry ``client`` (TwoFactorClient) and
            ``bearer_token`` (str).
        env: Environment mapping; defaults to ``os.environ``.
        cache_key: Bearer cache key (``base_url|client_id``).
        interactive: Override TTY detection; defaults to
            ``sys.stderr.isatty()``.

    Returns:
        Approved 2FA token ID.

    Raises:
        InteractiveApprovalRequired: When the mint branch is reached on a
            non-interactive run.
    """
    env_map = os.environ if env is None else env
    pre_approved = env_map.get(_ENV_TWO_FACTOR_TOKEN_ID) or None
    is_interactive = sys.stderr.isatty() if interactive is None else interactive

    source = TwoFactorTokenSource(
        client=mint_kwargs["client"],
        cache=cache,
        cache_key=cache_key,
        pre_approved_token_id=pre_approved,
        interactive=is_interactive,
    )
    return source.get(mint_kwargs["bearer_token"])
