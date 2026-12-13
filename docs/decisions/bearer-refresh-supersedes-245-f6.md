# Bearer Refresh Supersedes PRD old#245 Finding F6

**PRD:** old#337  
**Status:** superseded in 1.0 by
[`absolute-session-lifetime-from-the-token-endpoint.md`](absolute-session-lifetime-from-the-token-endpoint.md)

> **Superseded.** The resolver this record changes, `resolve_two_factor_source`,
> was deleted with the rest of the 2FA surface in 1.0 (PRD old#833). There is no
> 2FA token left to pair with a bearer: the shared bearer transport refreshes
> the access token inside its 60-second safety margin for every resource, and
> a rejected refresh surfaces as `SessionInvalidError`, which the CLI maps to
> exit code 11 ("Session Expired"). The decision below is kept as history.

---

## Context

PRD old#245 finding F6 (commit `848ff3c`) added a bearer-expiry pre-check to
`resolve_two_factor_source`. Before F6, an `APPROVED` 2FA token paired with an
expired bearer slipped through the resolver and deferred the auth failure to the
HTTP layer, surfacing an opaque `401` instead of the documented
`TWO_FACTOR_MISSING_POINTER` message. F6 made the resolver check bearer expiry
first and raise `NotConfiguredError` immediately, so the operator saw a clear,
actionable message rather than a deferred transport error.

PRD old#337 reverses that pre-check. A 2FA-gated CLI command run with an expired
bearer but a still-valid `APPROVED` 2FA token should not bail — it should
transparently refresh the bearer in place and proceed. The shared
bearer-refresh helper (`_cli/_refresh_bearer.py`) performs the OAuth
refresh-token exchange and persists the renewed `CachedToken` under the same
cache key, preserving the nested `two_factor` snapshot verbatim. The resolver
calls the helper instead of raising the pointer.

---

## Decision

The F6 bearer-expiry pre-check is removed from `resolve_two_factor_source`. The
resolver now refreshes an expired bearer in place when the cached 2FA token is
`APPROVED`, rather than failing with `TWO_FACTOR_MISSING_POINTER`.

The failure-mode clarity that F6 was designed to preserve — never letting an
auth failure degrade into an opaque transport-layer `401` — is now carried by
the typed `RefreshTokenExpiredError`. When the refresh genuinely cannot proceed
(the OAuth server rejects the refresh token with `invalid_grant`), the helper
raises `RefreshTokenExpiredError`, which propagates unchanged through the
resolver and is routed by `cli_error_handler` to a clear "Session Expired"
message. The typed exception supersedes the old expiry gate: it is a stronger
signal than F6's pre-check because it distinguishes a recoverable expiry (silently
healed) from an unrecoverable one (surfaced explicitly), where F6 collapsed both
into the same pointer message.

---

## Rationale

F6 was the right call when no refresh path existed: failing early with a clear
message beat deferring to a `401`. PRD old#337 introduces that refresh path, so the
pre-check now blocks a recoverable case. Removing it restores the auto-refresh
behavior every other call through `get_valid_access_token` already enjoys, while
the typed `RefreshTokenExpiredError` keeps the unrecoverable case explicit — the
clarity guarantee F6 protected is preserved, not lost.
