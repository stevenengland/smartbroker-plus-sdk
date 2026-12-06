"""What the sbplus auth tests share: seeded credentials, logins and their checks."""

from __future__ import annotations

import errno
import io
import json
import re
import shlex
import tempfile
from typing import TYPE_CHECKING, Callable, Optional, Union

import httpx
from mockito import when

from smartbroker_plus_sdk import (
    Environment,
    FileTokenCache,
    resolve_environment,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    CLIENT_ID,
    CLIENT_SECRET,
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
    FRESH,
    TokenState,
)
from tests.cli._cache_race import (
    after_first_row_read,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

if TYPE_CHECKING:
    from _typeshed import (  # private-import-allow: stdlib stub type, typing only
        WriteableBuffer,
    )


BASE_URL = "http://api.example.com"
ACCOUNT_KEY = f"{BASE_URL}|{CLIENT_ID}"
CUSTOM_AUTH = "https://auth.example.com/realms/myapp"
CACHED_SECRET = "cached-secret"  # pragma: allowlist secret
ENV_SECRET = "env-secret"  # pragma: allowlist secret
SAND_BASE = resolve_environment(Environment.SAND).api_base_url
SAND_LOGOUT_PATH = "/realms/smartbroker/protocol/openid-connect/logout"
SAND_AUTH_PREFIX = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/auth?"
)

PROD_AUTH_PREFIX = (
    "https://secure.smartbrokerplus.de/realms/smartbroker"
    "/protocol/openid-connect/auth?"
)

CONSENT_AND_DEFAULT_ALIAS = "y\n\n"
NOT_REVOKED = "could not end the server session"
REMOVED_LOCALLY = "records no authorization server, so it is removed locally."
MAY_STILL_BE_OPEN = (
    "No request was sent to end its server session; it may still be open."
)
_RECOVERY = re.compile(
    r"To end it, run '([^']+)' in the browser session the old login opened,"
    r" then 'sbplus auth logout', then log in again for a new session\."
    r" That works only if the login reaches the authorization server the old"
    r" login used, which nothing cached records; at another server, the old"
    r" session cannot be confirmed ended\."
)


def recovery_login(result: CliResult) -> list[str]:
    """The login a logout note names to end a session, split as a shell would."""
    match = _RECOVERY.search(result.flat_stderr)
    assert match is not None, result.output
    argv = shlex.split(match.group(1))
    assert argv[0] == "sbplus", argv
    return argv


SECRET_PROMPT = "Client secret:"  # pragma: allowlist secret
READ_ONLY = OSError(errno.EROFS, "Read-only file system")
STATUS_ACCESS_TOKEN = "status-access-token-value"  # pragma: allowlist secret
STATUS_REFRESH_TOKEN = "status-refresh-token-value"  # pragma: allowlist secret
STATUS_SECRET = "status-client-secret-value"  # pragma: allowlist secret


def unconfigured(
    seed: Seeder,
    base_url: str = BASE_URL,
    client_id: str = CLIENT_ID,
    token: TokenState = FRESH,
) -> SeededCredential:
    """A cached credential with no preferences row, active."""
    return seed.without_prefs(base_url, client_id=client_id, token=token)


def revocable(seed: Seeder) -> SeededCredential:
    """The active credential with what revoking it needs: a server and a secret."""
    return seed.credential("sand", base_url=BASE_URL, client_secret=CACHED_SECRET)


def custom(
    seed: Seeder, *, active: bool = True, token: TokenState = FRESH
) -> SeededCredential:
    """A custom-server credential, as a login leaves it."""
    return seed.custom_server(
        CUSTOM_AUTH,
        base_url=BASE_URL,
        active=active,
        token=token,
        client_secret=CLIENT_SECRET,
    )


def legacy_custom(
    seed: Seeder, *, active: bool = True, token: TokenState = FRESH
) -> SeededCredential:
    """A custom-server credential whose preferences row predates aliases."""
    cred = seed.without_prefs(
        BASE_URL, active=active, token=token, client_secret=CLIENT_SECRET
    )
    seed.prefs_row(cred.key, None, CUSTOM_AUTH, None)
    return cred


def run_login(
    sbplus: Sbplus,
    browser: Optional[FakeBrowser],
    *args: str,
    input: Union[str, io.IOBase, None] = CONSENT_AND_DEFAULT_ALIAS,
    tty: bool = False,
    env: Optional[dict[str, str]] = None,
) -> CliResult:
    """``sbplus [--redirect-uri <browser>] *args``; ``browser`` when PKCE runs."""
    redirect = ["--redirect-uri", browser.redirect_uri] if browser else []
    return sbplus(*redirect, *args, input=input, tty=tty, env=env)


