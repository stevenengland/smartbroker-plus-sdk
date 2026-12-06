# Session Lifetime

How a login session starts, how long it lasts, how the SDK and `sbplus`
tell you it is about to end, and what to do when it has. The meaning of the
terms used here — **Session**, **Session expiry**, **Login approval** — is in
the [glossary](ubiquitous_language.md). What changed against 0.16 is in the
[upgrade guide](upgrading_to_1_0.md).

## Logging in

```bash
sbplus auth login
```

The login is an OAuth Authorization Code + PKCE flow in the browser. After
the credentials, Smartbroker+ asks for a **login approval** in its app (the
very first time, it binds the phone by SMS once). The approval challenge is
valid for 120 seconds; the CLI waits up to 300 seconds for the browser to
return, which leaves room to type the credentials first.

The login session is all an order needs. There is no separate second-factor
step before placing, modifying or cancelling an order.

## How long a session lasts

Access tokens live a few minutes, and the SDK refreshes them on its own
before every request that falls inside the 60-second safety margin. The
refresh token, and with it the session, ends at a **fixed** time: 30 days
after the login that opened the browser session.

- Refreshing does not move that end.
- Logging in again while the browser session is still open does **not**
  start a new 30 days either: the authorization server reuses the open
  browser session and keeps its original end.
- Logging out first does. `sbplus auth logout` ends the session on the
  server, so the next login opens a new one with a new end. That holds for a
  login that records its authorization server; for one that does not, see
  [Recovering](#recovering).

The token endpoint reports the time left with every exchange and refresh.
The SDK turns that into the session expiry and keeps it in the token cache.
When the server does not report it, the expiry is *unknown*: nothing warns,
and `auth status` says so. The SDK never guesses an end date.

## Seeing when it ends

```bash
sbplus auth status
```

The block view shows a `Session ends:` line, and the table view
(`sbplus auth status --all`) a *Session ends* column — the end date in UTC
and the days left, or `unknown`.

Library code reads the same value from the client:

```python
from smartbroker_plus_sdk import SmartbrokerClient

client = SmartbrokerClient(base_url="https://...", token_url="https://...")
ends_at = client.refresh_expires_at  # Unix epoch seconds, or None if unknown
```

An application that persists tokens itself hands the expiry back when it
reseeds a client, as the same absolute instant `refresh_expires_at` gave it,
so a stored end round-trips unchanged, even one that has already passed:

```python
from smartbroker_plus_sdk import SmartbrokerClient

client = SmartbrokerClient(base_url="https://...", token_url="https://...")
client.set_credentials(
    access_token="...",
    refresh_token="...",
    expires_in=180,
    refresh_expires_at=1_802_592_000.0,
)
```

## The warning in the last seven days

When the session ends within seven days:

- **`sbplus`** prints one line to stderr on every command that builds an
  authenticated client, also under `--non-interactive`. Stdout is never
  touched, so JSON output stays parseable.
- **The library** logs one `WARNING` record on the `smartbroker_plus_sdk`
  logger, at most once per process per 24 hours, when an exchange, a refresh
  or a reseed leaves the session inside the window: one notice per end date
  as it prints it, however many clients the process builds. Sessions ending
  on the same date share it, so an application that needs a reminder per
  session reads `refresh_expires_at`. A freshly started interpreter warns
  again; a forked child inherits its parent's history. It names the end date
  and the recovery path, never a token or an identifier. It stays silent
  until your application configures logging, and an application that
  filters it does so by its logger name,
  `smartbroker_plus_sdk._auth._session_expiry`; see
  [`logging.md`](logging.md).

The seven days are fixed. No environment variable, flag or constructor
argument changes or mutes them.

## When it has ended

A refresh the server rejects raises `SessionInvalidError`, with its `cause`
telling an aged-out refresh token from a session the server revoked. Its
message names the recovery path; `server_message` carries the authorization
server's own `error: description` on its own, for a caller that words the
recovery itself.

`sbplus` maps it to exit code **11** ("Session Expired"):

- On an interactive terminal it offers the browser re-login, as before,
  then runs the command once more as the credential just logged in again,
  even if another terminal switched the active credential or logged in
  under the same key meanwhile; the next command uses the active one, and a
  row another login wrote meanwhile is kept as written. If a logout removed
  the credential while the browser was open, the command is not run again:
  it reports that the credential was logged out meanwhile and exits 2. A
  command that opened no session of its own, such as `sbplus auth refresh`,
  has nothing to log in again for and exits 11 at once.
- With `--non-interactive`, or without a terminal on stdin, it never opens
  a browser. It prints the recovery path and exits 11, so a scheduler can
  tell "a human must log in" apart from every other failure.

## Recovering

Log out, then log in:

```bash
sbplus auth logout
sbplus auth login
```

Logging in without logging out first can hand back the old end date, because
the open browser session survives. Logout revokes a credential whose cached
login records its authorization server, ending that session, and removes the
credential locally, even when the server refuses, in which case it says so on
stderr. A login that records none is the exception described below. `sbplus auth logout
<alias>` and `sbplus auth logout --all` revoke every credential they remove
in the same way, each at the authorization server it logged in to and with
its own cached client secret; an `--env`, `--auth-base-url` or supplied
secret that does not match one of them makes the command exit 2 before
anything is revoked or removed. A credential, the active one included, that
has no stored environment or no cached secret is not revoked — the command
says so on stderr — and is removed locally.

A login that records no authorization server, such as one cached before
1.1.0, is removed locally without a request, so its server session may still
be open; the note on stderr says so. Ending it takes three steps: run the
login the note names in the browser session the old login opened, so that it
joins that session, then `sbplus auth logout`, which now reaches the server,
then log in again for a new session with a new end. A login in another
browser profile, or as another customer, joins a different session, and the
old one runs on until its end. The login the note names reaches the server the
credential's preferences name, which may not be the one the old login used:
nothing cached records that server, and at another one these steps cannot
confirm the old session ended.

Plan the monthly login ahead of an unattended job's next run: the stderr
notice and `sbplus auth status` give you a week's warning.
