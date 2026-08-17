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
- `stop_market` carries `buy/` only, captured on the readonly, no-2FA,
  no-placement `calculate` path (a SELL stop-market needs an existing
  holding; the BUY calculate returns a clean `orderData` without one,
  matching how `market/buy` and `limit/buy` are captured). Driven by the
  readonly-capture seam in `tests/sandbox/capture_responses.py`
  (`capture_readonly_stop_market_calculate`). The stop price is carried in
  `stopLimit` and sits above the spot so the vendor accepts it as a valid
  buy-stop trigger. The vendor rejects a STOP_MARKET calculate that omits
  `stopLimit` (`"stopLimit is required if model is STOP_MARKET or
  STOP_LIMIT"`, observed live 2026-06), so the SDK requires it before the
  wire (`_ORDER_TYPE_REQUIRED_FIELDS` in `_models/_orders.py`).

### Surface-family directories

Non-order-model surfaces are laid out as their own top-level
surface-family directory, treating each family as a `<model>` by analogy
with the `<model>/<direction>/` rule above:

```
captured_responses/orders_v2/<scope>/GET_orders_<scope>.json
```

- `orders_v2/` — the V2 portfolio-scoped order list
  (`include_partial_executions=True`, no account scope), which carries
  `partialExecutionSummaries` as a separate top-level field. `<scope>` is
  the order-state segment of the request path (`open`, `executed`, or
  `all`); `executed/` is captured because the sandbox depot holds no open
  orders at capture time but a populated executed history. Driven by the
  readonly-capture seam in `tests/sandbox/capture_responses.py`
  (`capture_readonly_v2_list`).

The list response body carries only order `id` / `number` (left
un-redacted, matching the order-flow corpus) — no account or portfolio
identifier appears in it, so field redaction finds nothing to scrub here.

```
captured_responses/tradeability/turbo/GET_tradeability_check.json
```

- `tradeability/` — the V2 portfolio-scoped tradeability check
  (`GET /b2b/api/v2/portfolios/{id}/tradeability/{isin}`). The `turbo/`
  sub-segment plays the `<direction>` role and holds the response for a
  real turbo-certificate ISIN (the vendor example `DE000GQ749P5`), which
  marks `isTurboCertificate: true` on the asset details. Driven by the
  readonly-capture seam in `tests/sandbox/capture_responses.py`
  (`capture_readonly_tradeability_turbo`). The response body is
  asset-centric and carries no account or portfolio identifier, so field
  redaction finds nothing to scrub here.

```
captured_responses/errors/<messageKey>.json
```

- `errors/` — captured RFC 9457 problem-detail bodies, one file per
  vendor `messageKey`. Error bodies get their own family so they never
  collide with a model's success `POST_calculate.json`. The operator
  records error bodies as observed reality (it already writes every
  response body verbatim); the `errors/` writer routes a captured body to
  `errors/<messageKey>.json` by matching on `properties.messageKey`, not
  the request path, so any endpoint that surfaced the error qualifies.
  The `instance` URL is scrubbed by the URL-redaction pass like every
  other body. Driven by the per-error capture seams in
  `tests/sandbox/capture_responses.py` (e.g.
  `capture_error_mininvamount`).

```
captured_responses/account_transactions_v2/executed/GET_transactions.json
captured_responses/orders_byid/executed/GET_order_byid.json
```

- `account_transactions_v2/` — the V2 account-scoped transaction list
  (`GET /b2b/api/v2/portfolios/{portfolioId}/account/{accountNumber}/transactions`).
  The `executed/` sub-segment plays the `<direction>` role and names the
  only populated scope: the sandbox account holds no open transactions
  (see Known Absences). Captured with an explicit five-row ascending page
  against an account holding 669 rows, so the fixture shows `totalRows`
  counting the *whole* result set rather than the page.
- `orders_byid/` — order lookup by internal id
  (`GET /b2b/api/v1/portfolios/{portfolioId}/orders/byid/{internalId}`).
  The response is a bare `Order` object with no list envelope, and carries
  no field the existing model lacks.