FLAGGED_SAND_LOGIN = (
    "--base-url",
    BASE_URL,
    "--client-id",
    CLIENT_ID,
    "--client-secret",
    CLIENT_SECRET,
    "auth",
    "login",
    "--env",
    "sand",
)


def flagged_sand_login(*extra: str) -> tuple[str, ...]:
    return (*FLAGGED_SAND_LOGIN, *extra)


def grants(broker: FakeBroker) -> list[str]:
    return [form["grant_type"] for form in broker.oauth.forms()]


def named_login(result: CliResult) -> list[str]:
    """The command a message says to log in with, split as a shell would."""
    match = re.search(r"Log in to it again with '([^']+)'", result.flat)
    assert match is not None, result.output
    argv = shlex.split(match.group(1))
    assert argv[0] == "sbplus", argv
    return argv


CUSTOM_AUTH_HOST = "auth.example.com"
SAND_AUTH_HOST = "auth.sand.paas.winning.wocio.de"
CANCEL_PATH = f"{B2B}/portfolios/P1/orders/ord-1"
CUSTOM_LOGIN = (
    "--base-url",
    BASE_URL,
    "--client-id",
    CLIENT_ID,
    "--client-secret",
    CLIENT_SECRET,
    "--auth-base-url",
    CUSTOM_AUTH,
    "auth",
    "login",
)

SECOND_STORE_WRITE_FAILS = "preferences write fails"
FIRST_STORE_WRITE_FAILS = "token write fails"


def fail_store_write(which: str) -> None:
    """Fail one store write of a login: the token row's or the one after it."""
    if which == FIRST_STORE_WRITE_FAILS:
        when(tempfile).mkstemp(...).thenRaise(
            READ_ONLY
        ).thenCallOriginalImplementation()
    else:
        when(tempfile).mkstemp(...).thenCallOriginalImplementation().thenRaise(
            READ_ONLY
        ).thenCallOriginalImplementation()


def cached_oauth_use(sbplus: Sbplus, broker: FakeBroker, command: str) -> CliResult:
    """Run a command that sends the cached credential to its OAuth server."""
    if command == "data":
        broker.on("DELETE", CANCEL_PATH, status=204)
        return sbplus("orders", "cancel", "ord-1", "--portfolio", "P1")
    return sbplus("auth", command)


def oauth_requests(broker: FakeBroker) -> list[httpx.Request]:
    return [*broker.oauth.token_requests, *broker.oauth.logout_requests]


def oauth_hosts(broker: FakeBroker) -> list[str]:
    return [request.url.host for request in oauth_requests(broker)]


TYPED_SECRET = "typed-secret"  # pragma: allowlist secret
SAND_AUTH_URL = resolve_environment(Environment.SAND).auth_url
LEGACY_SAND_LABEL = f"sand (sand-client @ {SAND_BASE})"
NO_ISSUER = (
    f"No authorization server is stored with the cached login of {LEGACY_SAND_LABEL},"
    " as with a login an earlier release cached, so its tokens and client secret"
    " are not used. Log in to it again with 'sbplus auth login --env sand'."
)


def legacy_sand(seed: Seeder, token: TokenState, *, active: bool) -> SeededCredential:
    """A sand credential as an earlier release cached it: no issuer in its row."""
    return seed.credential(
        "sand",
        client_id="sand-client",
        token=token,
        client_secret=CACHED_SECRET,
        active=active,
        legacy=True,
    )


USERINFO_PASSWORD = "made-up-password"  # pragma: allowlist secret
CUSTOM_AUTH_WITH_USERINFO = CUSTOM_AUTH.replace(
    "https://", f"https://made-up-user:{USERINFO_PASSWORD}@"
)


def assert_no_cached_material_sent(
    broker: FakeBroker, credential: SeededCredential
) -> None:
    cached = {credential.access_token, credential.refresh_token, CACHED_SECRET}
    for request in broker.requests:
        sent = f"{request.url} {request.headers} {request.content!r}"
        assert not any(material in sent for material in cached)


def assert_rebound_to_sand(seed: Seeder, credential: SeededCredential) -> None:
    cached = seed.token(credential)
    assert cached is not None
    assert (cached.issuer, cached.environment, cached.alias) == (
        SAND_AUTH_URL,
        "sand",
        "sand",
    )
    assert written_schema_version(seed, credential.key) == BOUND_SCHEMA_VERSION


BOUND_SCHEMA_VERSION = 4


def written_schema_version(seed: Seeder, key: str) -> object:
    rows = json.loads((seed.cache_dir / "tokens.json").read_text(encoding="utf-8"))
    return rows[key]["schema_version"]


