# SDK logging

## Logger names

Every SDK module uses `logging.getLogger(__name__)`. The root logger of the
whole SDK is `smartbroker_plus_sdk`. Child loggers follow the module path.

The names below are **logger identifiers for log filtering and output
configuration only**. They are not public import paths:

| Logger name (for filtering) | What it emits |
|---|---|
| `smartbroker_plus_sdk` | SDK-level INFO events (auth lifecycle, user aborts) |
| `smartbroker_plus_sdk._auth._session_expiry` | The session-expiry `WARNING` (see below). It propagates to `smartbroker_plus_sdk`. |
| `smartbroker_plus_sdk._auth._token_cache._cache_file_lock` | The unlocked token-cache `WARNING` (see below). It propagates to `smartbroker_plus_sdk`. |
| `smartbroker_plus_sdk._transport._http_transport` | A short line per request, at tier 1 and above |
| `smartbroker_plus_sdk._transport._logging_transport` | The full wire dump, with headers and the redacted body, at tier 2 and above |
| `smartbroker_plus_sdk._transport._logging_transport_async` | The same wire dump for `AsyncSmartbrokerClient` |

Outside log filtering, never use a logger name as a string in application
code. The SDK modules themselves all use `logging.getLogger(__name__)`.

## SBP_LOG environment variable

Set `SBP_LOG` in the process environment to turn on SDK logging without the
CLI:

| Value | Tier | Equivalent CLI flag |
|---|---|---|
| `info` | 1 | `-v` |
| `debug` | 2 | `-vv` |
| `trace` | 3 | `-vvv` |

Values are case-insensitive. `INFO`, `Info` and `info` are all accepted. An
empty value counts as unset. An unknown value writes a message to stderr and
exits non-zero:

```
SBP_LOG: unknown value 'foo' (expected info|debug|trace)
```

In the CLI, this abort happens only when no verbosity flag is given. With an
explicit `-v`, `-vv` or `-vvv`, the CLI does not read `SBP_LOG` at all. An
unknown value is then ignored, and the tier of the flag applies.

## CLI-vs-library tier mapping

| Tier | CLI flag | SBP_LOG value | Parent logger | Transport logger | Body limit |
|---|---|---|---|---|---|
| 1 | `-v` | `info` | INFO | DEBUG | default |
| 2 | `-vv` | `debug` | DEBUG | DEBUG (inherited) | default |
| 3 | `-vvv` | `trace` | DEBUG | DEBUG (inherited) | unlimited |

When the CLI gets one or more `-v` flags *and* `SBP_LOG` is set, the count of
CLI flags takes precedence. The CLI then does not read `SBP_LOG`. `-vvvv` and
higher clamp silently to tier 3.

## Library-mode usage

Library users turn on SDK logging only by setting `SBP_LOG` in the
environment. There is no helper to call. The first `SmartbrokerClient` or
`AsyncSmartbrokerClient` you construct reads `SBP_LOG`. It applies the same
handler and level mapping that the CLI uses:

```python
import os

os.environ["SBP_LOG"] = "info"  # or export it in the shell before launch

from smartbroker_plus_sdk import SmartbrokerClient

client = SmartbrokerClient(base_url=..., token_url=...)  # logging now active
```

`SBP_LOG` is read once, when the first client is constructed. Setting it
later has no effect. If `SBP_LOG` is unset, construction leaves logging at
whatever level the host application configured. When the `-v` flag of the
CLI and `SBP_LOG` are both in play, the count of CLI flags wins.

## Session-expiry warning

The client logs one `WARNING` record when a token exchange, a refresh or a
`set_credentials` reseed leaves the login session ending within seven days.
It logs at most one per process per 24 hours:

```
the session ends on 2026-12-24 (UTC); log out, then log in to start a new session
```

The limit counts notices. It does not count clients or sessions. There is one
notice per end date as the message prints it, per process, per 24 hours. That
holds however many clients the process builds, reseeds or refreshes, sync or
async. Sessions that end on the same date share that notice. An application
that needs a reminder per session reads `refresh_expires_at` and sends its
own. A process is one interpreter. A freshly started interpreter warns again.
A child created by forking inherits the history of its parent.

