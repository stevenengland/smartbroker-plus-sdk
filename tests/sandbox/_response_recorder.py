"""httpx response event-hook that persists raw sandbox response bodies to disk.

When ``SB_SANDBOX_CAPTURE_DIR`` is set, each response body is written as a
file keyed by ``{METHOD}_{path}.json``. When unset the hook is fully inert.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, Optional

import httpx

_ENV_CAPTURE_DIR = "SB_SANDBOX_CAPTURE_DIR"


def record_response(
    response: httpx.Response,
    env: Optional[Mapping[str, str]] = None,
) -> Optional[Path]:
    """Persist the raw response body to disk when capture is configured.

    An httpx ``response`` event-hook. httpx ignores the return value;
    returning the written ``Path`` (or ``None``) makes the function
    testable without side effects.

    Args:
        response: The httpx response to record.
        env: Environment mapping to consult; defaults to ``os.environ``.

    Returns:
        The ``Path`` written, or ``None`` when capture is disabled.
    """
    env_map: Mapping[str, str] = os.environ if env is None else env
    capture_dir = env_map.get(_ENV_CAPTURE_DIR, "")
    if not capture_dir:
        return None

    target = Path(capture_dir)
    target.mkdir(parents=True, exist_ok=True)

    path_part = response.request.url.path.strip("/").replace("/", "_")
    filename = f"{response.request.method}_{path_part}.json"
    dest = target / filename
    dest.write_bytes(response.read())
    return dest
