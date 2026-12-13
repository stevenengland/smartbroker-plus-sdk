# The Retry Loop Replays Only the Request, and a Token-Endpoint 5xx Is a ServerError

**PRD:** old#810  
**Status:** accepted

---

## Context

The OAuth error mapping put every error from the token and logout endpoints
into the authentication family. A `5xx` answer to the refresh grant therefore
read as a rejected session, even though the authorization server had only
failed to answer.

Issue old#809 reports a maintenance window in which keep-alive refreshes failed
with a bare `AuthenticationError`, and the same refresh token worked again
afterwards. The statuses of those answers were not recorded, so the mapping is
the supported explanation for that incident rather than a proven one. The
mapping defect itself is visible in the code: every other endpoint raises
`ServerError` for a `5xx`, the token endpoint did not.

Reclassifying it exposed a second problem. The transport resolved auth inside
its retry loop, so a safe `GET` whose bearer had expired replayed the whole
attempt — the lazy bearer refresh included. That was already true for a
refresh that timed out, because a timeout is a retryable `NetworkError`, and it
was about to become true for a refresh `5xx`. The loop had judged the `GET`
safe to replay. It had judged nothing about the `POST` to the token endpoint,
and a refresh request that reached the server may already have rotated the
refresh token.

## Decision

### 1. A token-endpoint 5xx is a ServerError

A `5xx` answer to the refresh grant, the authorization-code exchange or logout
raises `ServerError`. This holds on the path that parses the response body and
on the path where a caller-supplied `raise_for_status` hook has already closed
it, because the status survives the hook.

`invalid_grant` is checked first and takes precedence over the status. A `5xx`
carrying it is still a `SessionInvalidError` on the refresh grant and an
`AuthorizationCodeRejectedError` on the code exchange. Every other `4xx`, 408
and 429 included, stays an `AuthenticationError`. The OAuth-derived message
and the wire `status_code` are kept on every member.

### 2. Only the send is replayed

Each attempt resolves auth first, in its own translation frame and outside the
retry loop's `except`, and then sends the request inside it. Only the send is
replayed. Anything the auth step raises propagates once, whatever its class: a
`ServerError` from the token endpoint, a `NetworkError` from a refresh that
timed out, or a refused session.

Auth is still resolved on every attempt, which keeps the existing behaviour:
each attempt re-checks the bearer's expiry and refreshes an expired one before
it sends. That cannot guarantee the bearer is still valid when the request
arrives, and does not try to.

## Rejected alternatives

- **A private non-retryable marker.** The auth package would tag the errors it
  raises and the transport would read the tag. It is a hidden contract between
  two packages, and it would cover the `5xx` case only, leaving a refresh
  timeout replayed.
- **A public `ServerError.retryable`.** It would describe where the error was
  raised rather than what failed, and it would call a `503` "not retryable".
- **Resolving auth once, before the loop.** Every retry would reuse one
  bearer, so a bearer that expired during the backoff would be sent expired.

## Consequences

- A connection error during a lazy refresh is no longer replayed by the
  surrounding `GET`. That replay was harmless, because nothing had been sent
  yet, but it is gone deliberately; the caller decides whether to try again.
- A `GET` whose refresh fails raises the auth step's own error instead of
  `RetryExhaustedError`. An exhausted retry's `last_error` is therefore always
  the request's own failure.
- The CLI exits with `5` instead of `2` when the token endpoint answers with a
  `5xx`.
- A 2FA-guarded request whose lazy refresh meets a `5xx` raises `ServerError`
  instead of `TwoFactorAuthFailedError`.
- A refresh failure that is not a `5xx` is still attributed to the 2FA token
  on a guarded request, because the cascade catches `AuthenticationError`
  across both bearer preparation and the send. This is a known gap, accepted
  for now and not tracked by an issue; the fix is to apply that recovery only
  to the protected request's own rejection.
- The refresh grant itself is not retried.
