# Captured Responses

Redacted corpus of real Smartbroker+ sandbox responses. This is the
**third API-truth pillar**, beside the two vendor-supplied ones:

| Pillar | Source | Answers |
|---|---|---|
| `swagger/` | Vendor OpenAPI spec | What the API *should* return. |
| `sb_brunocollection/` | Vendor Bruno collection | What requests *should* look like. |
| `captured_responses/` | This corpus | What the sandbox *actually* returns. |

Swagger and Bruno are the declared contract; this corpus is observed
reality. When a recorded response contradicts the spec — an omitted
field, a `null` where the spec says required — the corpus wins, and SDK
model fields are loosened to match it.

## Layout

```
captured_responses/<model>/<method>_<endpoint>.json
```

One file per endpoint per order model. `<model>` is the order model
under test (e.g. `market`, `limit`, `oco`, `quote`); `<method>` is the
lower-case HTTP verb; `<endpoint>` is the slugged request path.

## Redaction contract

The corpus is **committed-redacted** — never committed raw, never only
gitignored. A raw corpus would leak sandbox account and portfolio
identifiers; a gitignored corpus cannot be a shared pillar.

Redaction is config-driven from `tests/sandbox/_redaction.toml`, read
via the stdlib `tomllib`. The `[placeholders]` table maps an identifier
field name to its stable placeholder; every occurrence of that key
anywhere in the response — at any nesting depth, in objects or inside
lists — has its value replaced. Currently scrubbed:

| Field | Placeholder |
|---|---|
| `accountNumber` | `<ACCOUNT_NUMBER>` |
| `portfolioId` | `<PORTFOLIO_ID>` |
| `profileId` | `<PROFILE_ID>` |
| `orderId` | `<ORDER_ID>` |

Redaction replaces *values only*. Field presence, JSON types, and
nesting structure are preserved untouched, so the redacted corpus stays
a faithful shape-level record of what the API returned. To scrub an
additional field, add a row to `_redaction.toml` — no code change.

## Regenerating

```bash
python -m tests.sandbox.capture_responses
```

Run from the repo root so the script's `tests.sandbox.*` imports
resolve.

A sandbox-guarded operator script (see `docs/development.md`). It drives
the SDK against the sandbox, redacts each response, and writes the
files here. Capture is **best-effort**: when an endpoint returns an
error body, that error body is recorded as-is — it is observed reality,
not a capture failure.