The record carries the end date and the recovery path. It never carries a
token or an identifier. It is emitted on the child logger
`smartbroker_plus_sdk._auth._session_expiry` and propagates to the package
logger. So a handler on `smartbroker_plus_sdk` receives it. Like every SDK
record, it stays silent until the application configures logging. The
seven-day threshold is fixed. Nothing in the SDK configures or mutes it.

An application may send its own reminder and filter this record, or change
its level. It does so by the logger name. The name is the supported
identifier. The message wording is not. The CLI prints its own one-line
stderr notice instead. So this record reaches the terminal only under `-v`.
See [`session_lifetime.md`](session_lifetime.md).

## Unlocked token-cache warning

When the filesystem that holds the token cache cannot take file locks,
`FileTokenCache` writes without them. It logs one `WARNING` per process on
`smartbroker_plus_sdk._auth._token_cache._cache_file_lock`:

```
The token cache's filesystem does not support file locks; concurrent writers are not serialised, so one may drop another's update.
```

In library mode, it stays silent until the application configures logging.
The CLI prints it on stderr with the prefix `Warning: `, also without any
tier. Under a tier, the handler of that tier prints it instead, so it appears
once.

## Redaction guarantees

The short lines on `smartbroker_plus_sdk._transport._http_transport` name a
request by its endpoint shape. That is the same redacted path that the
exception messages of the SDK use. Redaction matches each path segment by
value against a fixed set of words. These are the words that the path
builders of the SDK emit (`portfolios`, `account`, `orders`, `open`, `me`,
…). A segment equal to one of those words is kept. Every other segment reads
`{id}`. So a portfolio id, account number, ISIN or order number is redacted,
unless its value is exactly one of those words. The redactor does not know
which positions hold identifiers. So such a value is kept even in those
positions.

This covers the retry-exhausted `WARNING` and, at tier 1, the request line and
the response heartbeat. The retry-exhausted record is emitted at `WARNING`.
So any handler that the application configures receives it without `-v` or
`SBP_LOG`:

```
HTTP GET /b2b/api/v1/portfolios/{id}/account/{id}/positions
HTTP GET /b2b/api/v1/portfolios/{id}/account/{id}/positions -> 503 (41 ms)
retry exhausted for GET /b2b/api/v1/portfolios/{id}/account/{id}/positions after 4 attempts
```

The request itself still goes to the real path. The per-retry `WARNING`
(`retry 1/3 after 1000 ms (ServerError)`) names no path at all.

Output at tier 2 and above still carries identifiers. The wire dump logs the
full URL and the bodies described below. The DEBUG lines of the resource layer
name them directly. One example is the line that announces which portfolio's
positions are being listed. Treat tier 2 and above as output that carries
identifiers.

The wire dump is written only for a client that builds its own `httpx`
client. A client constructed with a caller-supplied `httpx_client` emits no
wire-dump records. The dump redacts sensitive data in request and response
alike, before it emits any log record:

- The value of the `Authorization` header is replaced with `***`.
- The value of the `X-API-KEY` header is replaced with `***`. The SDK no
  longer sends that header. The rule stays for a response header that an
  upstream echoes. `Proxy-Authorization`, `Cookie` and `X-2FA-TOKEN` are
  masked the same way.
- In JSON and form-encoded request and response bodies, the OAuth fields
  `access_token`, `refresh_token`, `id_token`, `client_secret`, `code` and
  `code_verifier` are replaced with `***`. Every other field is emitted as it
  is, up to the body limit. The default limit is 2000 characters of the
  rendered body at tier 2. At tier 3 there is no limit. A truncated body ends
  with `… (truncated, N bytes total)`. No other field-level scrubbing is
  applied to body content. So avoid logging in environments where response
  bodies may contain PII.

The `SMARTBROKER_LOG_BODY_LIMIT` environment variable overrides the body limit
of the session, at any tier. A positive integer is the limit. `0` or less
means unlimited. A value that is not an integer is ignored.

## Trace tier guidance

**Tier 3 (`-vvv` / `SBP_LOG=trace`) is meant for vendor support tickets. It
is not for daily use.** At this tier, the SDK emits full request and response
bodies, with no size limit. It also turns on the DEBUG loggers of the
underlying `httpx` and `httpcore`. Those produce verbose output at the
connection level. Capture this output only when Smartbroker+ support asks for
it. Treat the captured log as sensitive before you share it.
