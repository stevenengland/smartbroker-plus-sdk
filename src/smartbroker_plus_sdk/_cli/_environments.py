"""OAuth environment resolver — re-exported from ``_auth._environments``.

CLI code should import from here; non-CLI code (sandbox tests, etc.) should
import directly from ``smartbroker_plus_sdk._auth._environments``.
"""

from smartbroker_plus_sdk._auth._environments import AuthEndpoints as AuthEndpoints
from smartbroker_plus_sdk._auth._environments import Environment as Environment
from smartbroker_plus_sdk._auth._environments import resolve as resolve
from smartbroker_plus_sdk._auth._environments import resolve_custom as resolve_custom
from smartbroker_plus_sdk._auth._environments import (
    resolve_redirect_uri as resolve_redirect_uri,
)
