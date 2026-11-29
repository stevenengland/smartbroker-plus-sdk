"""The shipped examples run offline against the fake Smartbroker+ network."""

import asyncio
import contextlib
import functools
import json
import os
import pathlib
import stat
import subprocess
import sys
import textwrap
from collections.abc import AsyncIterator, Callable, Iterator
from importlib.util import module_from_spec, spec_from_file_location
from types import ModuleType
from typing import Optional
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    Environment,
    SmartbrokerClient,
    generate_code_challenge,
    resolve_environment,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._wire_shapes import (
    portfolio_json,
)

_EXAMPLES = pathlib.Path(__file__).resolve().parents[2] / "examples"
_EXAMPLE_NAMES = sorted(path.stem for path in _EXAMPLES.glob("*.py"))
_ENDPOINTS = resolve_environment(Environment.SAND)
_CLIENT_ID = "example-app"
_REDIRECT_URI = "https://app.example.com/oauth/callback"
_CODE = "code-from-the-callback"
_ENCODING = "utf-8"
_SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60
_OWNER_ONLY = 0o600
_WORLD_READABLE = 0o644
_READ_ONLY_DIRECTORY = 0o500
_PRIVATE_DIRECTORY = 0o700
_NOT_FOUND = {"title": "Not Found", "status": 404}
_PORTFOLIOS = f"{B2B}/portfolios"
_PORTFOLIO = portfolio_json(
    id="portfolio-under-test",
    firstName="<CUSTOMER_NAME>",
    lastName="<CUSTOMER_NAME>",
)

_LoadExample = Callable[[str], ModuleType]
_RunQuickstart = Callable[[FakeBroker, pathlib.Path], Optional[float]]
_POSIX_PERMISSIONS = pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0,
    reason="POSIX permission bits, which root ignores",
)


