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
`<endpoint>` is the slugged request path.

All mutating-tier models follow the `<model>/<direction>/` layout, but
the set of directions present per model reflects how each model is
captured:

- Filling models (`market`, `quote`) carry both `buy/` and `sell/` from
  the round-trip capture.
- The resting `limit` model carries both `buy/` and `sell/`: `buy/`
  from the original LIMIT-BUY capture and `sell/` from the
  bracket-driven SELL capture.
- The four other resting models (`stop_loss`, `stop_limit`, `oco`,
  `trailing_stop_loss`) carry `sell/` only, captured via the same
  MARKET-BUY → resting-SELL → cancel → MARKET-SELL bracket.

### Known absences

The modify-stage responses (`POST_calculate_modification.json`,
`POST_modify.json`, and `GET_modification-history.json`) are captured
for `limit/sell/`, `stop_loss/sell/`, and `stop_limit/sell/`. They are
**intentionally absent** for `oco/sell/` and `trailing_stop_loss/sell/`:
the sandbox vendor returns HTTP 400 on `calculate-modification` for both
models (the capabilities block reports `canChangeTrailingStop: false`
for TRAILING; OCO is rejected at the gateway), so the modify never runs
and the subsequent `modification-history` GET is never reached.
Descriptor + tracer code lands per
`tests/sandbox/mutating/_descriptors.py`; corpus regeneration is parked
on the vendor and tracked under #432 (OCO) and #446
(TRAILING_STOP_LOSS).

## Redaction contract

The corpus is **committed-redacted** — never committed raw, never only
gitignored. A raw corpus would leak sandbox account and portfolio
identifiers; a gitignored corpus cannot be a shared pillar.

Redaction runs as **two chained passes**, both config-driven from
`tests/sandbox/_redaction.toml`. Field redaction runs first and scrubs
identifier values by JSON field name; URL redaction runs second and
scrubs identifier substrings inside URL-shaped strings (notably the
RFC 9457 `instance`). The capture script composes them as
`redact_urls(redact(payload, config), templates)` — field first, URL
second — so a later pass never undoes the earlier one.

### Pass 1 — field redaction

The `[placeholders]` table maps an identifier field name to its stable
placeholder; every occurrence of that key anywhere in the response — at
any nesting depth, in objects or inside lists — has its value replaced.
Currently scrubbed:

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

Replaces *values only*. Field presence, JSON types, and nesting
structure are preserved untouched, so the redacted corpus stays a
faithful shape-level record of what the API returned. To scrub an
additional field, add a row to `_redaction.toml` — no code change.

### Pass 2 — URL redaction

The `[url_redaction]` table lists the vendor OpenAPI spec files
(repo-relative paths under `docs/api_official/swagger/`). Every
`paths:` entry is compiled to a suffix-anchored regex with named
capture groups per `{paramName}` segment; every string scalar in the
response is rewritten so each captured segment becomes an uppercase
snake-case placeholder (`{portfolioId}` → `<PORTFOLIO_ID>`).

This catches the substring leak that field-name redaction cannot reach:
the RFC 9457 `instance` URL, where the request path is embedded inside
a string scalar rather than carried as a structured field. A new
endpoint redacts correctly the moment it appears in the swagger YAML —
no toml edit required. A missing or unparseable spec file fails loudly
at load time, naming the offending file.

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

This operator is the **producer** of this corpus; the mutating-tier
tests (`--sandbox=mutating`) are its **verifiers**. Both share the SELL
resting descriptors, the `bracket_resting_sell` helper, and the
`MERCEDES_BENZ_GETTEX` asset under `tests/sandbox/mutating/`. The split
is by role and failure semantics: this operator writes the corpus
best-effort (recording error bodies as observed reality), while the
tests hard-fail and assert that the committed files here exist and are
redacted — they never rewrite the corpus. See
[`tests/sandbox/mutating/README.md`](../../../tests/sandbox/mutating/README.md#relationship-to-the-captured-responses-corpus)
for the full comparison.
