"""The seeder writes the credential state a real ``sbplus auth login`` leaves.

Every CLI test that starts logged in relies on ``tests._seeding.Seeder``
writing ``credential_prefs.json`` in the store's persisted shape, without
importing the internal store. This contract test is what keeps that honest:
a real login — browser callback, code exchange and all — against the fake
broker must leave the same preferences, active pointer and cache key as the
seeder writes for the same credential.

The fake authorization server answers on every host, so each login shape
also pins the token endpoint its code exchange was sent to: a login that
exchanged its code with the wrong environment's server would otherwise pass.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, NamedTuple, Optional

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._recorded_requests import (
    form_of,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    SeededCredential,
    Seeder,
)
from tests.cli._harness import (
    Sbplus,
)

_CUSTOM_AUTH = "https://idp.example.test/realms/other"
_CUSTOM_API = "https://api.example.test"
_SAND_TOKEN_URL = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_PROD_TOKEN_URL = (
    "https://secure.smartbrokerplus.de/realms/smartbroker"
    "/protocol/openid-connect/token"
)
_ACCEPT_PERSISTENCE_AND_DEFAULT_ALIAS = "y\n\n"
_CHOSEN_ALIAS = "trading"


class _Login(NamedTuple):
    """A login's command line, its token endpoint and the matching seeder call.

    Attributes:
        argv: The command line after the client options.
        token_url: Where the code exchange must be sent.
        seed_as: The seeder call that writes what the login should leave.
        alias: The alias typed at the prompt, ``None`` to accept the default.
    """

    argv: tuple[str, ...]
    token_url: str
    seed_as: Callable[[Seeder], SeededCredential]
    alias: Optional[str] = None


_LOGINS = [
    pytest.param(
        _Login(
            ("auth", "login", "--env", "sand"),
            _SAND_TOKEN_URL,
            lambda seeder: seeder.credential("sand"),
        ),
        id="sandbox",
    ),
    pytest.param(
        _Login(
            ("auth", "login", "--env", "prod"),
            _PROD_TOKEN_URL,
            lambda seeder: seeder.credential("prod"),
        ),
        id="production",
    ),
    pytest.param(
        _Login(
            ("auth", "login", "--env", "sand"),
            _SAND_TOKEN_URL,
            lambda seeder: seeder.credential("sand", alias=_CHOSEN_ALIAS),
            alias=_CHOSEN_ALIAS,
        ),
        id="chosen-alias",
    ),
    pytest.param(
        _Login(
            (
                "--auth-base-url",
                _CUSTOM_AUTH,
                "--base-url",
                _CUSTOM_API,
                "auth",
                "login",
            ),
            f"{_CUSTOM_AUTH}/protocol/openid-connect/token",
            lambda seeder: seeder.custom_server(_CUSTOM_AUTH, base_url=_CUSTOM_API),
        ),
        id="custom-server",
    ),
]


@pytest.mark.parametrize("login", _LOGINS)
def test_a_real_login_leaves_what_the_seeder_writes(
    sbplus: Sbplus,
    seed: Seeder,
    broker: FakeBroker,
    browser: FakeBrowser,
    tmp_path: Path,
    login: _Login,
) -> None:
    result = sbplus(
        "--redirect-uri",
        browser.redirect_uri,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        *login.argv,
        input=f"y\n{login.alias or ''}\n",
    )

    assert result.exit_code == 0, result.output
    assert [str(request.url) for request in broker.oauth.token_requests] == [
        login.token_url
    ]
    exchange = form_of(broker.oauth.token_requests[0])
    assert exchange["grant_type"] == "authorization_code"
    assert exchange["code"] == browser.code
    assert exchange["redirect_uri"] == browser.redirect_uri

    seeder = Seeder(tmp_path / "seeded")
    seeded = login.seed_as(seeder)

    assert seed.stored_prefs() == seeder.stored_prefs()
    assert seed.active() == seeder.active()
    assert seed.cached_keys() == [seeded.key]
    stored = seed.token(seeded)
    assert stored is not None
    assert stored.access_token == broker.oauth.latest.access_token
    assert stored.client_secret == CLIENT_SECRET


def test_a_pasted_callback_under_a_wrong_state_is_refused(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
) -> None:
    browser.wrong_state()
    pasted = browser.stdin(_ACCEPT_PERSISTENCE_AND_DEFAULT_ALIAS)

    result = sbplus(
        "--redirect-uri",
        browser.redirect_uri,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        "auth",
        "login",
        "--env",
        "sand",
        "--manual",
        input=pasted,
        tty=True,
    )

    assert result.exit_code == 2
    assert "State mismatch" in result.stderr
    assert broker.oauth.token_requests == []
    assert seed.stored_prefs() == {}
