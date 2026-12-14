# Absolute Session Lifetime from the Token Endpoint

**PRD:** old#833
**Status:** accepted

---

## Context

With the second factor moved into the OAuth login, the session itself carries
the approval, and it ends on a fixed date. Spike #14 observed on the sandbox,
and the vendor confirmed for production, that access tokens live 180 seconds
while the refresh token is **absolute**: it ends 30 days after the browser
session's `auth_time`. Refreshing does not move it, and a second login inside
the same, still-open browser session inherits the old `auth_time` and so the
old end.

Before 1.0 the SDK dropped the token endpoint's `refresh_expires_in` while
parsing the response, so the cache's `refresh_expires_at` was always empty.
Nothing told a library consumer or an operator that the session was about to
end; every unattended consumer would fail once a month, and the CLI reported
that failure with exit code 2, indistinguishable from a usage error. Logout
also did not end the server session — it omitted the client authentication
the token requests send, and swallowed the refusal — so logging out and in
could not start a fresh 30 days.

The broader migration this sits in is recorded in
[`mfa-migration-away-from-token-service.md`](mfa-migration-away-from-token-service.md).

## Decision

**Record the session expiry from the token endpoint, expose it once, and
report it through the channel each audience already reads.**

- **Source.** The session expiry is `refresh_expires_in` from every code
  exchange and every refresh, turned into an absolute instant as
  `now + refresh_expires_in` where the cached token already owns the access
  token's `expires_at` arithmetic. An absent field or `0` means *unknown*:
  nothing warns, and nothing guesses.
  - Rejected: decoding the refresh token's `exp` claim. Refresh tokens are
    opaque to clients under OAuth 2.0, and a second source of truth breaks
    silently when the vendor changes the token format.
  - Rejected: `auth_time` plus a 30-day constant. It hard-codes a policy the
    vendor words as "up to 30 days" and needs an ID token the SDK does not
    parse.
- **Owner and surface.** The OAuth client records it on exchange and refresh,
  accepts it on `set_credentials(..., refresh_expires_at=None)`, and exposes
  it read-only as `refresh_expires_at` (`float | None`, Unix epoch seconds) on
  both client flavours. Reseeding takes the same absolute unit the accessor
  and the token cache hold, so a persisted end round-trips unchanged. The
  credentials-hook signature does not change; changing its arity would make
  every existing hook fail inside the swallowed-exception path and silently
  lose rotated refresh tokens.
  - Rejected: relative `refresh_expires_in` seconds on reseed, mirroring
    `expires_in`. Every persist-and-reseed then went absolute → relative →
    absolute, and an end that had already passed came back as unknown.