Both fixtures were captured by the reconnaissance probe that characterised
these endpoints ahead of their SDK surfaces. Neither has an operator
capture seam in `tests/sandbox/capture_responses.py` yet: that operator
drives the corpus through the SDK, and the two methods it would call
(`get_account_transactions_v2`, `get_by_internal_id`) do not exist until
the slices that wrap these endpoints land. The seams are written there,
against the real methods, rather than as raw-HTTP duplicates that would be
rewritten immediately. Until then the rerunnable probes in
`tests/sandbox/readonly/` re-verify the live shape against these files,
and the network-free guards in `tests/models/` hold their redaction and
paging contract.

#### Finding — V2 account-scoped list is reachable; the SDK guard is a gap

`list_orders_path` refuses to build
`GET /b2b/api/v2/portfolios/{id}/account/{accountId}/orders/{scope}`,
raising `ValueError` and citing "no V2 account-scoped endpoint". The
reachability probe
`tests/sandbox/reachability/test_orders_v2_account_scoped.py` settles the
question empirically by issuing the path raw. **Finding (sandbox,
2026-06): the endpoint exists and returns HTTP 200** with the V2
order-list structure (`items` + `partialExecutionSummaries`), matching the
vendor 2026-05 note advertising V2 lists "by portfolio and account ID" and
the Bruno "Get … Orders With AccountNo V2" requests. Two request details
are load-bearing, both confirmed live: the account segment is the
**securities** account number
(`Portfolio.security_accounts[].account_number`), not the cash settlement
account (the cash account yields a downstream 400); and the
`orderDirection` query parameter is **required** (omitting it yields the
same generic 400). The SDK guard is therefore a genuine gap. Per PRD #480
`## Out of Scope`, removing the guard and wiring the path is **not** done
here — it is follow-up owned by #456, where this finding is recorded.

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

A **populated** `partialExecutionSummaries` map is intentionally absent
from `orders_v2/executed/GET_orders_executed.json`. The field is present
but empty (`{}`) across every reachable scope (`open`, `executed`,
`all`): no partially-executed order could be provoked on the sandbox — a
partial fill requires an order to execute against insufficient
counterparty volume, which the sandbox matching engine does not produce
on demand. The captured fixture therefore exercises the field's
*presence* (the V2 structure decodes with the key), not a populated
value. Provoking a real partial fill and capturing the populated map is
parked on vendor support and tracked under #481.

The `TURBOCERTIFICATE_NOT_ALLOWED` authorized-reason is intentionally
absent from `tradeability/turbo/GET_tradeability_check.json`. The vendor
2026-05 note documents that an unqualified customer buying a turbo
certificate gets `authorized: false` with `authorizedReasons:
["TURBOCERTIFICATE_NOT_ALLOWED"]`. On the sandbox, the only resolvable
turbo-cert (`DE000GQ749P5`) is genuinely flagged `isTurboCertificate:
true`, but the test account is blocked one gate earlier — it returns
`authorizedReasons: ["FTG_NOT_ACCEPTED"]` (the framework-agreement gate),
which preempts the turbo-quiz gate, so `TURBOCERTIFICATE_NOT_ALLOWED`
never surfaces. Every other turbo-cert ISIN tried returns HTTP 404
(`ASSET_NOT_FOUND`). The captured fixture therefore exercises
`isTurboCertificate`'s *presence*, not the turbo authorized-reason; the
model's ability to surface that reason is guarded by the synthetic unit
tests in `tests/models/test_tradeability.py`
(`is_turbo_certificate_blocked`). Provoking the real reason needs an
FTG-accepted, turbo-quiz-incomplete sandbox account and is parked on
vendor support, tracked under the parent PRD #480 / #483.

