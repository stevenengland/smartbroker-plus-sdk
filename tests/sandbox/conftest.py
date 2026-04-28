from __future__ import annotations

import time
from pathlib import Path
import os
from typing import Generator

import httpx
import pytest

from smartbroker_plus_sdk import FileTokenCache, SmartbrokerClient

_ENV_FILE = Path(__file__).parent.parent.parent / ".env.sandbox"
_ALLOW_NON_SAND_KEY = "SB_SANDBOX_ALLOW_NON_SAND"
_ALLOW_NON_SAND_VALUE = "yes-i-know"
_TIERS = frozenset({"reachability", "readonly", "mutating"})
_SANDBOX_CACHE_DIR = Path(__file__).parent / ".cache"
_TOKEN_URL_SUFFIX = "/protocol/openid-connect/token"

_env_absent = not _ENV_FILE.exists()
_sandbox_env: dict[str, str] = {}


def _read_env_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, _, val = stripped.partition("=")
        result[key.strip()] = val.strip()
    return result


if not _env_absent:
    _sandbox_env = _read_env_file(_ENV_FILE)
    for env_key, env_val in _sandbox_env.items():
        os.environ.setdefault(env_key, env_val)


def pytest_configure(config: pytest.Config) -> None:
    if _env_absent:
        return
    base_url = _sandbox_env.get("SB_SANDBOX_BASE_URL", "")
    if base_url and ".sand." not in base_url:
        allow = os.environ.get(_ALLOW_NON_SAND_KEY, "")
        if allow != _ALLOW_NON_SAND_VALUE:
            pytest.exit(
                f"Sandbox base URL does not contain '.sand.' ({base_url!r}). "
                f"Set {_ALLOW_NON_SAND_KEY}={_ALLOW_NON_SAND_VALUE} to bypass.",
                returncode=1,
            )


def _sandbox_tier(parts: tuple[str, ...]) -> str | None:
    if len(parts) >= 2 and parts[0] in _TIERS:
        return parts[0]
    return None


def _apply_sandbox_markers(item: pytest.Item, tier: str | None) -> None:
    if tier is not None:
        item.add_marker(getattr(pytest.mark, f"sandbox_{tier}"))
    if _env_absent:
        item.add_marker(pytest.mark.skip(reason="no .env.sandbox file"))
        return
    item.add_marker(pytest.mark.timeout(60))
    item.add_marker(
        pytest.mark.flaky(
            reruns=1,
            only_rerun=["ReadError", "ConnectError", "ReadTimeout"],
        )
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    sandbox_root = Path(__file__).parent
    for item in items:
        try:
            rel = Path(item.fspath).relative_to(sandbox_root)
        except ValueError:
            continue
        _apply_sandbox_markers(item, _sandbox_tier(rel.parts))


@pytest.fixture(scope="session")
def sandbox_client() -> Generator[SmartbrokerClient, None, None]:
    """Session-scoped SmartbrokerClient seeded from the sandbox token cache.

    Skips with a clear message when the cache file is absent — run
    ``python tests/sandbox/bootstrap_token.py`` first to populate it.
    """
    base_url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    client_id = os.environ.get("SB_SANDBOX_CLIENT_ID", "")
    auth_base_url = os.environ.get("SB_SANDBOX_AUTH_BASE_URL") or base_url

    cache = FileTokenCache(_SANDBOX_CACHE_DIR)
    cache_key = f"{base_url}|{client_id}"
    cached = cache.load(cache_key)
    if cached is None:
        pytest.skip(
            "Sandbox token cache is empty. "
            "Run 'python tests/sandbox/bootstrap_token.py' to bootstrap."
        )

    token_url = f"{auth_base_url}{_TOKEN_URL_SUFFIX}"
    client_secret = os.environ.get("SB_SANDBOX_CLIENT_SECRET", "")

    httpx_client = httpx.Client(base_url=base_url)
    client = SmartbrokerClient(
        base_url=base_url,
        token_url=token_url,
        client_id=client_id,
        client_secret=client_secret,
        httpx_client=httpx_client,
    )
    expires_in = max(cached.expires_at - time.time(), 0)
    client.set_credentials(
        access_token=cached.access_token,
        refresh_token=cached.refresh_token,
        expires_in=expires_in,
    )
    yield client
    httpx_client.close()
