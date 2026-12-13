# 2FA CLI and Token Lifecycle

**PRD:** old#207  
**Status:** superseded in 1.0 by
[`mfa-migration-away-from-token-service.md`](mfa-migration-away-from-token-service.md)

> **Superseded.** The vendor moved the second factor into the login flow and
> retired the token-service. Release 1.0 (PRD old#833) deleted the lifecycle
> described here: the 2FA clients and token sources, the nested cache record,
> the 401 cascade on guarded endpoints, `sbplus auth 2fa` and `--2fa-token`.
> The login session now authorises orders on its own; its fixed end is
> recorded in
> [`absolute-session-lifetime-from-the-token-endpoint.md`](absolute-session-lifetime-from-the-token-endpoint.md).
> The locked choices below are kept as history.

---

## Context

Smartbroker+ guarded endpoints (order create, modify) require an `X-2FA-Token` header
alongside the OAuth2 bearer token. The 2FA token is minted by `POST
/token-service/api/v1/`, starts `PENDING`, and must reach `APPROVED` (via the approval
window) before it can be used. Tokens expire in roughly 30 minutes.

Without persistent caching, every automated SDK call would mint a new token and stall
waiting for approval — an unacceptable user experience for programmatic flows. Without a
CLI escape hatch, human operators have no way to pre-approve a token before running a
script.

---

## Locked choices

### 1. Nested optional storage on `CachedToken`

`CachedTwoFactorToken` is stored as `CachedToken.two_factor: Optional[CachedTwoFactorToken]`,
not as flat fields promoted onto `CachedToken` itself.

This keeps the bearer and 2FA token lifecycle coupled under a single cache file and a
single cache key. A flat expansion would have required either a new parallel cache entry
or a schema migration that touched the bearer fields.

### 2. Safety margin: 5 minutes for 2FA, 60 seconds for bearer

`TwoFactorTokenSource` (and its async counterpart) treats a 2FA token as stale when
`exp - now <= 300 s`. The boundary is inclusive — a token with exactly 300 seconds left
refreshes — because the source serves from cache only while `exp - now > 300 s`. The
bearer safety margin remains 60 s, defined separately in `_cached_token.py`.

Five minutes was chosen to provide enough runway for the approval step to complete before
the token would be used on a guarded call. The asymmetry (5 min vs 60 s) reflects the
different use-patterns: 2FA tokens are polled through an approval flow, while bearers are
refreshed in the background.

The threshold stays private: there is no public constant and no per-source override. A
caller that needs rotation independently of remaining lifetime passes
`get(..., force_refresh=True)`, which bypasses the cached-return branch and enters this
same refresh path. It is additive — the option is keyword-only and defaults to `False`,
so the lifecycle above is unchanged for every existing caller. Forcing does not promise a
successful `PATCH`; the 404 and empty-result mint fallbacks still apply, and combining it
with `pre_approved_token_id` raises `TwoFactorError` with cause `INVALID_ARGUMENT` before
any I/O. See `docs/two_factor_tokens.md` (removed with the 2FA surface in 1.0).

### 3. Cascade order on 401 at guarded endpoints

`cascade_two_factor_request` (sync) and `async_cascade_two_factor_request` (async) apply
this decision flow:

1. Attempt the guarded request.
2. On `401 AuthenticationError`: check whether the cached bearer is outside its 60-second
   safety margin.
   - **If stale** → raise `TwoFactorAuthFailedError` immediately. The bearer should have
     been refreshed by the OAuth layer before reaching this point; stale-bearer 401s are
     not retried here.
   - **If fresh** → force a bearer refresh, then retry the request exactly once. If the
     retry still returns 401, raise `TwoFactorAuthFailedError`.

This order ensures that a transient bearer invalidation (e.g. token rotation) is healed
automatically without masking a genuine 2FA token failure.

### 4. SDK vs CLI split

`TwoFactorTokenSource` / `AsyncTwoFactorTokenSource` own the automated, cache-first 2FA
lifecycle used by transport-layer guards. They are intended for programmatic flows that
must never block on an approval prompt.

`sbplus auth 2fa create | status | refresh` are the human-operator commands. `create`
starts the approval flow and optionally polls (`--wait`); `status` inspects the cached
state; `refresh` PATCHes the existing token. The interactive recovery prompt on
`TwoFactorAuthFailedError` is the bridge for interactive sessions.

### 5. Public-surface graduation through `.account`

`TwoFactorAuthFailedError`, `TwoFactorTokenSource`, and `AsyncTwoFactorTokenSource` are
exported from `smartbroker_plus_sdk.account`, consistent with the existing convention that
public domain types graduate through a curated sub-namespace. No new `.auth` sub-namespace
was created.

---

## Alternatives considered

**Flat field expansion on `CachedToken`** — adding `two_factor_id`, `two_factor_exp`, etc.
at the top level. Rejected: would have mixed bearer and 2FA fields in an unqualified blob,
making the schema harder to version.

**Separate 2FA-only cache file** — a dedicated JSON file keyed by profile. Rejected: a
second cache file introduces a second source of truth; expiry of the bearer could desync
with the 2FA entry, and the file would need its own resolution logic.

**Eager mint on every CLI command** — always creating a fresh 2FA token at invocation
time. Rejected: causes unnecessary app-approval interruptions for non-guarded calls and
makes batch scripting unusable without a persistent approval session.

---

## Rationale

The overarching invariant is: **automated flows must never block on an approval prompt;
human operators opt in explicitly via the CLI.** The nested-optional storage shape keeps
the two token lifetimes coupled without a separate persistence layer. The 5-minute safety
margin ensures the cache-first source always hands the transport a token with enough
runway to reach the guarded endpoint. The cascade order recovers from bearer rotation
without masking 2FA failures. And the SDK/CLI split lets programmatic consumers ignore
the manual lifecycle entirely while giving human operators full control.
