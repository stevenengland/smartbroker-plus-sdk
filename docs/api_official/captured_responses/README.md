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
- `stop_market` carries `buy/` only, captured on the readonly,
  no-placement `calculate` path (a SELL stop-market needs an existing
  holding; the BUY calculate returns a clean `orderData` without one,
  matching how `market/buy` and `limit/buy` are captured). Driven by the
  readonly-capture seam in `tests/sandbox/_readonly_capture.py`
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
  readonly-capture seam in `tests/sandbox/_readonly_capture.py`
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
  readonly-capture seam in `tests/sandbox/_readonly_capture.py`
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
  `tests/sandbox/_readonly_capture.py` (e.g.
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
capture seam in `tests/sandbox/_readonly_capture.py` yet: that operator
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
same generic 400). The SDK guard is therefore a genuine gap. Per PRD old#480
`## Out of Scope`, removing the guard and wiring the path is **not** done
here — it is follow-up owned by old#456, where this finding is recorded.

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
on the vendor and tracked under old#432 (OCO) and #1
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
parked on vendor support and tracked under old#481.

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
vendor support, tracked under the parent PRD old#480 / old#483.

The `errors/MININVAMOUNT_EXCEEDS_BP.json` body is intentionally absent.
The error fires only when an asset's **minimum investment amount exceeds
the account's buying power**. On the sandbox the test account's buying
power is large — **~149,718 EUR** (observed live, 2026-06, on a
`MARKET`/`BUY` calculate) — and no resolvable sandbox asset carries a
six-figure minimum: the documented and Bruno-referenced ISINs
(`DE0007100000`, `US0378331005`, `XC000A2YY6Q6`) all have trivial
minimums, and off-list ISINs return HTTP 404 `ASSET_NOT_FOUND` (the same
narrow resolvable-asset wall the turbo-cert note hit above). There is no
lever to lower buying power, so the no-placement `calculate` path returns a
successful `orderData` instead of the error and the provocation seam
(`capture_error_mininvamount`) writes nothing. The committed-fixture and
typed-exception mapping for this key are therefore guarded by the
network-free unit tests in `tests/exceptions/` (the message-key map in
`_exceptions.py` already routes `MININVAMOUNT_EXCEEDS_BP` to
`MinimumInvestmentExceedsBuyingPowerError`). Capturing the real body
needs a low-buying-power sandbox account or a high-minimum asset; it is
parked on vendor support and tracked under old#484 (parent PRD old#480). When
such a run lands the body, the `errors/` writer captures it through the
existing seam with no further code change.

The keyless SELL-refusal body is **intentionally absent** from `errors/`,
and unlike every other absence recorded here it is not waiting on a
sandbox run. When a portfolio holds none of the instrument, the vendor
refuses the SELL calculation with the framework's generic problem body —
`"Order invalid"` / `"Order not valid"`, with no `messageKey` anywhere in
it (measured on the sandbox and on production, 2026-08-24). That body is
trivially provocable; what blocks it is the naming. The `errors/` family
is one file per `messageKey`, routed by matching that key rather than the
request path, so a keyless body has no filename under the convention and
the writer's key extraction yields nothing. No fallback rule is invented
for it: a name the vendor never gave the body would collide with the next
keyless refusal from a different endpoint, and the corpus would be
asserting a key where none exists. The shape is recorded in prose
instead — both measured bodies, the keyed counterpart and the SDK's
stance are in [`../documentation_issues.md`](../documentation_issues.md),
and the mapping each half receives is pinned in
`tests/architecture/test_error_mapping.py`. Nothing unblocks this one: no
capture run can file the body, only a vendor change that gives the
refusal a key.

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
old#732 rather than lifted from this corpus, which stays sandbox-only. The
specification-versus-production divergence is analysed in
[`../documentation_issues.md`](../documentation_issues.md); the vendor
question is tracked under #5.

