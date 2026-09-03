# Programmatic 2FA Tokens

Order-modifying endpoints require an `X-2fa-Token` header carrying an
**approved** 2FA token. `TwoFactorTokenSource` and its async twin
`AsyncTwoFactorTokenSource` own that token's lifecycle: they read it from
the token cache, refresh it before it goes stale, and mint a fresh one —
with a device approval — when there is nothing usable to refresh.

This guide covers the programmatic source. For the CLI's own `sbplus auth
2fa` commands, see [development.md](development.md#2fa-token-lifecycle).

## Wiring the source into a client

```python
from smartbroker_plus_sdk import (
    FileTokenCache,
    SmartbrokerClient,
    TwoFactorClient,
    TwoFactorTokenSource,
    resolve_cache_dir,
)

client = SmartbrokerClient(...)
source = TwoFactorTokenSource(
    client=TwoFactorClient(...),
    cache=FileTokenCache(resolve_cache_dir()),
    cache_key=f"{base_url}|{client_id}",
)
client.set_two_factor_source(source.get)
```

`resolve_cache_dir()` returns the same directory the `sbplus auth` commands
write to, and `{base_url}|{client_id}` is the key they store entries under —
the credential's alias is deliberately not part of it. With both halves
matching, a token minted on the CLI is the one this source serves; with any
other key the source addresses a different row and mints its own.

The guarded transport calls `source.get(bearer_token)` per request while
building headers. Without a source installed it falls back to minting a
token per request, which asks for a device approval every time.

## Cache-first by default

`get()` decides between three branches:

| Cached 2FA state | Branch |
|---|---|
| `APPROVED`, more than 300 seconds of lifetime left | return the cached ID |
| `APPROVED`, **300 seconds or fewer** left | refresh via `PATCH` |
| absent, `PENDING`, or any other status | mint a fresh token |

The boundary is inclusive: a token with *exactly* 300 seconds remaining
refreshes rather than being served from the cache. The threshold itself is
internal — there is no public constant, and no way to configure it.

Because the cached token is returned unchanged while it is comfortably
fresh, calling `get()` more often does not rotate it and issues no network
request.

## Forcing a refresh

Pass `force_refresh=True` when you want rotation *now* — a daemon
heartbeat advancing the persisted refresh chain, for example — rather than
whatever the remaining lifetime implies:

```python
token_id = source.get(bearer_token, force_refresh=True)
```

The option is keyword-only and defaults to `False`, so existing callers
are unaffected: omitted or `False`, `get()` performs no refresh or mint
I/O on a fresh cached token.

What forcing does is narrow and worth stating precisely. It **bypasses
only the cached-return branch**. Everything downstream is the ordinary
refresh lifecycle:

- A successful `PATCH` returns the rotated ID and persists it into the
  same cache entry.
- A `404`, or a refreshed token that carries no ID, falls back to minting
  — which means a device approval in interactive mode.
- A `401` surfaces as `TwoFactorAuthFailedError`.
- With `interactive=False`, a fallback that reaches the mint branch raises
  `InteractiveApprovalRequired` instead of blocking for approval.
- `on_pending` fires exactly once when a device push has been requested,
  which for a forced call means the refresh-to-mint fallback only — never
  on a pure refresh.

So `force_refresh=True` is an **attempt** at a refresh, not a promise that
`PATCH` succeeds. Code that forces a refresh must be prepared for the mint
fallback, and headless code must handle `InteractiveApprovalRequired`.

Forcing is rejected outright when the source was constructed with
`pre_approved_token_id`: that mode promises to touch neither the cache nor
the token-service, so the combination raises `TwoFactorError` with cause
`TwoFactorCause.INVALID_ARGUMENT` before any I/O happens.

```python
from smartbroker_plus_sdk.exceptions import TwoFactorCause, TwoFactorError

try:
    source.get(bearer_token, force_refresh=True)
except TwoFactorError as exc:
    if exc.cause is TwoFactorCause.INVALID_ARGUMENT:
        ...  # pre-approved sources cannot rotate
```

## Concurrency is the caller's problem

The vendor's `PATCH` **invalidates the prior approved token**. Two forced
refreshes racing on the same cache key therefore fight: the second one
rotates away the token the first is about to hand to a guarded request.

The source adds no lock — not per instance, not per cache key, not across
processes. Callers sharing a cache key must serialize their forced calls
themselves.

The cache's atomic file replacement is not a substitute. It guarantees
that a reader never sees a half-written file; it does not order, coalesce
or serialize the refresh operations that write it.

## Non-interactive use

Set `interactive=False` for headless consumers. Cache hits and successful
refreshes are unaffected; only reaching the mint branch raises
`InteractiveApprovalRequired`, so a daemon fails with a typed error rather
than blocking forever on an approval nobody is there to give.
