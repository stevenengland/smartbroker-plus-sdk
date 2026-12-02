"""Automatic re-login stays with the issuer the command's client was built for.

The client fixes its token endpoint when a command builds it. If the stored
issuer changes while the command runs, the browser login it falls back to
must still go to the server that client talks to, on that server's loopback,
and exchange the code there.
"""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from tests._fake_authorization_server import (
    TOKEN_SUFFIX,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
    require_free_port,
)
from tests._seeding import (
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._interactive_run import (
    run_interactive,
)
from tests.cli._selector_conflict import (
    SAND_AUTH_BASE,
)

_LIST = ("portfolios", "list")
_PORTFOLIOS_PATH = f"{B2B}/portfolios"
_SAND_AUTH_HOST = httpx.URL(SAND_AUTH_BASE).host
_SAND_TOKEN_PATH = httpx.URL(SAND_AUTH_BASE).path + TOKEN_SUFFIX
_SAND_LOOPBACK = "http://127.0.0.1:8765/callback"


def test_a_relogin_uses_the_issuer_the_client_was_built_for(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
) -> None:
    port = urlparse(_SAND_LOOPBACK).port
    assert port is not None
    require_free_port(port)
    sand = seed.credential("sand", token=EXPIRED)

    def _move_issuer_and_end_session(request: httpx.Request) -> httpx.Response:
        seed.prefs_row(sand.key, "prod", None, sand.alias)
        return httpx.Response(
            400,
            json={"error": "invalid_grant", "error_description": "Token is not active"},
        )

    broker.on(
        "POST",
        _SAND_TOKEN_PATH,
        host=_SAND_AUTH_HOST,
        answer=_move_issuer_and_end_session,
        times=1,
    )
    broker.on("GET", _PORTFOLIOS_PATH, json=[])

    result = run_interactive(sbplus, *_LIST)

    assert result.exit_code == 0, result.output
    assert urlparse(browser.opened[0]).hostname == _SAND_AUTH_HOST
    assert browser.authorize_params()["redirect_uri"] == _SAND_LOOPBACK
    exchange = broker.oauth.token_requests[0]
    assert exchange.url.host == _SAND_AUTH_HOST
    assert broker.oauth.forms()[0]["grant_type"] == "authorization_code"
    assert broker.oauth.forms()[0]["redirect_uri"] == _SAND_LOOPBACK
