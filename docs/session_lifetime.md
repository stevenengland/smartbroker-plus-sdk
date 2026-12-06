# Session lifetime

This guide covers how a login session starts and how long it lasts. It shows
how the SDK and `sbplus` tell you that the session is about to end, and what
to do when it has ended. The [glossary](ubiquitous_language.md) defines the
terms used here: **Session**, **Session expiry** and **Login approval**. The
[upgrade guide](upgrading_to_1_0.md) lists what changed against 0.16.

## Logging in

```bash
sbplus auth login
```

The login is an OAuth flow in the browser, with Authorization Code and PKCE.
After the credentials, Smartbroker+ asks for a **login approval** in its app.
The very first time, it also binds the phone once by SMS. The approval
challenge is valid for 120 seconds. The CLI waits up to 300 seconds for the
browser to return. That leaves room to type the credentials first.

The login session is all an order needs. There is no separate second-factor
step before you place, modify or cancel an order.

## How long a session lasts

Access tokens live a few minutes. The SDK refreshes them on its own before
every request that falls inside the 60-second safety margin. The refresh
token ends at a **fixed** time, and the session ends with it. That time is 30
days after the login that opened the browser session.

- Refreshing does not move that end.
- Logging in again while the browser session is still open does **not** start
  a new 30 days either. The authorization server reuses the open browser
  session and keeps its original end.
- Logging out first does start a new 30 days. `sbplus auth logout` ends the
  session on the server, so the next login opens a new one with a new end.
  That holds for a login that records its authorization server. For a login
  that records none, see [Recovering](#recovering).

The token endpoint reports the time left with every exchange and refresh. The
SDK turns that into the session expiry and keeps it in the token cache. When
the server does not report it, the expiry is *unknown*. Then nothing warns,
and `auth status` says that the expiry is unknown. The SDK never guesses an
end date.

## Seeing when it ends

```bash
sbplus auth status
```

The block view shows a `Session ends:` line. The table view
(`sbplus auth status --all`) shows a *Session ends* column. Both give the end
date in UTC and the days left, or `unknown`.

Library code reads the same value from the client:

```python
from smartbroker_plus_sdk import SmartbrokerClient

client = SmartbrokerClient(base_url="https://...", token_url="https://...")
ends_at = client.refresh_expires_at  # Unix epoch seconds, or None if unknown
```

An application that stores tokens itself hands the expiry back when it
reseeds a client. It passes the same absolute instant that
`refresh_expires_at` gave it. So a stored end comes back unchanged, even one
that has already passed:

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

When the session ends within seven days, both `sbplus` and the library warn
you.

`sbplus` prints one line to stderr on every command that builds an
authenticated client. It does so under `--non-interactive` too. It never
touches stdout, so JSON output stays parseable.

The library logs one `WARNING` record on the `smartbroker_plus_sdk` logger. It
does so when an exchange, a refresh or a reseed leaves the session inside the
window. It logs at most one notice per end date, per process and per 24
hours. The end date counts as the notice prints it. That holds however many
clients the process builds. Sessions that end on the same date share the
notice. So an application that needs a reminder per session reads
`refresh_expires_at`. A freshly started interpreter warns again. A forked
child inherits the history of its parent.

The notice names the end date and the recovery path. It never names a token
or an identifier. It stays silent until your application configures logging.
An application that filters it does so by its logger name,
`smartbroker_plus_sdk._auth._session_expiry`. See [`logging.md`](logging.md).

The seven days are fixed. No environment variable, flag or constructor
argument changes or mutes them.

## When it has ended

A refresh that the server rejects raises `SessionInvalidError`. Its `cause`
tells an aged-out refresh token apart from a session that the server revoked.
Its message names the recovery path. `server_message` carries the
authorization server's own `error: description` alone. A caller that words
the recovery itself reads it there.

`sbplus` maps it to exit code **11** ("Session Expired"):

- On an interactive terminal, it offers the browser re-login, as before. It
  then runs the command once more as the credential that just logged in
  again. It does so even if another terminal switched the active credential,
  or logged in under the same key, meanwhile. The next command uses the
  active credential. A row that another login wrote meanwhile is kept as
  written. If a logout removed the credential while the browser was open, the
  command does not run again. It reports that the credential was logged out
  meanwhile and exits 2. A command that opened no session of its own, such as
  `sbplus auth refresh`, has nothing to log in again for. It exits 11 at once.
- With `--non-interactive`, or without a terminal on stdin, it never opens a
  browser. It prints the recovery path and exits 11. So a scheduler can tell
  "a human must log in" apart from every other failure.

## Recovering

Log out, then log in:

```bash
sbplus auth logout
sbplus auth login
```

Logging in without logging out first can hand back the old end date, because
the open browser session survives.

Logout revokes a credential whose cached login records its authorization
server. That ends the session. Logout also removes the credential locally. It
does so even when the server refuses, and then it says so on stderr. A login
that records no authorization server is the exception described below.

`sbplus auth logout <alias>` and `sbplus auth logout --all` revoke every
credential they remove in the same way. Each is revoked at the authorization
server it logged in to, with its own cached client secret. The command exits
2 before anything is revoked or removed when an `--env`, `--auth-base-url` or
supplied secret does not match one of them. A credential that has no stored
environment or no cached secret is not revoked, the active one included. The
command says so on stderr and removes the credential locally.

A login that records no authorization server, such as one cached before
1.1.0, is removed locally without a request. So its server session may still
be open. The note on stderr says so. Ending that session takes three steps:

1. Run the login that the note names, in the browser session that the old
   login opened. That login then joins the old session.
2. Run `sbplus auth logout`. It now reaches the server.
3. Log in again for a new session with a new end.

A login in another browser profile, or as another customer, joins a different
session. The old session then runs on until its end. The login that the note
names reaches the server that the preferences of the credential name. That
may not be the server that the old login used. Nothing cached records that
server. At another server, these steps cannot confirm that the old session
ended.

Plan the monthly login ahead of the next run of an unattended job. The stderr
notice and `sbplus auth status` give you a week's warning.
