# SDK Logging

## Logger names

All SDK modules use `logging.getLogger(__name__)`. The root logger for
the entire SDK is `smartbroker_plus_sdk`. Child loggers follow the module
path.

The names below are **logger identifiers for log filtering and output
configuration only** — they are not public import paths:

| Logger name (for filtering) | What it emits |
|---|---|
| `smartbroker_plus_sdk` | SDK-level INFO events (2FA hints, auth lifecycle, user aborts) |
| `smartbroker_plus_sdk._transport._http_transport` | Concise per-request line at tier 1+ |
| `smartbroker_plus_sdk._transport._logging_transport` | Full wire dump (headers + redacted body) at tier 2+ |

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

Values are case-insensitive (`INFO`, `Info`, and `info` are all accepted).
An unknown value writes a message to stderr and exits non-zero:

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

## Redaction guarantees

The `_logging_transport` layer redacts sensitive data before emitting any
log record:

- **Authorization header** — value replaced with `[redacted]`.
- **X-API-KEY header** — value replaced with `[redacted]`.
- **Request/response bodies** — emitted as-is up to the body-limit
  (default 512 bytes at tiers 1–2; unlimited at tier 3). No field-level
  scrubbing is applied to body content — avoid logging in environments
  where response bodies may contain PII.

The `SMARTBROKER_LOG_BODY_LIMIT` environment variable overrides the
per-session body limit at any tier.

## Trace tier guidance

**Tier 3 (`-vvv` / `SBP_LOG=trace`) is intended for vendor support
tickets, not daily use.** At this tier the SDK emits full request and
response bodies (unlimited size) and enables the underlying `httpx` /
`httpcore` DEBUG loggers, which produce verbose connection-level output.
Capture this output only when requested by Smartbroker+ support, and
treat the captured log as sensitive before sharing.
