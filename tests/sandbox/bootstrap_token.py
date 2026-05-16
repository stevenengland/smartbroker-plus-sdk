"""Sandbox PKCE bootstrap helper.

Thin sandbox-guarded wrapper around the same auth flow as ``sbplus auth
login``. Enforces the ``.sand.`` URL safety check and the
``SB_SANDBOX_*`` env-var contract, then writes tokens to the unified
SDK cache (the same path the CLI uses). Subsequent sandbox test runs
read from that cache; running the CLI ``sbplus auth login --env=sand``
satisfies the same need.

Usage::

    python tests/sandbox/bootstrap_token.py

Required env vars (loaded from .env.sandbox or the environment):
    SB_SANDBOX_BASE_URL       — sandbox API base URL (must contain `.sand.`)
    SB_SANDBOX_CLIENT_ID      — OAuth2 client ID

Optional env vars:
    SB_SANDBOX_ENV            — environment name; defaults to 'sand'
    SB_SANDBOX_AUTH_BASE_URL  — auth base URL override (escape hatch)
    SB_SANDBOX_CLIENT_SECRET  — OAuth2 client secret; prompts if absent
    SB_SANDBOX_REDIRECT_URI   — OAuth2 redirect URI; defaults to http://127.0.0.1:8765/callback
"""

from __future__ import annotations

import dataclasses
import getpass
import os
import sys
import time
from pathlib import Path
from typing import Optional

import httpx

from smartbroker_plus_sdk import CachedToken, FileTokenCache, SmartbrokerClient
from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._auth._environments import Environment, resolve
from smartbroker_plus_sdk._auth._token_cache._path_resolver import resolve_cache_dir
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._client import SmartbrokerClient

_DEFAULT_REDIRECT_URI = "http://127.0.0.1:8765/callback"
_REQUIRED_ENV_VARS = ("SB_SANDBOX_CLIENT_ID",)


def validate_env_vars(env: Optional[dict[str, str]] = None) -> None:
    """Abort if required sandbox env vars are unset.

    Args:
        env: Environment mapping to check; defaults to os.environ.

    Raises:
        SystemExit: With a clear message naming the missing variable.
    """
    if env is None:
        env = dict(os.environ)
    for var in _REQUIRED_ENV_VARS:
        if not env.get(var):
            sys.exit(f"Error: {var} is not set. Export it or add it to .env.sandbox.")


def check_sand_guard(base_url: str) -> None:
    """Abort if the base URL does not contain the '.sand.' safety marker.

    Args:
        base_url: The sandbox base URL to validate.

    Raises:
        SystemExit: With a clear message when the guard fails.
    """
    if ".sand." not in base_url:
        sys.exit(
            f"Error: SB_SANDBOX_BASE_URL {base_url!r} does not contain '.sand.'. "
            "Refusing to run PKCE flow against a non-sandbox environment."
        )


