# Upgrading to 1.0

Release 1.0.0 follows 0.16.0 directly. Smartbroker+ moved the second factor
into the OAuth login (production cut over in the night from 2026-11-30 to
2026-12-01), so the SDK no longer has a separate second-factor token to mint,
cache or send. 1.0 removes that surface, removes the client for the
transaction-service the vendor is switching off, removes the long-deprecated
`api_key` parameter, and starts tracking the fixed end of the login session.

Every removed name is deleted outright. There are no shims, no hidden
commands and no ignored parameters: Python code fails with `ImportError`,
`TypeError` or `AttributeError`, and the CLI fails with a usage error
(exit code 2). That is deliberate — every leftover use shows up when you
upgrade, not later.

This guide is a historical record: it names the removed spellings so you can
search your code for them. The operator procedure for the session lives in
[`session_lifetime.md`](session_lifetime.md); the meaning of the terms lives
in the [glossary](ubiquitous_language.md).

## What was announced, and what was not

- **`api_key`** has raised a `DeprecationWarning` since it stopped being sent
  (see the [changelog](../CHANGELOG.md)); its removal was promised for the
  next major release.
- **The second-factor surface** was switched off and given deprecation
  notices on the way to 1.0 (old#652), but no release carried that state on its
  own: there was no 0.17. Coming from 0.16, the switch-off and the removal
  arrive together.
- **The transaction-service surface** (`client.transactions`, its models and
  `sbplus transactions`) was never deprecated in a release. Its removal
  arrives **unannounced**. The vendor retires the service about two weeks
  after the cutover, so there was no release to announce it in.

## Python names

### Removed exports

| Removed name | Was exported from | Replacement |
|---|---|---|
| `TwoFactorClient`, `AsyncTwoFactorClient` | package root, `account` | None. The app approval happens during the login. |
| `TwoFactorTokenSource`, `AsyncTwoFactorTokenSource` | package root, `account` | None. |
| `TwoFactorError` | package root, `exceptions` | None. Catch `SessionInvalidError` for an ended session. |
| `TwoFactorCause` | package root, `exceptions` | None. |
| `TwoFactorTokenExpiredError` | package root, `exceptions` | None. |
| `TwoFactorApprovalTimeoutError` | package root, `exceptions` | None. |
| `TwoFactorAuthFailedError` | package root, `account`, `exceptions` | None. A 401 on an order is an `AuthenticationError`, like on every other resource. |
| `InteractiveApprovalRequired` | package root, `exceptions` | None. |
| `Token`, `TokenStatus` | package root | None. The OAuth pair is `TokenResponse`. |
| `ApprovalRequiredError` (model) | package root | None. |
| `Transaction`, `TransactionDetail`, `TransactionDetailType`, `TransactionMode`, `TransactionStatus`, `TransactionStatusValue` | package root | None. These described pending approvals of the retired transaction-service. Cash bookings stay available as `RestAccountTransaction` through `client.account_transactions`. |

### Removed client members

| Removed | Replacement |
|---|---|
| `client.two_factor` (both client flavours) | None. |
| `client.set_two_factor_source(...)` | None. Orders are authorised by the login session. |
| `client.transactions.list_pending()`, `client.transactions.get_status()` | None. The name `client.transactions` is not reused in 1.0. |

### Constructors

`SmartbrokerClient` and `AsyncSmartbrokerClient` lost two parameters and
became keyword-only after `token_url`:

| Removed or changed | Replacement |
|---|---|
| `api_key=` | None. The API has not read it for many releases. |
| `token_service_base=` | None. |
| Positional arguments after `token_url` | Pass `client_id`, `client_secret`, `httpx_client` and `timeout` by keyword. |

The keyword-only rule exists for one reason: with `api_key` gone from third
place, a positional call would otherwise shift the client id into the client
secret and the secret into the HTTP client, silently. It now raises
`TypeError` instead.

```python
# 0.16
client = SmartbrokerClient(base_url, token_url, "", "my-client", "my-secret")

# 1.0
client = SmartbrokerClient(
    base_url,
    token_url,
    client_id="my-client",
    client_secret="my-secret",
)
```

### Token cache objects

| Removed or changed | Replacement |
|---|---|
| `CachedToken.two_factor` | None. |
| `CachedToken.from_token_response(..., refresh_expires_at=...)` | Drop the keyword. The method now derives `refresh_expires_at` from the response's `refresh_expires_in` itself. |

### Added

| Added | Meaning |
|---|---|
| `TokenResponse.refresh_expires_in` | Seconds left in the login session, as the token endpoint reports them. `None` when absent. |
| `client.refresh_expires_at` (both flavours, also on the OAuth clients) | The session expiry as Unix epoch seconds, or `None` when unknown. Read-only. |
| `set_credentials(..., refresh_expires_at=None)` | Hand the session expiry back when you reseed a client from your own store, as the Unix epoch seconds `refresh_expires_at` gave you. |

The credentials hook keeps its three-argument signature; a hook that wants
the session expiry reads `client.refresh_expires_at`.

## CLI

| Removed | Replacement |
|---|---|
| `sbplus auth 2fa create` (with or without `--wait`) | None. Approve the login in the app during `sbplus auth login`. |
| `sbplus auth 2fa status` | `sbplus auth status`, which now also shows when the session ends. |
| `sbplus auth 2fa refresh` | None. |
| `--2fa-token` on `orders place`, `orders cancel`, `orders modification modify` and `orders realtime place` | None. Drop the option. |
| `sbplus transactions list-pending`, `sbplus transactions status` | None. |
| `--api-key` | None. |

## Environment variables

| Removed | Replacement |
|---|---|
| `SMARTBROKER_API_KEY` | None. A leftover value is ignored silently; it has not been sent for many releases. |
| `SB_SANDBOX_TWO_FACTOR_TOKEN_ID` (sandbox test harness) | None. The sandbox tiers need no second-factor token. |

## Exit codes

| Code | 0.16 | 1.0 |
|---|---|---|
| `2` | Also raised for an ended session | Usage, configuration, authentication or authorization error; no longer an ended session |
| `6` | 2FA error | **Retired** — never reassigned, so an old handler that reacted to 6 cannot fire on an unrelated failure |
| `11` | — | **Session expired** (`SessionInvalidError`): run `sbplus auth logout`, then `sbplus auth login` |

A scheduler that treated exit 2 as "a human must log in" should now look for
11 instead.

## Token cache compatibility

The cache file stays on schema version 3. Nothing to migrate:

- A file written by 0.16 loads in 1.0 without a new login. A stale
  `two_factor` record in it is ignored and disappears on the next save.
- Files on schema versions 2 and 3 stay readable.
- A file written by 1.0 is a valid version-3 file, so rolling back to 0.16
  keeps every cached credential, the client secret included. The
  `refresh_expires_at` field it fills was already part of version 3.

## Behaviour changes

- **Session expiry.** The SDK records the session end from every token
  exchange and refresh, persists it in the cache, and exposes it as
  `refresh_expires_at`. Within the last seven days the library logs one
  `WARNING` record on the `smartbroker_plus_sdk` logger, at most once per
  process per 24 hours, and the CLI prints one line to stderr per command.
  Stdout is never touched. See [`session_lifetime.md`](session_lifetime.md).
- **Ended session.** A rejected refresh still raises `SessionInvalidError`
  with its `cause`; its message now names the recovery path (log out, then
  log in). The CLI maps it to exit code 11 instead of 2.
- **No browser without a human.** A run with `--non-interactive`, or without
  a terminal on stdin, never opens a browser for a re-login; it exits 11.
  Interactive runs keep the automatic re-login.
- **Logout ends the server session.** `sbplus auth logout` now sends the
  client authentication with the revocation, needs no valid access token,
  and revokes every credential it removes — the active one, a named alias,
  or all of them with `--all`. If the server refuses, it says so on stderr
  and removes the credential locally anyway. Logging out and in therefore
  starts a fresh 30-day session.
- **Longer login wait.** `sbplus auth login` waits 300 seconds for the
  browser to return, long enough to type the credentials and approve the
  login in the app.
- **One bearer transport.** The access token is refreshed before a request
  once it is inside the 60-second safety margin, for every resource. The
  orders-only refresh-and-retry after a 401 is gone: a 401 on an order now
  raises `AuthenticationError` without a retry, as on every other resource.
- **Development status.** The package metadata declares
  "Development Status :: 5 - Production/Stable".