class StdinAfter(io.RawIOBase):
    """Prompt answers that arrive only once ``meanwhile`` has run.

    Stands in for an operator who takes their time at the first prompt
    while another process changes the cache.
    """

    def __init__(self, answers: str, meanwhile: Callable[[], object]) -> None:
        super().__init__()
        self._pending = answers.encode("utf-8")
        self._meanwhile: Optional[Callable[[], object]] = meanwhile

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: "WriteableBuffer") -> int:
        meanwhile = self._meanwhile
        if meanwhile is not None:
            self._meanwhile = None
            meanwhile()
        count = io.BytesIO(self._pending).readinto(buffer)
        self._pending = self._pending[count:]
        return count


CUSTOM_SECRET = "secret-of-custom"  # pragma: allowlist secret


def token_grants(broker: FakeBroker) -> list[tuple[str, str, str]]:
    return [
        (request.url.host, form["grant_type"], form["client_secret"])
        for request, form in zip(broker.oauth.token_requests, broker.oauth.forms())
    ]


NEWER_ACCESS = "newer-login-access"  # pragma: allowlist secret
SAND_TOKEN_PATH = "/realms/smartbroker/protocol/openid-connect/token"


def relogin_lands_during_the_refresh(
    seed: Seeder, broker: FakeBroker, login: Callable[[], object]
) -> None:
    """An expired sand row; ``login`` lands while its first refresh is in flight."""
    seed.credential(
        "sand",
        base_url=BASE_URL,
        token=EXPIRED,
        active=False,
        client_secret=CACHED_SECRET,
    )
    pending = [login]

    def login_lands(request: httpx.Request) -> httpx.Response:
        while pending:
            pending.pop()()
        return broker.oauth.answer(request)

    broker.on("POST", SAND_TOKEN_PATH, answer=login_lands)


def sand_relogged_at_custom_after_the_read(
    seed: Seeder, broker: FakeBroker, token: TokenState
) -> None:
    """An expired sand row, rebound to a custom server once the login has read it.

    Every refresh is refused, so a login that took the custom row's pair or
    secret would go on to a browser login with what it took.
    """
    broker.oauth.reject_refresh()
    seed.credential(
        "sand",
        base_url=BASE_URL,
        token=EXPIRED,
        active=False,
        client_secret=CACHED_SECRET,
    )

    def custom_login() -> None:
        seed.custom_server(
            CUSTOM_AUTH,
            base_url=BASE_URL,
            token=token,
            active=False,
            client_secret=CUSTOM_SECRET,
        )

    after_first_row_read(seed.cache_dir, lambda _: custom_login(), ACCOUNT_KEY)


def assert_rebound_to_sand_key(seed: Seeder) -> None:
    cached = FileTokenCache(seed.cache_dir).load(ACCOUNT_KEY)
    assert cached is not None
    assert (cached.issuer, cached.environment, cached.client_secret) == (
        SAND_AUTH_URL,
        "sand",
        TYPED_SECRET,
    )


CUSTOM_LABEL = f"auth.example.com ({CLIENT_ID} @ {BASE_URL})"
PREFERENCES_NOT_WRITTEN = (
    f"Saved {CUSTOM_LABEL}, but could not write its preferences:"
    " [Errno 30] Read-only file system."
)


def relogin_whose_preferences_write_fails(
    sbplus: Sbplus, seed: Seeder, browser: FakeBrowser, *, active: bool
) -> CliResult:
    """Log the sand credential in again at a custom server; its prefs write fails."""
    seed.credential("sand", base_url=BASE_URL, active=active)
    fail_store_write(SECOND_STORE_WRITE_FAILS)
    return run_login(sbplus, browser, *CUSTOM_LOGIN, input="\n")


BASE_WITH_USERINFO = BASE_URL.replace(
    "http://", f"http://made-up-user:{USERINFO_PASSWORD}@"
)

KEY_WITH_USERINFO = f"{BASE_WITH_USERINFO}|{CLIENT_ID}"
SHOWN_SAND = f"sand ({CLIENT_ID} @ {BASE_URL})"
SHOWN_CUSTOM = f"auth.example.com ({CLIENT_ID} @ {BASE_URL})"


def sand_with_userinfo(
    seed: Seeder,
    *,
    token: TokenState = EXPIRED,
    active: bool = False,
    legacy: bool = False,
    access_token: Optional[str] = None,
) -> SeededCredential:
    return seed.credential(
        "sand",
        base_url=BASE_WITH_USERINFO,
        token=token,
        active=active,
        client_secret=CACHED_SECRET,
        legacy=legacy,
        access_token=access_token,
    )


def assert_named_without_userinfo(result: CliResult, label: str, phrase: str) -> None:
    """Every stderr line carrying ``phrase`` names ``label`` and no password."""
    lines = [line for line in result.stderr.splitlines() if phrase in line]
    assert lines, result.output
    for line in lines:
        assert label in line, line
        assert USERINFO_PASSWORD not in line, line
