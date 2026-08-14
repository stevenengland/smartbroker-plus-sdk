"""Resolution of the sandbox session run id.

Shared by the pytest session fixture and the capture operator, both of
which need the same value: ``SB_SANDBOX_RUN_ID`` verbatim when the
operator pinned one, else a freshly minted short uuid.
"""

from __future__ import annotations

import uuid
from typing import Mapping

RUN_ID_ENV = "SB_SANDBOX_RUN_ID"


def resolve_run_id(env: Mapping[str, str]) -> str:
    """Return ``SB_SANDBOX_RUN_ID`` or a freshly minted 8-char hex uuid.

    The environment value is honoured verbatim and never parsed — an
    operator may pin any string at all, and pinning one is what makes a
    rerun reproducible.

    Args:
        env: Environment mapping to consult.

    Returns:
        The env value verbatim when present and non-empty, else
        ``uuid.uuid4().hex[:8]``.
    """
    value = env.get(RUN_ID_ENV, "")
    if value:
        return value
    return uuid.uuid4().hex[:8]
