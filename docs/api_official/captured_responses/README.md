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
captured_responses/<model>/<direction>/<method>_<endpoint>.json
```

One file per endpoint per order model per direction. `<model>` is the
order model under test (e.g. `market`, `limit`, `oco`, `quote`);
`<direction>` is `buy` or `sell`; `<method>` is the HTTP verb;
`<endpoint>` is the slugged request path. Filling models (`market`,
`quote`) carry both a `buy/` and a `sell/` sub-path from the round-trip
capture; the resting `limit` carries `buy/` only.

Older models not yet regenerated under this scheme (`oco`, `stop_limit`,
`stop_loss`, `trailing_stop_loss`) keep the flat `<model>/` layout until
their spend-aware capture lands (#335).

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
| `accountNumberForPayment` | `<ACCOUNT_NUMBER>` |
| `portfolioId` | `<PORTFOLIO_ID>` |
| `depotNumber` | `<PORTFOLIO_ID>` |
| `profileId` | `<PROFILE_ID>` |
| `orderId` | `<ORDER_ID>` |

Aliases share a placeholder where the API surfaces the same identifier
under a second field name (`depotNumber` ≡ `portfolioId`,
`accountNumberForPayment` ≡ `accountNumber`) so the redacted view stays
internally consistent.

Redaction replaces *values only*. Field presence, JSON types, and
nesting structure are preserved untouched, so the redacted corpus stays
a faithful shape-level record of what the API returned. To scrub an
additional field, add a row to `_redaction.toml` — no code change.

The redactor scrubs by JSON field name, not by value. RFC 9457 error
bodies embed the original request path in the `instance` string — that
substring is **not** caught by field-name redaction. When recapturing an
error response, audit `instance` values by hand and rewrite any
`/portfolios/{id}/` segment to `/portfolios/<PORTFOLIO_ID>/`.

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
