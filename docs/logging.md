# SDK Logging

## Logger names

All SDK modules use `logging.getLogger(__name__)`. The root logger for
the entire SDK is `smartbroker_plus_sdk`. Child loggers follow the module
path.

The names below are **logger identifiers for log filtering and output
configuration only** — they are not public import paths:

| Logger name (for filtering) | What it emits |
|---|---|
| `smartbroker_plus_sdk` | SDK-level INFO events (auth lifecycle, user aborts) |
| `smartbroker_plus_sdk._auth._session_expiry` | The session-expiry `WARNING` (see below); propagates to `smartbroker_plus_sdk` |
| `smartbroker_plus_sdk._transport._http_transport` | Concise per-request line at tier 1+ |
| `smartbroker_plus_sdk._transport._logging_transport` | Full wire dump (headers + redacted body) at tier 2+ |
| `smartbroker_plus_sdk._transport._logging_transport_async` | The same wire dump for `AsyncSmartbrokerClient` |

Never reference a logger name as a string in application code outside of
log filtering — all SDK modules use `logging.getLogger(__name__)`
internally.

## SBP_LOG environment variable

Set `SBP_LOG` in the process environment to enable SDK logging without
invoking the CLI:

| Value | Tier | Equivalent CLI flag |
|---|---|---|
| `info` | 1 | `-v` |
| `debug` | 2 | `-vv` |
| `trace` | 3 | `-vvv` |

Values are case-insensitive (`INFO`, `Info`, and `info` are all accepted);
an empty value counts as unset. An unknown value writes a message to stderr
and exits non-zero — in the CLI even when `-v` flags would otherwise win:

```
SBP_LOG: unknown value 'foo' (expected info|debug|trace)
```

## CLI-vs-library tier mapping

| Tier | CLI flag | SBP_LOG value | Parent logger | Transport logger | Body limit |
|---|---|---|---|---|---|
| 1 | `-v` | `info` | INFO | DEBUG | default |
| 2 | `-vv` | `debug` | DEBUG | DEBUG (inherited) | default |
| 3 | `-vvv` | `trace` | DEBUG | DEBUG (inherited) | unlimited |

**Precedence:** when the CLI is invoked with one or more `-v` flags *and*
`SBP_LOG` is set, the CLI flag count takes precedence. `-vvvv` and higher
clamp silently to tier 3.

## Library-mode usage

Library consumers enable SDK logging purely by setting `SBP_LOG` in the
environment — there is no helper to call. The first `SmartbrokerClient`
or `AsyncSmartbrokerClient` you construct reads `SBP_LOG` and applies the
same handler and level mapping the CLI uses:

```python
import os

os.environ["SBP_LOG"] = "info"  # or export it in the shell before launch

from smartbroker_plus_sdk import SmartbrokerClient

client = SmartbrokerClient(base_url=..., token_url=...)  # logging now active
```

`SBP_LOG` is read once, at first client construction; setting it later
has no effect. If `SBP_LOG` is unset, construction leaves logging at
whatever level the host application configured. When the CLI's `-v` flag
and `SBP_LOG` are both in play, the CLI flag count wins.

## Session-expiry warning

When a token exchange, a refresh or a `set_credentials` reseed leaves the
login session ending within seven days, the client logs one `WARNING`
record, at most once per client instance per 24 hours:

```
the session ends on 2026-12-24 (UTC); log out, then log in to start a new one
```

It carries the end date and the recovery path, never a token or an
identifier. The record is emitted on the child logger
`smartbroker_plus_sdk._auth._session_expiry` and propagates to the package
logger, so a handler on `smartbroker_plus_sdk` receives it. Like every SDK
record it stays silent until the application configures logging. The
seven-day threshold is fixed; nothing configures or mutes it. The CLI
prints its own one-line stderr notice instead, so this record reaches the
terminal only under `-v`. See [`session_lifetime.md`](session_lifetime.md).

## Redaction guarantees

The wire dump is written only for a client that builds its own `httpx`
client: one constructed with a caller-supplied `httpx_client` emits no
wire-dump records. It redacts sensitive data in request and response alike
before emitting any log record:

- **Authorization header** — value replaced with `***`.
- **X-API-KEY header** — value replaced with `***`. The SDK no
  longer sends it; the rule stays for a response header an upstream echoes.
  `Proxy-Authorization`, `Cookie` and `X-2FA-TOKEN` are masked the same way.
- **Request/response bodies** — the OAuth fields `access_token`,
  `refresh_token`, `id_token`, `client_secret`, `code` and `code_verifier`
  are replaced with `***` in JSON and form-encoded bodies. Every other field
  is emitted as-is up to the body limit (default 2000 characters of the
  rendered body at tier 2; unlimited at tier 3), and a truncated body ends
  with `… (truncated, N bytes total)`. No other field-level
  scrubbing is applied to body content — avoid logging in environments
  where response bodies may contain PII.

The `SMARTBROKER_LOG_BODY_LIMIT` environment variable overrides the
per-session body limit at any tier: a positive integer is the limit, `0` or less
means unlimited, and a value that is not an integer is ignored.

## Trace tier guidance

**Tier 3 (`-vvv` / `SBP_LOG=trace`) is intended for vendor support
tickets, not daily use.** At this tier the SDK emits full request and
response bodies (unlimited size) and enables the underlying `httpx` /
`httpcore` DEBUG loggers, which produce verbose connection-level output.
Capture this output only when requested by Smartbroker+ support, and
treat the captured log as sensitive before sharing.
