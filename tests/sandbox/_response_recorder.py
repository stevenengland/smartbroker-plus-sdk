"""httpx response event-hook that persists raw sandbox response bodies to disk.

When ``SB_SANDBOX_CAPTURE_DIR`` names an existing directory, each response
body is written into it as a file keyed by ``{METHOD}_{path}.json``. When
unset the hook is fully inert. The hook never creates the directory: the
capture script creates it private and removes it when the capture ends, and
recreating it would put unredacted bodies on disk with umask permissions
after that removal.

The hook never records a response from the authorization server's OpenID
Connect endpoints (token and logout). The SDK's OAuth client shares the
hooked httpx client, so a token refresh during a capture would otherwise
write live access and refresh tokens to disk.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, Optional

import httpx

_ENV_CAPTURE_DIR = "SB_SANDBOX_CAPTURE_DIR"
_OIDC_PATH_MARKER = "/protocol/openid-connect/"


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
        The ``Path`` written, or ``None`` when capture is disabled, the
        capture directory does not exist, or the response comes from an
        OpenID Connect endpoint.
    """
    env_map: Mapping[str, str] = os.environ if env is None else env
    capture_dir = env_map.get(_ENV_CAPTURE_DIR, "")
    if not capture_dir:
        return None

    target = Path(capture_dir)
    if not target.is_dir():
        return None

    if _OIDC_PATH_MARKER in response.request.url.path:
        return None

    path_part = response.request.url.path.strip("/").replace("/", "_")
    filename = f"{response.request.method}_{path_part}.json"
    dest = target / filename
    dest.write_bytes(response.read())
    return dest