@pytest.fixture()
def load_example(monkeypatch: pytest.MonkeyPatch) -> _LoadExample:
    """Import an example by path; ``examples/`` is not a package."""

    def load(name: str) -> ModuleType:
        spec = spec_from_file_location(f"example_{name}", _EXAMPLES / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        return module

    return load


@pytest.fixture()
def broker() -> Iterator[FakeBroker]:
    """The fake network, its authorization server stating a session end."""
    fake = FakeBroker()
    fake.oauth.refresh_expires_in = _SESSION_LIFETIME_SECONDS
    yield fake
    fake.verify()


@contextlib.contextmanager
def _client_over(broker: FakeBroker) -> Iterator[SmartbrokerClient]:
    """A client holding no credentials yet, over ``broker``; the test owns both."""
    with (
        httpx.Client(
            base_url=_ENDPOINTS.api_base_url,
            transport=httpx.MockTransport(broker),
        ) as http,
        SmartbrokerClient(
            _ENDPOINTS.api_base_url,
            _ENDPOINTS.token_url,
            client_id=_CLIENT_ID,
            httpx_client=http,
        ) as client,
    ):
        yield client


@contextlib.asynccontextmanager
async def _async_client_over(
    broker: FakeBroker,
) -> AsyncIterator[AsyncSmartbrokerClient]:
    """The async counterpart of ``_client_over``."""
    async with (
        httpx.AsyncClient(
            base_url=_ENDPOINTS.api_base_url,
            transport=httpx.MockTransport(broker),
        ) as http,
        AsyncSmartbrokerClient(
            _ENDPOINTS.api_base_url,
            _ENDPOINTS.token_url,
            client_id=_CLIENT_ID,
            httpx_client=http,
        ) as client,
    ):
        yield client


def _stored_session(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
) -> pathlib.Path:
    """Log in through the login example, as an earlier process would have."""
    example = load_example("application_owned_pkce")
    login = example.start_login(
        _ENDPOINTS, client_id=_CLIENT_ID, redirect_uri=_REDIRECT_URI
    )
    broker.on("GET", _PORTFOLIOS, json=[_PORTFOLIO], times=1)
    session_file = tmp_path / "session.json"
    with _client_over(broker) as client:
        example.finish_login(
            client,
            login,
            callback_url=f"{_REDIRECT_URI}?code={_CODE}&state={login.state}",
            session_file=session_file,
        )
    return session_file


def test_start_login_sends_the_user_to_the_authorize_endpoint(
    load_example: _LoadExample,
) -> None:
    # given
    example = load_example("application_owned_pkce")

    # when
    login = example.start_login(
        _ENDPOINTS, client_id=_CLIENT_ID, redirect_uri=_REDIRECT_URI
    )

    # then — the URL carries what the callback will be checked against
    parts = urlsplit(login.authorize_url)
    query = parse_qs(parts.query)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == (
        f"{_ENDPOINTS.auth_url}/protocol/openid-connect/auth"
    )
    assert query["state"] == [login.state]
    assert query["redirect_uri"] == [login.redirect_uri] == [_REDIRECT_URI]
    assert query["code_challenge"] == [generate_code_challenge(login.code_verifier)]
    assert query["code_challenge_method"] == ["S256"]


_REFUSED_CALLBACKS = [
    pytest.param(
        "{redirect}?code={code}&state=forged-state",
        "state mismatch",
        id="foreign-state",
    ),
    pytest.param(
        "{redirect}?code={code}&state=%C3%A9", "state mismatch", id="non-ascii-state"
    ),
    pytest.param("{redirect}?code={code}", "state mismatch", id="no-state"),
    pytest.param(
        "{redirect}?error=access_denied&state={state}",
        "denied: access_denied",
        id="denied",
    ),
    pytest.param("{redirect}?state={state}", "no code", id="no-code"),
    pytest.param("{redirect}?code=&state={state}", "no code", id="blank-code"),
    pytest.param(
        "{redirect}?code={code}&code=other-code&state={state}",
        "repeats",
        id="repeated-code",
    ),
    pytest.param(
        "{redirect}?code={code}&state={state}&state={state}",
        "repeats",
        id="repeated-state",
    ),
    pytest.param(
        "{redirect}?code={code}&state={state}&state=",
        "repeats",
        id="blank-repeated-state",
    ),
    pytest.param(
        "{redirect}?code={code}&code=&state={state}",
        "repeats",
        id="blank-repeated-code",
    ),
    pytest.param(
        "https://elsewhere.example.com/oauth/callback?code={code}&state={state}",
        "not the redirect URI",
        id="foreign-origin",
    ),
    pytest.param(
        "https://app.example.com/other?code={code}&state={state}",
        "not the redirect URI",
        id="foreign-path",
    ),
    pytest.param(
        "http://app.example.com/oauth/callback?code={code}&state={state}",
        "not the redirect URI",
        id="foreign-scheme",
    ),
    pytest.param(
        "{redirect}?code={code}&state={state}#fragment",
        "not the redirect URI",
        id="fragment",
    ),
]


@pytest.mark.parametrize(("callback_template", "refusal"), _REFUSED_CALLBACKS)
def test_finish_login_refuses_a_callback_before_anything_is_exchanged(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
    callback_template: str,
    refusal: str,
) -> None:
    # given — a login in flight, and a callback that does not answer it
    example = load_example("application_owned_pkce")
    login = example.start_login(
        _ENDPOINTS, client_id=_CLIENT_ID, redirect_uri=_REDIRECT_URI
    )
    callback_url = callback_template.format(
        redirect=_REDIRECT_URI, code=_CODE, state=login.state
    )
    session_file = tmp_path / "session.json"

    # when / then
    with _client_over(broker) as client, pytest.raises(ValueError, match=refusal):
        example.finish_login(
            client, login, callback_url=callback_url, session_file=session_file
        )

    # and nothing reached the server or the application's store
    assert broker.requests == []
    assert not session_file.exists()


def test_finish_login_stores_the_session_and_reads_with_it(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given — the callback the application's redirect handler received
    example = load_example("application_owned_pkce")
    login = example.start_login(
        _ENDPOINTS, client_id=_CLIENT_ID, redirect_uri=_REDIRECT_URI
    )
    broker.on("GET", _PORTFOLIOS, json=[_PORTFOLIO])
    session_file = tmp_path / "session.json"

    # when
    with _client_over(broker) as client:
        example.finish_login(
            client,
            login,
            callback_url=f"{_REDIRECT_URI}?code={_CODE}&state={login.state}",
            session_file=session_file,
        )
        session_end = client.refresh_expires_at

    # then — the code was exchanged with this login's verifier and redirect URI
    exchange = broker.oauth.forms()[0]
    assert exchange["grant_type"] == "authorization_code"
    assert exchange["code"] == _CODE
    assert exchange["code_verifier"] == login.code_verifier
    assert exchange["redirect_uri"] == _REDIRECT_URI

    # and the application holds the issued session, its end date included
    issued = broker.oauth.latest
    stored = json.loads(session_file.read_text(encoding=_ENCODING))
    assert stored["access_token"] == issued.access_token
    assert stored["refresh_token"] == issued.refresh_token
    assert session_end is not None
    assert stored["session_ends_at"] == session_end

    # and the first request was signed with the issued token
    bearers = [request.headers["Authorization"] for request in broker.api_requests()]
    assert bearers == [f"Bearer {issued.access_token}"]
    assert capsys.readouterr().out == "Logged in; 1 portfolio(s) reachable\n"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_the_stored_session_is_readable_by_its_owner_only(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
) -> None:
    # given — a session file left world-readable by an earlier run
    leftover = tmp_path / "session.json"
    leftover.write_text("{}", encoding=_ENCODING)
    leftover.chmod(_WORLD_READABLE)

    # when
    session_file = _stored_session(load_example, broker, tmp_path)

    # then
    assert stat.S_IMODE(session_file.stat().st_mode) == _OWNER_ONLY


@pytest.mark.parametrize("name", _EXAMPLE_NAMES)
def test_an_example_reads_none_of_the_cli_configuration(name: str) -> None:
    # given / when
    source = (_EXAMPLES / f"{name}.py").read_text(encoding=_ENCODING)

    # then — SMARTBROKER_* is the CLI's configuration, not the application's
    assert "SMARTBROKER_" not in source


_ISOLATION_SOURCE = """
    import runpy
    import sys

    runpy.run_path(sys.argv[1], run_name="example_probe")
    cli = "smartbroker_plus_sdk._cli"
    for name in sorted(sys.modules):
        if name == cli or name.startswith(cli + "."):
            print(name)
    """
_ISOLATION_PROBE = textwrap.dedent(_ISOLATION_SOURCE)


@pytest.mark.parametrize("name", _EXAMPLE_NAMES)
def test_importing_an_example_never_loads_the_cli(name: str) -> None:
    # given — a fresh interpreter, because this suite itself imports the CLI
    # when
    result = subprocess.run(
        [sys.executable, "-c", _ISOLATION_PROBE, str(_EXAMPLES / f"{name}.py")],
        capture_output=True,
        text=True,
        encoding=_ENCODING,
        errors="replace",
        check=False,
    )

    # then — matched as the package or a dotted child: "_client" also starts with "_cli"
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""


def _expire_the_access_token(session_file: pathlib.Path) -> None:
    """Age the stored access token past its expiry, as time would have."""
    stored = json.loads(session_file.read_text(encoding=_ENCODING))
    stored["access_expires_at"] = 0
    session_file.write_text(json.dumps(stored), encoding=_ENCODING)


def _run_sync(
    example: ModuleType, broker: FakeBroker, session_file: pathlib.Path
) -> Optional[float]:
    with _client_over(broker) as client:
        example.main(client, session_file)
        return client.refresh_expires_at


def _run_async(
    example: ModuleType, broker: FakeBroker, session_file: pathlib.Path
) -> Optional[float]:
    async def run() -> Optional[float]:
        async with _async_client_over(broker) as client:
            await example.main(client, session_file)
            return client.refresh_expires_at

    return asyncio.run(run())


@pytest.fixture(
    params=[
        pytest.param(("sync_quickstart", _run_sync), id="sync"),
        pytest.param(("async_quickstart", _run_async), id="async"),
    ]
)
def run_quickstart(
    request: pytest.FixtureRequest, load_example: _LoadExample
) -> _RunQuickstart:
    """Run one quickstart's ``main`` over the broker; return the session end."""
    name, runner = request.param
    return functools.partial(runner, load_example(name))


def test_a_quickstart_restores_the_stored_session(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    run_quickstart: _RunQuickstart,
) -> None:
    # given — the session the login example stored in an earlier process
    session_file = _stored_session(load_example, broker, tmp_path)
    stored = json.loads(session_file.read_text(encoding=_ENCODING))
    broker.on("GET", _PORTFOLIOS, json=[_PORTFOLIO])
    capsys.readouterr()

    # when
    restored_end = run_quickstart(broker, session_file)

    # then — no refresh was needed, and the session's end came along
    assert len(broker.oauth.issued) == 1
    assert restored_end == stored["session_ends_at"]
    last_request = broker.api_requests()[-1]
    assert last_request.headers["Authorization"] == f"Bearer {stored['access_token']}"
    assert capsys.readouterr().out == "1 portfolio(s) reachable\n"


def test_a_quickstart_writes_back_the_pair_a_refresh_rotates(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    run_quickstart: _RunQuickstart,
) -> None:
    # given — a stored session whose access token has expired since
    session_file = _stored_session(load_example, broker, tmp_path)
    _expire_the_access_token(session_file)
    broker.on("GET", _PORTFOLIOS, json=[_PORTFOLIO])
    capsys.readouterr()

    # when
    session_end = run_quickstart(broker, session_file)

    # then — the client refreshed with the stored refresh token
    login, rotated = broker.oauth.issued
    refresh = broker.oauth.forms()[-1]
    assert refresh["grant_type"] == "refresh_token"
    assert refresh["refresh_token"] == login.refresh_token

    # and the store holds the rotated pair, so the next process still signs in
    stored = json.loads(session_file.read_text(encoding=_ENCODING))
    assert stored["access_token"] == rotated.access_token
    assert stored["refresh_token"] == rotated.refresh_token
    assert stored["session_ends_at"] == session_end
    assert [path.name for path in tmp_path.iterdir()] == [session_file.name]
    last_request = broker.api_requests()[-1]
    assert last_request.headers["Authorization"] == f"Bearer {rotated.access_token}"
    assert capsys.readouterr().out == "1 portfolio(s) reachable\n"

    # and the next process restores the written pair without refreshing again
    run_quickstart(broker, session_file)
    assert len(broker.oauth.issued) == 2


def test_a_quickstart_reports_a_refusal_by_class(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    run_quickstart: _RunQuickstart,
) -> None:
    # given — the API refuses the portfolios request
    session_file = _stored_session(load_example, broker, tmp_path)
    broker.on("GET", _PORTFOLIOS, status=404, json=_NOT_FOUND)
    capsys.readouterr()

    # when
    run_quickstart(broker, session_file)

    # then — the class is named; the server's wording is not echoed
    assert capsys.readouterr().out == "The API refused the request: NotFoundError\n"


def test_finish_login_stops_when_the_session_cannot_be_kept(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # given — a session file whose directory does not exist
    example = load_example("application_owned_pkce")
    login = example.start_login(
        _ENDPOINTS, client_id=_CLIENT_ID, redirect_uri=_REDIRECT_URI
    )
    session_file = tmp_path / "absent" / "session.json"

    # when / then — the login is not reported as a success
    with (
        _client_over(broker) as client,
        pytest.raises(SystemExit, match="not saved.*log in again"),
    ):
        example.finish_login(
            client,
            login,
            callback_url=f"{_REDIRECT_URI}?code={_CODE}&state={login.state}",
            session_file=session_file,
        )
    assert broker.api_requests() == []
    assert capsys.readouterr().out == ""


@_POSIX_PERMISSIONS
@pytest.mark.parametrize(
    ("status", "body"),
    [
        pytest.param(200, [_PORTFOLIO], id="read-succeeds"),
        pytest.param(404, _NOT_FOUND, id="read-refused"),
    ],
)
def test_a_quickstart_stops_when_the_rotated_pair_cannot_be_kept(
    load_example: _LoadExample,
    broker: FakeBroker,
    tmp_path: pathlib.Path,
    capsys: pytest.CaptureFixture[str],
    run_quickstart: _RunQuickstart,
    status: int,
    body: object,
) -> None:
    # given — an expired access token, and a store that can no longer be written
    session_file = _stored_session(load_example, broker, tmp_path)
    _expire_the_access_token(session_file)
    before = session_file.read_text(encoding=_ENCODING)
    broker.on("GET", _PORTFOLIOS, status=status, json=body)
    capsys.readouterr()
    tmp_path.chmod(_READ_ONLY_DIRECTORY)

    # when / then — the refresh spent the stored refresh token, and the run says so
    try:
        with pytest.raises(SystemExit, match="not saved.*log in again"):
            run_quickstart(broker, session_file)
    finally:
        tmp_path.chmod(_PRIVATE_DIRECTORY)
    assert broker.oauth.forms()[-1]["grant_type"] == "refresh_token"
    assert session_file.read_text(encoding=_ENCODING) == before
    assert [path.name for path in tmp_path.iterdir()] == [session_file.name]
    assert capsys.readouterr().out == ""
