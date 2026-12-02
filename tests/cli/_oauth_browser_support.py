"""Shared login driver and expectations for the OAuth browser login tests."""

from __future__ import annotations

import io
from typing import Optional, Union

from tests._fake_broker import (
    FakeBroker,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

CONSENT_AND_DEFAULT_ALIAS = "y\n\n"
TIMED_OUT = "Authorization timed out"
DEFAULT_DEADLINE = 300.0
JUST_SHORT = 0.5
PAGE_CHOSEN = "text-the-page-chose"
REPEATS = "a parameter repeats"


def login(
    sbplus: Sbplus,
    redirect_uri: Optional[str],
    *login_args: str,
    env: str = "sand",
    input: Union[str, io.IOBase] = CONSENT_AND_DEFAULT_ALIAS,
    tty: bool = False,
) -> CliResult:
    """Run a first-time ``auth login --env <env>``, optionally on ``redirect_uri``."""
    redirect = ["--redirect-uri", redirect_uri] if redirect_uri else []
    return sbplus(
        *redirect,
        "--client-id",
        CLIENT_ID,
        "--client-secret",
        CLIENT_SECRET,
        "auth",
        "login",
        "--env",
        env,
        *login_args,
        input=input,
        tty=tty,
    )


def exchanged_code(broker: FakeBroker) -> str:
    forms = broker.oauth.forms()
    assert len(forms) == 1, forms
    form = forms[0]
    assert form["grant_type"] == "authorization_code"
    return form["code"]