The `errors/MININVAMOUNT_EXCEEDS_BP.json` body is intentionally absent.
The error fires only when an asset's **minimum investment amount exceeds
the account's buying power**. On the sandbox the test account's buying
power is large — **~149,718 EUR** (observed live, 2026-06, on a
`MARKET`/`BUY` calculate) — and no resolvable sandbox asset carries a
six-figure minimum: the documented and Bruno-referenced ISINs
(`DE0007100000`, `US0378331005`, `XC000A2YY6Q6`) all have trivial
minimums, and off-list ISINs return HTTP 404 `ASSET_NOT_FOUND` (the same
narrow resolvable-asset wall the turbo-cert note hit above). There is no
lever to lower buying power, so the no-2FA `calculate` path returns a
successful `orderData` instead of the error and the provocation seam
(`capture_error_mininvamount`) writes nothing. The committed-fixture and
typed-exception mapping for this key are therefore guarded by the
network-free unit tests in `tests/exceptions/` (the message-key map in
`_exceptions.py` already routes `MININVAMOUNT_EXCEEDS_BP` to
`MinimumInvestmentExceedsBuyingPowerError`). Capturing the real body
needs a low-buying-power sandbox account or a high-minimum asset; it is
parked on vendor support and tracked under #484 (parent PRD #480). When
such a run lands the body, the `errors/` writer captures it through the
existing seam with no further code change.

Three V2 account-transaction shapes are intentionally absent from
`account_transactions_v2/executed/GET_transactions.json`. **Open
transactions**: the account holds none — `showOpenTransactions=true` with
`showExecutedTransactions=false` returns `totalRows: 0` over an unbounded
date range, so no `open/` sub-segment exists and the open-transaction
filter could not be confirmed as anything more than *accepted*.
**`cancellationType`**: absent from all 669 rows, because none is
`cancellable` — the field appears only on a transaction the vendor still
allows to be reversed, and the sandbox's are all settled or already
cancelled. **`deviseDetails`**: absent from all 669 rows, because every
transaction settles in the account's own EUR — the block carries the FX
rate for a cross-currency booking, which needs a foreign-currency
settlement account the sandbox does not have. The observed
`transactionState` values are `CONFIRMED`, `PRECONFIRMED` and
`CANCELLED`; the other five members of the Swagger enum never appeared.
Provoking any of these needs sandbox state that cannot be produced from
the API surface, so the models that bind these fields are guarded by
synthetic unit tests instead.

An order-by-internal-id response for an **open** order is intentionally
absent from `orders_byid/executed/GET_order_byid.json`. The sandbox depot
holds no open orders, so every reachable order is terminal (`EXECUTED` or
`CANCELLED`). Scanning fifty ids across all seven order models found no
field beyond those the committed fixture and the existing `Order` model
already carry, and the model-specific fields (`limit`, `stopLimit`,
`trailingStop`, `trailingStopType`) appear exactly where the model
declares them optional — so the absent open-order body is a state
variation, not a shape variation.

A **depot booking** — an order-collection record carrying `direction:
ENTERINTOSECACCOUNT` and no `exchange` key — is intentionally absent from
every order fixture (`orders/`, `orders_v2/`, `orders_byid/`). The vendor
files custody movements into the order collection, and a booking that
never reached a venue omits the field entirely; production returns such a
record, but the sandbox depot has never received a transfer in, so no
sequence of API calls produces one. The shape is therefore carried by
synthetic fixtures — `tests/models/test_orders.py`,
`tests/resources/`, and the `_depot_booking_order()` body in
`tests/e2e/_stubs.py` — built from the redacted production record on
#732 rather than lifted from this corpus, which stays sandbox-only. The
specification-versus-production divergence is analysed in
[`../documentation_issues.md`](../documentation_issues.md); the vendor
question is tracked under #733.

### CLI parity