- **Library signal.** One `WARNING` record on the `smartbroker_plus_sdk`
  logger when an exchange, a refresh or a reseed leaves the session within
  seven days, at most once per process per 24 hours. It names the end as an
  ISO-8601 UTC date and the recovery path, never a token or an identifier.
  The limit deduplicates the notice and does not identify sessions: it is
  keyed on the end date as the record prints it, so one process logs one
  notice per rendered end date per 24 hours, and sessions ending on the same
  date share it. An application that needs a reminder per session reads
  `refresh_expires_at`. The 24 hours are elapsed time on the monotonic clock,
  the limit lives in memory only, and a forked child inherits its parent's
  history. The logger name, `smartbroker_plus_sdk._auth._session_expiry`, is
  the supported identifier for an application that filters the record.
  - Rejected: the accessor alone, which helps only authors who already know
    the limit exists.
  - Rejected: a callback hook, a second subscriber seam beside the
    credentials hook.
  - Rejected: a limit per client, the scope 1.0 shipped (old#915). An
    application that builds a client per call, a reasonable way to read the
    newest pair from a token cache other processes rotate, got a fresh limit
    with every client and logged the warning on every refresh: 700 to 1,400
    lines a day in the last week of every session, until it muted the record
    and lost the warning it exists for.
- **Threshold.** Seven days, one private constant shared by the library and
  the CLI. No environment variable, flag or constructor argument changes or
  mutes it.
- **CLI signal.** `sbplus auth status` shows the session end. Every command
  that builds an authenticated client prints one stderr line inside the
  threshold, also under `--non-interactive`; stdout is never touched.
- **Expiry.** An ended session stays a `SessionInvalidError` with its
  existing cause enum, and its message gains the recovery path: log out,
  then log in. The CLI maps it to a new exit code **11**, "Session Expired".
  Exit codes stay append-only: 6, the retired 2FA code, is never reassigned.
  A run without a TTY or with `--non-interactive` never opens a browser for
  the automatic re-login; an explicit `sbplus auth login` still opens one.
  - Rejected: a `SessionExpiredError` subclass duplicating the cause.
  - Rejected: keeping exit 2, which a scheduler cannot tell from a typo.
  - Rejected: reusing 6, which an old handler would answer by running a
    command that no longer exists.
- **Logout.** The back-channel logout request authenticates the client the
  way the token requests do, needs no valid access token, revokes every
  credential it removes (the active one, a named alias, `--all`), warns on
  stderr when the server refuses, and removes the credential locally
  regardless. Front-channel, browser-redirect logout is not needed.
- **Login wait.** The CLI waits 300 seconds for the OAuth callback, matching
  the challenge ticket's lifetime rather than the 120-second approval window
  on top of which the old wait sat.
- **Bearer refresh.** The access token is refreshed inside the existing
  60-second safety margin for every resource. With 180-second access tokens
  this removes the race the orders-only refresh-and-retry on 401 papered
  over, without replaying a request.
- **Cache.** The session expiry lives in the existing schema-v3 field
  `refresh_expires_at`. No schema bump: a 1.0 file is a valid v3 file that
  older readers still read.

## Observations

Recorded from the operator's sandbox run of spike old#835 (833/1) on
2026-11-25. Shapes and arithmetic only; no token or identifier was recorded.

**`refresh_expires_in` is present and points at the fixed end.** Every token
response carried it — the code exchange and the refreshes — alongside
`access_token`, `expires_in`, `id_token`, `not-before-policy`,
`refresh_token`, `s-mfa`, `scope`, `session_state` and `token_type`.

| Response | `refresh_expires_in` | `refresh.iat + refresh_expires_in − refresh.exp` | `now + refresh_expires_in − refresh.exp` |
|---|---|---|---|
| Refresh, session two days old | 2 401 124 s (27.79 d) | 0 s | +0.9 s |
| Code exchange, fresh login | 2 592 000 s (30 d) | 0 s | +1.0 s |
| Refresh, 20 s after that login | 2 591 980 s | 0 s | +0.7 s |

The value is the time remaining to `auth_time + 30 d`, not a sliding 30 days.
Against the token's own `iat` it lands on the end to the second; against the
client's clock it is at most a second late, which is request latency. The
`now + refresh_expires_in` convention holds.

**Logout with the client secret ends the session.** A logout request carrying
`client_id`, `client_secret` and `refresh_token` was answered `204`. The next
login, in the same browser profile as the earlier session, came back with:

| Claim | Before logout | After logout and login |
|---|---|---|
| `auth_time` | the earlier login | new |
| `acr` | `"0"` (inherited browser session) | `"1"` (full authentication) |
| Session id | — | different |
| Refresh `exp` | old `auth_time + 30 d` | new `auth_time + 30 d` |

So log out, then log in starts a fresh 30-day session, and the recovery
guidance stands. The counterfactual — a logout without the secret — was not
repeated in this run; the evidence that the old logout left the session open
comes from #14, where the session survived it and the refusal was
swallowed.

Not observed here: a run of the sandbox tiers without any second-factor
environment variable. That is an operator step outside this record.

## Status

Accepted and implemented in 1.0.0. It supersedes
[`bearer-refresh-supersedes-245-f6.md`](bearer-refresh-supersedes-245-f6.md),
whose resolver no longer exists.

Amended on 2026-12-06 (old#921): the library signal's limit moved from each
client to the process.
