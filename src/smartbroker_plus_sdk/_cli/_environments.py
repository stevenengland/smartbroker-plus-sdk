"""OAuth environment resolver — re-exported from ``_auth._environments``.

CLI code imports from here. Everything else — tests, examples, downstream
consumers — imports the public names from ``smartbroker_plus_sdk``.

This shim exists for ``resolve_redirect_uri``, which stays internal to the
CLI and so has no public re-export; the rest is carried alongside it so CLI
modules resolve every environment name from one place.
"""

from smartbroker_plus_sdk._auth._environments import AuthEndpoints as AuthEndpoints
from smartbroker_plus_sdk._auth._environments import Environment as Environment
from smartbroker_plus_sdk._auth._environments import (
    resolve_environment as resolve_environment,
)
from smartbroker_plus_sdk._auth._environments import (
    resolve_custom_environment as resolve_custom_environment,
)
from smartbroker_plus_sdk._auth._environments import (
    resolve_redirect_uri as resolve_redirect_uri,
)