The `sbplus orders list` command (`_cli/_orders_cmd.py`) exposes no
`--include-partial-executions` / V2 flag, so there is **no CLI surface**
for the V2 portfolio-scoped list. The readonly probe in
`tests/sandbox/readonly/test_orders_v2_list.py` is SDK-only; no
CLI-parity test exists and none is invented (a CLI flag would expand the
public surface beyond this slice's scope).

The turbo tradeability surface, by contrast, **does** have a CLI command
(`sbplus tradeability check`, `_cli/_tradeability_cmd.py`), so
`tests/sandbox/readonly/test_tradeability_turbo.py` carries both an
SDK probe and a CLI-parity test against the turbo ISIN.

## Observed venue state

The sandbox tiers read whether the exchange is trading from the vendor
rather than from a local calendar: the *basic* order calculation answers
in both states and reports the settlement date it would use, so a
settlement date later than today means the venue is shut. The probe
lives in `tests/sandbox/_venue.py` and **fails open** — any error,
unexpected shape or unparseable date resolves to "open".

Both directions have now been observed against the live sandbox, on the
reference pair `DE0007100000` @ `GETTEX`. Neither reading is inferred
from the other.

| | Closed venue | Open venue |
|---|---|---|
| Observed | Sat 2026-08-15 | Mon 2026-08-17, 08:09 CEST |
| Reported `tradeDate` | `2026-08-17` — the following Monday | `2026-08-17` — today |
| Probe verdict | closed | open |
| `orders.calculate` | answers normally | answers normally |
| `orders.calculate_realtime` | refused, `Kursabfrage fehlgeschlagen` | answers normally |
| Mutating tier | 24 passed, 13 skipped, 0 failed | 33 passed, 2 skipped, 0 failed, 2 xfailed |
| Venue skips | 13 | 0 — the two skips are an unprovisioned crypto account |
| Stale-price substitutions | taken by the resting models, by design | 0 |
| Portfolio after the run | 0 open orders, 0 positions | 0 open orders, 0 positions |
| Readonly tier | 71 passed, 1 skipped, 1 failed | 73 passed, 2 skipped, 0 failed |

The open-venue column is what the closed-venue reading could only imply.
The settlement date does track the trading day: shut on the Saturday it
named the next trading day, and on that day it named that day. A probe
wrong in the "always closed" direction would have shown up here as a
tier that still skipped its fill-dependent tests, and it did not.

Two details the table is the record for. The trading-day mutating tier
takes **no** stale price — the resolver announces a substitution on the
line where it makes one (`sandbox.spot`, INFO), and a full run emits
none; a green suite alone cannot distinguish that from a tier priced
entirely against last-traded prices. And the portfolio drains on a
trading day, where orders actually fill, as completely as it does on a
closed one, where they rest — read back from the vendor after the run
rather than inferred from the suite being green.

The readonly portfolio reported **0 positions** on the trading day, the
same total measured on 2026-08-15. The positions page walk therefore
still has no live witness and does not acquire one by the venue opening.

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
| `iban` | `<IBAN>` |
| `customerName` | `<CUSTOMER_NAME>` |

Aliases share a placeholder where the API surfaces the same identifier
under a second field name (`depotNumber` ≡ `portfolioId`,
`accountNumberForPayment` ≡ `accountNumber`) so the redacted view stays
internally consistent.

`iban` and `customerName` were added for the V2 account-transaction
bodies, which nest their identifiers two levels down in `accountDetails`
and `accountDetailsCounterParty`. The counterparty block is the sharper
case: on a SEPA credit entry it carries an *external* IBAN and the
counterparty's name — a real person's name reaching the corpus through a
field no other surface exposes. Both keys are scrubbed at every depth,
so the same names in any future response are covered without a further
edit.

Replaces *values only*. Field presence, JSON types, and nesting
structure are preserved untouched, so the redacted corpus stays a
faithful shape-level record of what the API returned. To scrub an
additional field, add a row to `_redaction.toml` — no code change.

### Pass 2 — URL redaction

The `[url_redaction]` table lists the vendor OpenAPI spec files
(repo-relative paths under the hydrated `docs/api_official/_vendor/`,
which is not distributed with this repository — see
[`docs/development.md`](../../development.md)). Every
`paths:` entry is compiled to a suffix-anchored regex with named
capture groups per `{paramName}` segment; every string scalar in the
response is rewritten so each captured segment becomes an uppercase
snake-case placeholder (`{portfolioId}` → `<PORTFOLIO_ID>`).

This catches the substring leak that field-name redaction cannot reach:
the RFC 9457 `instance` URL, where the request path is embedded inside
a string scalar rather than carried as a structured field. A new
endpoint redacts correctly the moment it appears in the swagger YAML —
no toml edit required. An unparseable spec file fails loudly at load
time, naming the offending file; an absent one fails with a message
naming the missing path, `SB_VENDOR_DOCS_REMOTE` and the hydration
script, since that means the vendor documentation has not been
hydrated.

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