def bootstrap(
    base_url: str,
    client_id: str,
    client_secret: str,
    auth_url: str,
    token_url: str,
    redirect_uri: str,
    cache_dir: Path,
) -> None:
    """Run the PKCE browser flow and persist tokens to the sandbox cache.

    Args:
        base_url: Sandbox API base URL.
        client_id: OAuth2 client ID.
        client_secret: OAuth2 client secret.
        auth_url: Realm URL used as the auth base for building the authorize URL.
        token_url: Full token endpoint URL.
        redirect_uri: OAuth2 redirect URI (must match the registered callback).
        cache_dir: Directory for the FileTokenCache (sandbox-scoped).
    """
    cache_key = f"{base_url}|{client_id}"

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()

    auth_full_url = build_authorize_url(
        auth_base=auth_url,
        client_id=client_id,
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    print("Opening browser for sandbox authentication...")
    code = wait_for_authorization_code(
        redirect_uri=redirect_uri,
        state=state,
        auth_url=auth_full_url,
    )

    httpx_client = httpx.Client(base_url=base_url)
    client = SmartbrokerClient(
        base_url=base_url,
        token_url=token_url,
        client_id=client_id,
        client_secret=client_secret,
        httpx_client=httpx_client,
    )
    token_response = client.exchange_authorization_code(
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=verifier,
    )

    cache = FileTokenCache(cache_dir)
    _persist_bootstrap_token(
        cache,
        cache_key,
        access_token=token_response.access_token,
        refresh_token=token_response.refresh_token or "",
        expires_in=token_response.expires_in,
        client_secret=client_secret,
    )

    print(f"Bootstrap complete. Tokens cached at {cache_dir / 'tokens.json'}")


def _persist_bootstrap_token(
    cache: FileTokenCache,
    cache_key: str,
    *,
    access_token: str,
    refresh_token: str,
    expires_in: float,
    client_secret: str = "",
) -> None:
    """Persist freshly-bootstrapped tokens, preserving any nested 2FA.

    Re-running PKCE rotates the bearer pair but does not invalidate a
    previously-approved 2FA snapshot — the token-service objects are
    independent. Merging onto an existing entry keeps subsequent sandbox
    operations from re-prompting for push approval; ``load_sandbox_two_factor_token``
    will evict the 2FA on its own if status drifts or it expires.

    Args:
        cache: File-backed bearer cache.
        cache_key: Bearer cache key (``base_url|client_id``).
        access_token: Freshly minted access token from the token exchange.
        refresh_token: Freshly minted refresh token, or empty string when
            the server omitted one.
        expires_in: Seconds until ``access_token`` expires.
        client_secret: OAuth2 client secret used during the exchange.
            Persisted so the CLI's later refresh path (which loads this
            same cache entry) can authenticate against the confidential
            client; without it the refresh POST hits Keycloak with an
            empty secret and returns ``unauthorized_client``.
    """
    expires_at = time.time() + expires_in
    stored_secret = client_secret or None
    existing = cache.load(cache_key)
    if existing is None:
        token = CachedToken(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            client_secret=stored_secret,
        )
    else:
        token = dataclasses.replace(
            existing,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            client_secret=stored_secret or existing.client_secret,
        )
    cache.save(cache_key, token)


def _read_client_secret(env: dict[str, str]) -> str:
    """Return SB_SANDBOX_CLIENT_SECRET from env or prompt interactively.

    Args:
        env: Environment mapping to read from.

    Returns:
        The client secret string.
    """
    secret = env.get("SB_SANDBOX_CLIENT_SECRET", "")
    if secret:
        return secret
    return getpass.getpass("Client secret: ")


def _load_env_file(env_file: Path, env: dict[str, str]) -> None:
    for line in env_file.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, _, val = stripped.partition("=")
        env.setdefault(key.strip(), val.strip())


def _run_from_env(
    env: Optional[dict[str, str]] = None,
    cache_dir: Optional[Path] = None,
) -> None:
    """Entry point: read config from environment and run bootstrap."""
    if env is None:
        env = dict(os.environ)
        env_file = Path(__file__).parent.parent.parent / ".env.sandbox"
        if env_file.exists():
            _load_env_file(env_file, env)

    validate_env_vars(env)

    base_url = env.get("SB_SANDBOX_BASE_URL", "")
    check_sand_guard(base_url)

    env_name = env.get("SB_SANDBOX_ENV", "sand")
    override_auth_base = env.get("SB_SANDBOX_AUTH_BASE_URL") or None
    endpoints = resolve(Environment(env_name), override_auth_base=override_auth_base)

    client_secret = _read_client_secret(env)

    bootstrap(
        base_url=base_url,
        client_id=env["SB_SANDBOX_CLIENT_ID"],
        client_secret=client_secret,
        auth_url=endpoints.auth_url,
        token_url=endpoints.token_url,
        redirect_uri=env.get("SB_SANDBOX_REDIRECT_URI", _DEFAULT_REDIRECT_URI),
        cache_dir=resolve_cache_dir() if cache_dir is None else cache_dir,
    )


if __name__ == "__main__":
    _run_from_env()
