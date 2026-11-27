"""An application runs the OAuth flow on public SDK names alone."""

import secrets
import subprocess
import sys
import textwrap
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from smartbroker_plus_sdk import (
    AuthEndpoints,
    Environment,
    SmartbrokerClient,
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
    resolve_environment,
)

_CLIENT_ID = "example-app"
_REDIRECT_URI = "https://app.example.com/oauth/callback"
_CODE_CHALLENGE = (
    "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"  # pragma: allowlist secret
)
_CODE = "code-from-the-callback"
_ACCESS = "access-issued-by-exchange"
_REFRESH = "refresh-issued-by-exchange"
_ENCODING = "utf-8"
_SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60

_TokenForm = dict[str, list[str]]


class TestBuildAuthorizeUrl:
    def test_targets_the_authorize_endpoint_of_the_given_realm(self) -> None:
        # given
        endpoints = resolve_environment(Environment.PROD)

        # when
        url = build_authorize_url(
            endpoints,
            client_id=_CLIENT_ID,
            redirect_uri=_REDIRECT_URI,
            code_challenge=_CODE_CHALLENGE,
            state="the-state",
        )

        # then
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == (
            f"{endpoints.auth_url}/protocol/openid-connect/auth"
        )
        assert parse_qs(parts.query) == {
            "response_type": ["code"],
            "client_id": [_CLIENT_ID],
            "redirect_uri": [_REDIRECT_URI],
            "code_challenge": [_CODE_CHALLENGE],
            "code_challenge_method": ["S256"],
            "state": ["the-state"],
            "scope": ["openid"],
        }

    def test_everything_after_the_endpoints_is_keyword_only(self) -> None:
        # given — called the way a caller ignoring the signature would
        untyped_builder: Callable[..., str] = build_authorize_url
        endpoints = resolve_environment(Environment.SAND)

        # when / then
        with pytest.raises(TypeError):
            untyped_builder(endpoints, _CLIENT_ID, _REDIRECT_URI, "challenge", "state")


def _fake_authorization_server(
    endpoints: AuthEndpoints,
    token_forms: list[_TokenForm],
    api_authorizations: list[str],
) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == endpoints.token_url:
            token_forms.append(parse_qs(request.content.decode(_ENCODING)))
            return httpx.Response(
                200,
                json={
                    "access_token": _ACCESS,
                    "refresh_token": _REFRESH,
                    "expires_in": 300,
                    "refresh_expires_in": _SESSION_LIFETIME_SECONDS,
                    "token_type": "Bearer",
                },
            )
        api_authorizations.append(request.headers.get("Authorization", ""))
        return httpx.Response(200)

    return httpx.MockTransport(handle)


def test_an_application_runs_the_flow_with_its_own_store() -> None:
    # given — an application with its own token store and HTTP stack
    endpoints = resolve_environment(Environment.SAND)
    token_forms: list[_TokenForm] = []
    api_authorizations: list[str] = []
    transport = _fake_authorization_server(endpoints, token_forms, api_authorizations)
    store: dict[str, object] = {}

    # when — it sends the user to the authorize URL it built
    verifier = generate_code_verifier()
    state = secrets.token_urlsafe()
    authorize_url = build_authorize_url(
        endpoints,
        client_id=_CLIENT_ID,
        redirect_uri=_REDIRECT_URI,
        code_challenge=generate_code_challenge(verifier),
        state=state,
    )
    sent_state = parse_qs(urlsplit(authorize_url).query)["state"][0]

    # and its redirect handler validates the callback itself
    callback = parse_qs(
        urlsplit(f"{_REDIRECT_URI}?code={_CODE}&state={sent_state}").query
    )
    assert secrets.compare_digest(callback["state"][0], state)

    # and the SDK exchanges the code, the application persisting what it issues
    with (
        httpx.Client(base_url=endpoints.api_base_url, transport=transport) as http,
        SmartbrokerClient(
            base_url=endpoints.api_base_url,
            token_url=endpoints.token_url,
            client_id=_CLIENT_ID,
            httpx_client=http,
        ) as client,
    ):
        client.register_credentials_hook(
            lambda access, refresh, expires_in: store.update(
                access=access, refresh=refresh, expires_in=expires_in
            )
        )
        client.exchange_authorization_code(
            code=callback["code"][0],
            redirect_uri=_REDIRECT_URI,
            code_verifier=verifier,
        )
        store["refresh_expires_at"] = client.refresh_expires_at

    # then — a later process restores the session from the store alone
    stored_end = store["refresh_expires_at"]
    with (
        httpx.Client(base_url=endpoints.api_base_url, transport=transport) as http,
        SmartbrokerClient(
            base_url=endpoints.api_base_url,
            token_url=endpoints.token_url,
            client_id=_CLIENT_ID,
            httpx_client=http,
        ) as restored,
    ):
        restored.set_credentials(
            access_token=str(store["access"]),
            refresh_token=str(store["refresh"]),
            expires_in=float(str(store["expires_in"])),
            refresh_expires_at=stored_end if isinstance(stored_end, float) else None,
        )
        restored.health.check()

    assert token_forms[0]["code"] == [_CODE]
    assert token_forms[0]["code_verifier"] == [verifier]
    assert token_forms[0]["redirect_uri"] == [_REDIRECT_URI]
    assert store["access"] == _ACCESS and store["refresh"] == _REFRESH
    assert api_authorizations == [f"Bearer {_ACCESS}"]


_ISOLATION_SOURCE = """
    import sys

    from smartbroker_plus_sdk import (
        Environment,
        SmartbrokerClient,
        build_authorize_url,
        generate_code_challenge,
        generate_code_verifier,
        resolve_environment,
    )

    endpoints = resolve_environment(Environment.SAND)
    build_authorize_url(
        endpoints,
        client_id="example-app",
        redirect_uri="https://app.example.com/oauth/callback",
        code_challenge=generate_code_challenge(generate_code_verifier()),
        state="state",
    )
    client = SmartbrokerClient(
        base_url=endpoints.api_base_url,
        token_url=endpoints.token_url,
        client_id="example-app",
    )
    client.set_credentials(access_token="a", refresh_token="r", expires_in=300)
    client.close()

    cli = "smartbroker_plus_sdk._cli"
    for name in sorted(sys.modules):
        if name == cli or name.startswith(cli + "."):
            print(name)
    """
_ISOLATION_PROBE = textwrap.dedent(_ISOLATION_SOURCE)


def test_the_application_flow_never_loads_the_cli() -> None:
    # given — a fresh interpreter, because this test suite itself imports the CLI
    # when
    result = subprocess.run(
        [sys.executable, "-c", _ISOLATION_PROBE],
        capture_output=True,
        text=True,
        encoding=_ENCODING,
        errors="replace",
        check=False,
    )

    # then — matched as the package or a dotted child: "_client" also starts with "_cli"
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""
