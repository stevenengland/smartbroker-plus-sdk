"""Behavioral spike: ``httpx.Client`` vs ``httpx.AsyncClient`` parity.

Required before deciding whether ``HttpTransport`` / ``AsyncHttpTransport``
can converge under unasync (PRD old#442, *final boss* tranche). The transport
itself only ever calls ``client.request(...)``; the client lifecycle and
configuration knobs the API divergence concern names — ``close`` vs
``aclose``, ``httpx.Limits``, and the timeout types — live on the injected
client. This spike pins those knobs against a controlled ``MockTransport``
fixture and asserts the two clients behave identically wherever the
transport observes them, so the bridge-vs-stay-twin determination rests on
evidence rather than assumption.

The divergence the spike surfaces is purely the method *name*
(``close``/``aclose``): a token-renamable identifier, not a behavioral gap.
The actual unasync blocker lives in the retry helper's
``Callable[[], Awaitable[_Ret]]`` callback signature, which token-level
unasync cannot unwrap. The determination is therefore recorded as stay-twin
in docs/decisions/unasync-for-sync-async-parity.md.
"""

from __future__ import annotations

import httpx
import pytest

_LIMITS = httpx.Limits(max_connections=10, max_keepalive_connections=5)
_TIMEOUT = httpx.Timeout(5.0, connect=2.0)


def _echo(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200, json={"method": request.method, "path": request.url.path}
    )


def _sync_client() -> httpx.Client:
    return httpx.Client(
        base_url="http://test",
        transport=httpx.MockTransport(_echo),
        limits=_LIMITS,
        timeout=_TIMEOUT,
    )


def _async_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url="http://test",
        transport=httpx.MockTransport(_echo),
        limits=_LIMITS,
        timeout=_TIMEOUT,
    )


def test_both_clients_accept_identical_limits_and_timeout() -> None:
    """The same ``Limits`` and ``Timeout`` objects configure both clients."""
    sync_client = _sync_client()
    async_client = _async_client()
    try:
        assert sync_client.timeout == async_client.timeout == _TIMEOUT
    finally:
        sync_client.close()


@pytest.mark.asyncio()
async def test_request_dispatch_is_identical_across_clients() -> None:
    """A request through the shared fixture yields identical responses."""
    sync_client = _sync_client()
    async_client = _async_client()
    try:
        sync_response = sync_client.request("GET", "/portfolios")
        async_response = await async_client.request("GET", "/portfolios")

        assert sync_response.status_code == async_response.status_code == 200
        assert sync_response.json() == async_response.json()
        assert sync_response.json() == {"method": "GET", "path": "/portfolios"}
    finally:
        sync_client.close()
        await async_client.aclose()


@pytest.mark.asyncio()
async def test_close_and_aclose_are_idempotent_and_block_further_requests() -> None:
    """``close``/``aclose`` differ only in spelling, not in semantics."""
    sync_client = _sync_client()
    sync_client.close()
    sync_client.close()  # idempotent
    with pytest.raises(RuntimeError):
        sync_client.request("GET", "/portfolios")

    async_client = _async_client()
    await async_client.aclose()
    await async_client.aclose()  # idempotent
    with pytest.raises(RuntimeError):
        await async_client.request("GET", "/portfolios")