The logout answer for a token past its absolute **Session expiry** is
intentionally absent from [Observed logout answers](#observed-logout-answers).
A session ends by itself 30 days after its login, so provoking that answer
means keeping a sandbox login's refresh token for its whole lifetime and
then sending it to the logout endpoint, which the 2026-12-05 probe did
not do. Until it is observed, a refused logout is not read as "the
session had already ended".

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

## Observed instrument fillability — the sandbox settles one instrument

The venue being open is necessary for a MARKET order to fill, and it is
not sufficient. Measured on 2026-08-17 between 08:52 and 09:25 CEST,
with GETTEX trading and the venue probe reading `open`, the sandbox
filled **exactly one** instrument. Every other equity tried was accepted
and then never settled.

| Instrument | `tradeability` | `orders.calculate_realtime` | MARKET BUY, 1 unit |
|---|---|---|---|
| Mercedes-Benz `DE0007100000` | `tradeable: true` | answers | **`EXECUTED` after 1 s** |
| Deutsche Telekom `DE0005557508` | `tradeable: true`, `buy.authorized: true` | refused, `Kursabfrage fehlgeschlagen` | `OPEN` past 60 s, later `CANCELLED`, never filled |
| SAP `DE0007164600` | `tradeable: true`, `buy.authorized: true` | refused, `Kursabfrage fehlgeschlagen` | `OPEN` past 60 s, never filled |
| Siemens `DE0007236101` | `tradeable: true`, `buy.authorized: true` | — | `OPEN` past 60 s, never filled |
| Allianz `DE0008404005` | `tradeable: true`, `buy.authorized: true` | — | `OPEN` past 60 s, never filled |
| BASF `DE000BASF111` | — | — | `OPEN` past 60 s, never filled |

Three readings worth separating, because they disagree with each other:

**`tradeability` does not answer "will this fill".** It reported
`tradeable: true` and `buy.authorized: true` for all five instruments
that never filled, and listed `MARKET` among the models offered on
`GETTEX` for them. It answers whether the portfolio may trade the
instrument. This is the second condition it is silent about — the first
being a closed venue, where it also reports `tradeable: true` (see
[Observed venue state](#observed-venue-state)).

**The realtime quote does answer it.** `calculate_realtime` refuses an
unquoted instrument with the same `Kursabfrage fehlgeschlagen` a closed
venue produces, while answering for Mercedes in the same minute. So the
error does not mean "venue shut" — it means "no live price for this
instrument right now", of which a shut venue is one cause. A MARKET order
needs a live price to fill against, which is why the quote tracks
fillability and tradeability does not.

**The basic calculation answers for all of them** and reports a last
price. Anything deciding fillability must therefore keep the last-price
fallback off, or it resolves a number for precisely the instruments that
cannot fill.

The consequence for the tiers: the sandbox cannot hold two settled
positions at once, in any pair of instruments, because only one of them
can be acquired. Two rows are what a paged listing needs to page, so
`tests/sandbox/mutating/test_positions_paging.py` skips here by
provisioning rather than by choice, and names the unquoted instrument
when it does. The crypto vertical is a separate and independent gap: no
sandbox portfolio carries a `cryptoAccounts` entry, so the crypto leg
cannot settle either.

Both are provisioning gaps on the vendor's side rather than anything the
suite can arrange.

## Observed positions paging — measured on production

The sandbox cannot witness the positions row cursor, per the section
above. It was therefore measured **read-only against a production
portfolio** on 2026-08-17, which held three positions. No order was
placed and nothing was written; only `GET .../positions` was called, at
two page sizes.

This is a behavioural reading, not a corpus entry: **no response files
are committed for it, and the instruments are deliberately not named
here.** They are a real person's holdings, and the paging claims do not
depend on which instruments they are — only on there being three rows.
They are written below as `row 1`, `row 2`, `row 3` in server order.

The offsets are the sequence the SDK itself walks
(`Paging.for_page`: ordinal *n* → `pageOffset = (n−1)·size + 1`).

| `pageSize` | `pageOffset` | Rows returned | Yielded? | `is_final_page` |
|---|---|---|---|---|
| 1 | 1 | 1 — row 1 | yes | no |
| 1 | 2 | 1 — row 2 | yes | no |
| 1 | 3 | 1 — row 3 | yes | no |
| 1 | 4 | 0 | no | **yes** |
| 2 | 1 | 2 — rows 1, 2 | yes | no |
| 2 | 3 | 1 — row 3 | yes | **yes** |

Four readings, and the `pageSize=2` rows are what carry three of them.

**`pageOffset` is a 1-based row cursor on this endpoint, not a page
index.** At `pageSize=2`, offset 3 returned row 3. A page index would
have addressed rows 5–6 and returned nothing. This is the discriminating
observation, and `pageSize=1` cannot make it — there a row cursor and a
page index coincide, which is worth knowing before designing such a
measurement.

**The walk terminates on page shape, and the shape rule saves a
request.** The `pageSize=2` walk ends on a page that is short but *not*
empty, so it stops after two requests. The `pageSize=1` walk has no
short page — the collection is an exact multiple of the page size — so it
pays the extra request and receives the empty page that ends it. Both
branches of `is_final_page` are therefore observed, on one collection.

**No empty page is ever yielded.** The `pageSize=1` walk requested one
and dropped it.

**Positions' `total` is a true collection count.** A request serving one
row reported `total: 3`. That distinguishes this endpoint from the orders
listing, whose `total` is the length of the page just returned — the
behaviour `is_final_page` refuses to trust for any endpoint. Here the
count and the shape agree, so the walk's independence from `total` is
belt-and-braces rather than a workaround.

**The walk is page-size invariant.** Flattening the `pageSize=1` pages
and the `pageSize=2` pages yields the same three rows in the same order,
which is what a flat walk over either has to reproduce.

### The SDK's own iterators, on the same portfolio

The table above is a *vendor-level* reading: raw `pageOffset` / `pageSize`
requests, which is what discriminates a row cursor from a page index. It
says nothing about the code that consumes them, so `positions.iter_pages`
and `positions.iter_all` were then driven directly against the same three
rows, still read-only, at four page sizes.

| `page_size` | Pages yielded | Page shapes | `iter_all` == flattening? | Empty page yielded? | Rows walked vs `total` |
|---|---|---|---|---|---|
| 1 | 3 | 1, 1, 1 | yes | no | 3 == 3 |
| 2 | 2 | 2, 1 | yes | no | 3 == 3 |
| 3 | 1 | 3 | yes | no | 3 == 3 |
| 100 | 1 | 3 | yes | no | 3 == 3 |

The server order is identical at every page size, no row is served
twice, and no page ever exceeds the size requested. `page_size=1` and
`page_size=3` are the two that request a page the walk then drops: at 1
the collection is an exact multiple, at 3 it fills the only page
exactly, so both ask once more and discard the empty answer rather than
yielding it.

Two response fields worth recording while the walk is in view. Each
page's `size` reports the rows *that page* carried, not the size asked
for — the `page_size=2` walk reports `size: 2` then `size: 1`. And each
page's `total` reports **3**, the whole collection, on every page of
every walk. So this endpoint's `total` is a genuine collection count at
page level too, not merely on the single-row request in the table above.

The sandbox scenario in `tests/sandbox/mutating/test_positions_paging.py`
remains the *automated* form of all this, and remains skipped there. What
is recorded here is the measurement it cannot take — taken by hand,
against an environment no test tier may point at.

### The request sequence, read off the wire

Page counts and contents still leave the walk's *mechanism* inferred from
the source. So the requests themselves were recorded, on the same three
rows, by hooking the HTTP client.

| `page_size` | `pageOffset` values emitted | Requests | Pages yielded | Shapes |
|---|---|---|---|---|
| 1 | 1, 2, 3, **4** | 4 | 3 | 1, 1, 1 |
| 2 | 1, **3** | 2 | 2 | 2, 1 |
| 3 | 1, **4** | 2 | 1 | 3 |

This is the measurement that pins two design decisions the earlier tables
could only be consistent with.

**The offsets are row arithmetic, on the wire.** The second request is
`pageOffset=3` at `pageSize=2` and `pageOffset=4` at `pageSize=3` — the
`(n−1)·size+1` sequence `Paging.for_page` computes. An implementation
reading the parameter as a page index would have emitted `2` in both
cases, re-serving rows it had already seen. That is the defect class
old#664 found on the orders listing and old#666 fixed; it is now observed
absent here rather than assumed absent.

**The stop is driven by page shape, and the request count proves it.**
At `pageSize=1` and `pageSize=3` the walk issues one request *beyond* the
pages it yields, receives the empty answer, and drops it. A walk gated on
`total` would not have made that request at all — it had already seen
three of three rows. So request count, and only request count,
distinguishes the two rules on this collection, and it comes out on the
side of `is_final_page`. The `pageSize=2` walk shows the other branch:
its second page is short but not empty, so it stops there with no extra
request.

**No empty page reaches the caller** even though it was fetched. The drop
happens inside the iterator.

### The async twin, live

`iter_pages` and `iter_all` on `AsyncPositions` — the unasync-generated
twin — were driven over the same three rows at `page_size` 1, 2 and 3.
They returned the same rows in the same order with the same page shapes
as the sync originals at every size. The twin's parity is guaranteed
structurally by `tools/unasync.py` and checked in CI; this is that parity
observed against the live vendor rather than derived from the generator.

One claim of that scenario is deliberately **not** covered here and
cannot be: that both holdings are flattened afterwards and the depot
read back to prove it. This reading acquires nothing, so there is
nothing to flatten. That assertion has never been exercised anywhere.

Two other limits worth stating, so this is not read as more than it is.
The collection is three rows and the longest walk is four requests, so
the cursor arithmetic is confirmed for its first steps rather than across
a long walk — the orders drain covers that shape for the same shared
helper. And only the portfolio-level listing was walked; the
account-scoped path that `iter_pages` reaches through `account_number`
was not.

## Observed logout answers

The vendor documents only the logout request
(`POST …/protocol/openid-connect/logout` with `client_id`,
`client_secret` and `refresh_token`), not its answers. These are the
answers a hand-run sandbox probe received on 2026-12-05. They are
recorded by hand rather than captured as fixtures: a repeatable probe
would end the operator's session on every run, and a recorder on the
logout endpoint would hold tokens. Only the status, `error` and
`error_description` are kept.

| Request | Status | `error` | `error_description` |
|---|---|---|---|
| Logout, live session | 204, empty body | | |
| Logout, same token again (session already ended) | 204, empty body | | |
| Refresh with the logged-out token | 400 | `invalid_grant` | Session not active |
| Logout, token that is not a valid refresh token | 400 | `invalid_grant` | Invalid refresh token |
| Logout, ended token, wrong client secret | 401 | `unauthorized_client` | Invalid client or Invalid client credentials |
| Logout, token with a tampered signature | 400 | `invalid_grant` | Invalid refresh token |

So repeating the logout request for a session an earlier logout ended
succeeds exactly like the first, and the refusals seen are real ones: a
token that fails verification and wrong client credentials. They are
examples, not a complete list. None of them says the session had already
ended, which is why the SDK keeps mapping a refused logout to a plain
`AuthenticationError` and keeps the client's tokens. What the endpoint
answers for a session that reached its absolute end by itself was not
observed; it is listed under [Known absences](#known-absences).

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
[`docs/development.md`](../../development.md)). The list is split by
how load-bearing each spec is: `required_spec_files` holds the B2B
spec, and `optional_spec_files` holds the specs of
an API the vendor is retiring — none at present. Every
`paths:` entry is compiled to a suffix-anchored regex with named
capture groups per `{paramName}` segment; every string scalar in the
response is rewritten so each captured segment becomes an uppercase
snake-case placeholder (`{portfolioId}` → `<PORTFOLIO_ID>`).

This catches the substring leak that field-name redaction cannot reach:
the RFC 9457 `instance` URL, where the request path is embedded inside
a string scalar rather than carried as a structured field. A new
endpoint redacts correctly the moment it appears in the swagger YAML —
no toml edit required. An unparseable spec file fails loudly at load
time, naming the offending file; an absent *required* one fails with a
message naming the missing path, `SB_VENDOR_DOCS_REMOTE` and the
hydration script, since that means the vendor documentation has not
been hydrated. An absent *optional* one is skipped with a warning
naming it, and redaction continues with every spec that is present —
so a vendor-side deletion of a retired API's spec does not present
itself as a redaction bug.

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

### Raw responses

The script records every API response unredacted before it redacts it.
The raw copies carry sandbox account and portfolio identifiers, in their
file names as well as their bodies. Responses from the authorization
server's token and logout endpoints are never recorded, so a token refresh
during the run writes no access or refresh token there. The raw copies
exist only while the script runs, in a directory named `sandbox-capture-raw-*`
under Python's temporary directory: the first of `TMPDIR`, `TEMP` and
`TMP` that names a usable directory, otherwise the platform default
(`/tmp` on Linux). On Linux and macOS the directory is private to the
operator (`0700`). On Windows, Python 3.11 before 3.11.10 and 3.12 before
3.12.4 ignore that mode, and the directory inherits the access rules of
its parent; with those versions, set `TMPDIR` (it is checked first) to a
directory only your user can read. The script writes the redacted files
here from that directory and removes it when the run ends: on success, on an error, on
Ctrl-C, and on SIGTERM or SIGHUP. A SIGTERM or SIGHUP does not stop the
run at once: the script finishes the order flow in progress (a BUY that
fills runs on to the SELL that closes it), then cancels its orders,
removes the directory and exits with status `128 + signal number`. A
signal during the order teardown or the directory removal lets both
finish. Ctrl-C or SIGKILL remain the way to stop at once. A signal
the script was started with ignored stays ignored, so a run under `nohup`
survives a closed terminal. Nothing can remove the directory after
SIGKILL or a crash of the interpreter itself. When no capture is running,
list what such a run left behind and delete it (the commands here assume
`TMPDIR` or `/tmp`; substitute the directory if `TEMP` or `TMP` names
it):

```bash
ls -d "${TMPDIR:-/tmp}"/sandbox-capture-raw-*
```

Earlier versions of the script never removed their raw directories. They
sit in the same place under the default `tmp*` names and hold files named
after the request path, such as
`POST_b2b_api_v1_portfolios_…_orders_calculate_basic.json`, or nothing
but a token-endpoint response whose name ends in
`openid-connect_token.json`. This lists those directories without
printing the file names, which embed the portfolio id; check each one and
delete it by hand:

```bash
find "${TMPDIR:-/tmp}" -maxdepth 2 \( -name '*_b2b_api_*.json' -o -name '*openid-connect_token.json' \) -exec dirname {} \; | sort -u
```
