# Vendor API documentation issues

Catalogue of upstream Smartbroker+ API / swagger inconsistencies that
the SDK preserves on principle. The triage rule is "vendor wins": when
the SDK and the vendor docs disagree on a name or shape, the vendor's
spelling stays. This file records the cases where that rule produces
something surprising and the SDK's stance on each.

Sources referenced throughout: the vendor's B2B API documentation and the
b2b, token-service and transaction-service swagger specs. That material is
not distributed with this repository; when hydrated it sits under
`_vendor/` beside this file (see [`docs/development.md`](../development.md)).

## Inconsistent field name for the "Order model" enum

The same enum (`MARKET`, `LIMIT`, `STOP_MARKET`, `STOP_LIMIT`,
`TRAILING_STOP_LOSS`, `ONE_CANCELS_THE_OTHER`) appears under two
different JSON field names in the b2b swagger:

- `OrderRequest` and `Order` use `model`.
- `CalculatedOrder` uses `orderType`.

**SDK stance.** Each Python class mirrors its own wire field name.
`OrderRequest.model` and `Order.model` carry `model`;
`CalculatedOrder.order_type` aliases `orderType`. The cross-class
attribute asymmetry is intentional. Domain prose calls the concept
**Order model** (see `../ubiquitous_language.md`).

## `units` vs `numbers` for the same quantity

The vendor's prose documentation canonicalises on `units`, and
`OrderRequest.units` matches. The `CalculatedOrder` schema, however,
serialises the same quantity as `numbers`.

**SDK stance.** Each Python class mirrors its own wire field. The
canonical domain term is **Units**.

## `direction` reuses a wide enum on order endpoints

`OrderRequest.direction` and `Order.direction` are typed against the
wide ~70-value `OrderDirection` enum, which also covers cash-booking
transaction types such as `INTEREST`, `SEPADEBITENTRY`, and
`MONEYTRANSFER`. For an actual order, only `BUY` and `SELL` are valid;
the server rejects the rest.

**SDK stance.** Keep the wide enum to match swagger. Validation of the
narrow set is deferred to the server. The SDK does not introduce an
ergonomic `OrderSide` shim.

## Two unrelated schemas both named "Transaction"

The b2b API defines `RestAccountTransaction` (a cash-account booking).
The separate `transaction-service` API defines `Transaction` (a
2FA-approval workflow with statuses `PENDING` / `APPROVED` / `DENIED`
/ `TIMED_OUT`). Both schemas exist verbatim as distinct types in
distinct services.

**SDK stance.** Keep both names. Disambiguate in prose with a
qualifier — "account transaction" vs "approval transaction" — rather
than renaming either type.

**Update (2026-11-25).** The vendor retired the transaction service when
the second factor moved into the login, and SDK 1.0 removes its client
and the `Transaction` models. The entry stays as a record; only the
account transaction remains in the SDK.

## Pagination query parameters: `pageOffset` and `pageSize`

Discovered while implementing the positions list endpoint (PR old#200).
Tracked upstream as #6.

**Gap 1 — no `minimum` declared for `pageOffset`.** The Swagger schema
does not declare a `minimum` constraint for `pageOffset`, but the API
enforces `>=1` at runtime and returns 400 for `pageOffset=0`.

**Gap 2 — no bounds declared for `pageSize`.** The Swagger schema does
not declare `minimum` or `maximum` for `pageSize`. The valid range has
not been fully characterised; an upper limit likely exists.

**Gap 3 — `pageOffset` is a 1-based page number, not a zero-based offset.**
The field name suggests a zero-based byte or record offset, but the API
treats it as a 1-based page index (page 1 is the first page). This naming
mismatch is a vendor documentation error; the SDK preserves the wire field
name `pageOffset` (Python: `page_offset`) and documents the 1-based
semantics explicitly.

**SDK stance.** Defaults are `page_offset=1`, `page_size=20`. The SDK
does not validate `pageSize` bounds (unknown) but does validate that
`page_offset >= 1` to prevent a guaranteed 400. Bruno samples are the
authoritative reference here; see
[conventions](../ubiquitous_language.md).

**Later measurement contradicts Gap 3 wherever it has been measured.**
The V1 and V2 account-transaction endpoints and the V1 **order list** all
treat `pageOffset` as a 1-based *row* offset, not a page index, and the
transaction endpoints enforce bounds Gap 2 records as unknown. Three
independent endpoints agreeing makes this the vendor's paging convention
rather than a quirk of one surface — the Swagger declares only the
bounds and never states the unit, which is what let the page-index
reading stand unchallenged here. Assume a row cursor on any paged vendor
endpoint until measured otherwise. See *V2 account transactions and
order-by-internal-id: sandbox reconnaissance* below; the positions
endpoint remains unmeasured, for want of a sandbox portfolio holding
positions.

This reading was load-bearing in shipped code: `orders.iter_all` and
`positions.iter_all` were built on the page-index assumption and walked
`pageOffset` one step at a time. Against a row cursor that re-read
overlapping rows and terminated early — measured once, at 106 distinct
orders out of 667. Both iterators now advance by the page size (old#664,
fixed in old#666), and `Paging` documents the unit; this entry records only
the vendor behaviour behind the defect, which
`tests/sandbox/readonly/test_orders_list.py` re-establishes.

## The order list's `total` counts the returned page, not the collection

Measured against production and the sandbox on 2026-08-15, both behaving
identically. Tracked upstream as #4.

`GET /b2b/api/v2/portfolios/{id}/orders/{scope}` populates `total` with the
number of items in the answer it just returned, making it a duplicate of
`size`. Swagger describes neither field, and types `total` as `int64` against
`size`'s `int32` — 64 bits for a page length is evidence the field was meant to
carry a collection count and is filled with the wrong number, rather than the
name meaning something unexpected.

One portfolio holding 356 orders:

| Request | `items` | `size` | `total` |
|---|---|---|---|
| `pageSize=20` | 20 | 20 | 20 |
| `pageSize=100` | 100 | 100 | 100 |
| `pageOffset=301&pageSize=100` | 56 | 56 | 56 |

Paging itself is sound: walking `pageOffset` returned 200 distinct orders over
40 pages with no repeats, and the collection ended on a short page
(100 + 100 + 100 + 56).

**The same API counts honestly elsewhere**, which is what makes this a defect
rather than a house convention. `GET /v1/portfolios/{id}/positions` answers a
`pageSize=1` request with `size: 1` and `total: 2`; the V2 transactions
endpoint answers one with a single row and `totalRows: 358`. Only the order
list disagrees with itself. Note this is a measurement of the *count* field
alone — it says nothing about the `pageOffset` unit, which for positions
remains unmeasured.

**SDK stance.** No page walk consults a server-reported count. `iter_pages`,
`iter_all` and `iter_pages_v2` continue while pages come back full and stop on
the first short or empty page, a rule defined once in the shared
page-iteration module. `total` and `total_rows` stay on every page model,
carrying whatever the server sent, as advisory metadata a caller may read and
must not trust. The cost is one extra request when a collection is an exact
multiple of the page size (old#728).

Until old#725, the SDK terminated on this field, so against production a listing
returned its first page and reported success — 20 of 356 orders at the default
page size. Neither the unit suite nor the sandbox probes caught it: the shape
is not environment-specific, but no test walked a multi-page collection with a
page size smaller than the collection.

## `Order.exchange` is declared required but omitted on depot bookings

Measured against production on 2026-08-16 with read-only `GET`s. Tracked
upstream as #5; the SDK-side fix is old#732, from the report in old#726.

Swagger lists `exchange` in the `Order` schema's `required` block, and that
one schema backs every order-returning endpoint. Production nonetheless
omits the key on records the vendor files into the order collection that
never went to a venue. Across one account's entire order history — 365
records over all portfolios — exactly one omitted it:

| Records | `exchange` |
|---|---|
| 364 | present, populated |
| 1 | key absent |
| 0 | present as `null` |

The distinction in the last row is the load-bearing one. The field is
absent from the JSON object rather than sent empty, so tolerating `null`
would not have been enough; the field has to be optional by omission.

The omitting record is not a trade. It carries `direction:
ENTERINTOSECACCOUNT`, `model: MARKET`, `status: EXECUTED`, `fee: 0.0`, no
`limit` and no `validityDateTime`, and its `executionDateTime` precedes its
`creationDateTime` by eight days — a custody movement booked into the order
collection after the fact. On that reading the omission is deliberate:
a booking that never reached an exchange has no exchange to report, and it
will recur for any depot that has ever received a transfer in.

**No vendor source warns of it.** The Bruno collection carries request
bodies only and has no order-list response example, so the usual
Bruno-wins-over-swagger tiebreak has nothing to say; every order example in
the portal documentation shows the field populated. Observed reality is the
sole contradicting pillar here, which is exactly the case the
captured-responses rule exists to arbitrate.

**SDK stance.** `Order.exchange` is `Optional[str]`. The relaxation is
confined to `Order`, the model carrying vendor-returned records: the
request and pre-trade calculation schemas (`OrderRequest`,
`RealtimeOrderRequest`, `CalculatedOrder`, `CalculatedRealtimeOrder`) keep
it required, because there the exchange is chosen by the caller and its
absence would be a client error rather than vendor data. Command-line
output renders the absent value with the same placeholder every other
optional column uses.

**Why this is not the declared-vs-observed rule.** That rule (below,
under `UNDEFINED` on `OrderValidityType`) arbitrates *enum members* — a
wire value the vendor either declares or does not, where an undeclared
sentinel is coerced at the model boundary rather than admitted into a
public value object. This is a different axis: the value is not surprising,
its *presence* is. There is no sentinel to coerce and nothing to keep
vendor-shaped, so the requirement is simply dropped to match observation.
The two rules do not compete.

**Consequence for the whole record class.** `ENTERINTOSECACCOUNT` and its
counterpart `TAKEOFFSECACCOUNT` are the directions this affects, and only
one field has been proven absent so far because only one record has been
observed. Other fields the `required` block promises may likewise not apply
to non-venue bookings; #5 asks the vendor for the list. Until it answers,
the SDK relaxes what has been witnessed rather than pre-emptively loosening
the schema on speculation.

## `QUOTE` missing from the basic-flow swagger enum; `RealtimeOrderRequest.model` absent from schema

Tracked upstream as #9.

**Divergence.** The b2b swagger defines the basic-flow `OrderModel` enum
without a `QUOTE` value. The same swagger schema for `RealtimeOrderRequest` omits the `model`
field entirely, implying that realtime calculate requests carry no order-model discriminator.

The bruno collection tells a different story: the SELL realtime calculate
sample sends `"model": "QUOTE"` in the request body, making `QUOTE` an observable live value for
realtime orders.

**SDK stance.** Bruno is the authoritative witness here — it reflects actual API behaviour rather
than a potentially stale schema. The SDK therefore:

- Includes `QUOTE` in the `OrderModel` enum (ubiquitous-language term: **Order model**).
- Exposes `model: Optional[OrderModel] = None` on `RealtimeOrderRequest` so callers can set
  `"model": "QUOTE"` on the wire. The default `None` means the field is omitted when not needed,
  preserving backwards compatibility with requests that do not supply a model.

The swagger schema's silence on both points is treated as an incomplete description, not as a
constraint.

## `trailingStopType: "UNDEFINED"` sentinel for non-trailing orders

Tracked upstream as #10.

Swagger's `CalculatedOrder.trailingStopType` is typed against the
enum with two members, `PERCENTAGE` and `ABSOLUTE`. The sandbox,
however, returns the string `"UNDEFINED"` for every order model
where trailing-stop does not apply. The behaviour is observed in
every committed success-shaped `calculate` corpus fixture:
`docs/api_official/captured_responses/market/POST_calculate.json`,
`.../limit/POST_calculate.json`, and
`.../stop_limit/POST_calculate.json` all carry
`"trailingStopType": "UNDEFINED"`.

**SDK stance.** The `TrailingStopType` enum stays vendor-shaped
(`PERCENTAGE`, `ABSOLUTE` only). `CalculatedOrder` carries a
Pydantic `field_validator(mode="before")` that maps the wire
sentinel `"UNDEFINED"` to `None` before enum validation runs.
Callers see `trailing_stop_type is None` for non-trailing models —
Python's null for "doesn't apply" — while real trailing-stop
values still validate strictly and any unknown value still raises
`ValidationError`, so future vendor drift is not silently masked.

The opposite treatment of the same wire string on `validityType` is
deliberate; the rule that separates them is in the next section but one.

## `TRAILING_STOP_LOSS` orders are not modifiable, and the endpoint says so with a 400

Measured against the sandbox with `DE0007100000` on `GETTEX`. Tracked
upstream as #1, still open.

`POST .../portfolios/{id}/orders/{orderId}/calculate-modification`
answers **400 "Bad request from downstream service"** for every
freshly-placed `TRAILING_STOP_LOSS` order, with no `messageKey` in the
body to narrow it down. The same call with the same body shape succeeds
for `LIMIT`, `STOP_MARKET` and `STOP_LIMIT` orders on the same portfolio,
so this is a per-model rejection rather than a broken endpoint.

**Not the identifier trap.** Passing `Order.number` where the path wants
`Order.id` returns `400 TRANSACTION_NOT_FOUND` for *every* order model.
That was an SDK-side defect, diagnosed separately and fixed in old#433; the
400 recorded here is what remains once the correct identifier is sent.

**The vendor's own payloads corroborate it, and contradict each other.**
Thirty seconds after placement — long after a `STOP_MARKET` order has
flipped — the modification-properties response reports:

| Field | Value |
|---|---|
| `orderData.status` | `OPEN` |
| `orderData.isModifiable` | `false`, and it never flips |
| `capabilities.canChangeTrailingStop` | `false` |
| `capabilities.allowedTrailingStopTypes` | `[]` |
| `capabilities.canChangeLimit` / `canChangeStopLimit` | `true` |

So the order reports itself as unmodifiable while simultaneously
advertising two modifiable fields, and swagger documents the modification
endpoints with no per-model carve-out at all. Which of the two flags
drives the 400 is the vendor's to answer; #1 asks.

**OCO shows the identical signature.** `ONE_CANCELS_THE_OTHER` is
rejected at the gateway the same way, with the same `isModifiable`
inconsistency. It was tracked as old#432, now closed without a vendor
verdict; the behaviour is unchanged.

**SDK stance.** Nothing is worked around and no modification path is
emulated. The mutating tier's SELL tracers for both models are
`xfail(strict=False)`, so a vendor unblock turns them green with no
further wiring, and the captured-responses corpus therefore holds no
modification fixture for either model — a recorded absence, not a capture
failure. See
[`tests/sandbox/mutating/README.md`](../../tests/sandbox/mutating/README.md)
for the per-model table and
[`docs/decisions/modification-history-shared-resting-sell-bracket.md`](../decisions/modification-history-shared-resting-sell-bracket.md)
for why the bracket keeps the blocked models wired.

## One undeliverable-SELL condition, two 400 shapes, and only one is keyed

Measured against the sandbox with `DE0007100000` on `GETTEX`, and
reproduced on production with two further ISINs, on 2026-08-24. Both
findings were re-confirmed on 2026-08-25: the keyless refusal against
the sandbox and against production, and the key's position in the body
against both environments independently. Recorded from old#754; not raised
with the vendor at the time of writing.

`POST .../portfolios/{id}/orders/calculate/realtime` refuses a SELL the
portfolio cannot deliver with **two different 400 bodies**, chosen by
*why* it cannot deliver, and only one of them carries a `messageKey`.

When the portfolio holds none of the instrument, the refusal is the
framework's generic problem body:

```json
{
  "type": "about:blank",
  "title": "Order invalid",
  "status": 400,
  "detail": "Order not valid"
}
```

When the portfolio holds the instrument but the units are reserved by a
standing OPEN SELL, the same request is refused with the vendor's own
wording and a key:

```json
{
  "title": "Verkauf nicht möglich",
  "status": 400,
  "detail": "Kein ausreichender Bestand im Depot",
  "properties": {"messageKey": "INSUFFICIENT_BALANCE"}
}
```

Both were observed for every order model tried (`QUOTE`, `MARKET`,
`LIMIT`, `STOP_MARKET`), and the basic `calculate` endpoint behaves the
same way. The `instance` member is omitted from both bodies above: it
embeds the portfolio identifier.

**One condition, not two.** A third portfolio holding a single
unreserved unit answers the same SELL calculation successfully. So the
endpoint works and both 400s are genuine refusals of the same underlying
insufficiency — the no-holding case is its degenerate instance,
distinguished only by whether a position row exists at all.

**Where the key sits, confirmed on the wire in both environments.**
RFC 9457 puts extension members at the top level, but this vendor nests
them in a `properties` object, as its own documentation states.
Confirmed on 2026-08-25 by provoking `BUYINGPOWER_EXCEEDED` on a BUY
calculation — against the sandbox and, separately, against production.
Both answered the same way: no `messageKey` at the top level, and a
`properties` object holding it as its only key. A consumer reading the
key from the top level finds nothing, which is why the keyed body above
is written with the nesting rather than flattened.

**The vendor documents the key as conditional, and its own generic
example is keyless.** The B2B API documentation says that *certain*
backend errors carry `messageKey` "in the properties object" in addition
to title and detail, and the general error example beside that sentence
ships `"properties": {}` — an empty bag. The keyless refusal observed
on the sandbox goes one step further and omits `properties` altogether. Nothing depends
on the difference here, but a consumer that assumes the bag is always
present would be wrong. Either way a keyless refusal is declared
behaviour, not a malformed response — the sibling entry above,
`TRAILING_STOP_LOSS` `calculate-modification` (#1), is the other
member of the same family on a different endpoint.

**SDK stance.** No inference is drawn from the generic `title`/`detail`
pair. `"Order invalid"` / `"Order not valid"` is equally a plausible
answer for a malformed request or an unsupported venue, so reading
"insufficient holding" out of it would over-claim and mask unrelated
failures. The keyed shape maps to `InsufficientBalanceError` through the
message-key map, as before; the keyless shape surfaces as the parent
`ValidationError` with its problem detail attached, and discrimination
is left to the caller, which knows what it asked for. Both halves are
pinned in `tests/architecture/test_error_mapping.py`. The domain-language
consequence — that a vendor refusal is not guaranteed to carry a
machine-readable code at all — is recorded in
[`../ubiquitous_language.md`](../ubiquitous_language.md) under
*Flagged ambiguities*.

**Not in the captured-responses corpus.** The `errors/` family is one
file per `messageKey`, routed by matching that key, so the keyless body
has no filename under the convention and no fallback rule was invented
for it. Recorded there as a Known Absence instead; see
[`captured_responses/README.md`](captured_responses/README.md).

## `REQUEST_ERROR` answers a closed venue and a broken quote alike

Measured against the sandbox on 2026-08-30, a Sunday at ~19:00 UTC
(21:00 CEST), with every German venue closed. Recorded from old#774; not
re-run against production, deliberately, to avoid disturbing a live
session for an observation the sandbox already answers.

`POST .../portfolios/{id}/orders/calculate/realtime` refuses a
calculation it cannot price with the vendor's documented
*"Kursabfrage fehlgeschlagen / Bitte versuche es erneut"* key:

```json
{
  "type": "about:blank",
  "title": "Kursabfrage fehlgeschlagen",
  "status": 400,
  "detail": "Bitte versuche es erneut",
  "properties": {"messageKey": "REQUEST_ERROR"}
}
```

`GETTEX`, `LUS` and `DBM` answered identically for `DE0007100000` with
`direction: BUY`, `units: 1`, `model: QUOTE`. `EDS` (Zürich) answered a
different 400 — *"Bad request from downstream service"* — so the shape
is not uniform across venues. The `instance` member is dropped above: it
embeds the portfolio identifier.

**The diagnostic limit.** The same key is the vendor's documented code
for a genuinely transient quote failure, so a shut venue and a broken
feed are indistinguishable from the response alone. Nor is the closed
venue the only condition behind it: the corpus records the identical
refusal for an instrument the environment carries no live price for,
while the same call answered normally for `DE0007100000` in the same
minute — an *open* venue producing the same body. The two observations
are in
[`captured_responses/README.md`](captured_responses/README.md#observed-venue-state)
and its
[fillability section](captured_responses/README.md#observed-instrument-fillability--the-sandbox-settles-one-instrument).

Nothing else in the API closes the gap either. At the same moment
`GET .../tradeability/{isin}` reported the instrument tradeable and
**still listed `GETTEX` among the offered exchanges**, with
`tradeableReasons` empty, and the `Exchange` object carries no trading
hours or open/closed member to consult. A control taken seconds earlier
— `GET /marketstate/crypto-prices/...`, which trades around the clock —
returned `REALTIME` quotes with second-old timestamps, so the sandbox's
pricing path was demonstrably alive while the equity venues refused.
Neither behaviour is stated in the portal documentation.

**SDK stance.** `REQUEST_ERROR` maps to `PriceQueryFailedError`, a
direct `SmartbrokerApiError` branch rather than a `ValidationError`
subclass. The distinction the SDK is willing to make is the narrow one
the response supports: the live-price query failed, and the request was
not the problem. Typing it as a validation failure would read as *do not
replay this request* exactly where the vendor's own `detail` asks for a
retry. Typing it as a venue-closed error would over-claim in the way the
`INSUFFICIENT_BALANCE` entry above argues against — the key covers both
conditions and the SDK cannot tell them apart, so the class name and its
docstring say only what failed, not why. The retry itself stays with the
caller: the realtime calculation is a POST, which the transport never
retries automatically, and a caller polling a shut venue would otherwise
retry every tick for as long as it stays shut. The mapping and the
problem-detail preservation are pinned in
`tests/architecture/test_error_mapping.py`; the hierarchy is pinned in
`tests/exceptions/test_exceptions.py`.

## `UNDEFINED` on `OrderValidityType`, and the declared-vs-observed rule

Swagger's `OrderValidityType` declares six members: the five validity
periods plus `UNDEFINED`. The captured-responses corpus has never
witnessed it — `validityType` appears there only as
`GOOD_FOR_THE_DAY` — and Bruno sends nothing but real validity
periods.

**SDK stance.** `ValidityType` mirrors the declared shape, `UNDEFINED`
included, so a response carrying it parses instead of raising.

**The rule.** `"UNDEFINED"` arrives on the wire in two different
capacities, and the deciding question is whether the vendor *declares*
the value:

| Vendor declares it? | Treatment | Examples |
| --- | --- | --- |
| Yes | Mirror it as a real enum member | `OrderValidityType`; `TransactionType` (swagger `TransactionType`, first member); `ModificationRequestStatus` (swagger `RestModificationRequestStatus`) |
| No — observed only | Keep the enum vendor-shaped, coerce the sentinel at the model boundary | `trailingStopType` (section above) |

A declared member means the SDK is describing the contract it wraps; an
observed-only sentinel means the SDK is compensating for one, and
compensation belongs at the boundary rather than in a public value
object. The first row is not new with `OrderValidityType` — the two
other declared `UNDEFINED` members in `_models/_common.py` were already
mirrored on the same grounds.

**Consequence: the request direction widens too.** `OrderValidityType`
is a single bidirectional component. Request schemas
(`LimitOrderRequest`, `OrderModificationCalculationRequest`,
`RestOrderModificationHistoryRequest`) reference the same one as the
response schemas (`Order`, `CalculatedOrder`). Mirroring it therefore
also makes `UNDEFINED` settable on `OrderRequest.validity_type` and
`ModificationCalculationRequest.validity_type`, and makes
`sbplus orders calculate --validity-type undefined` an advertised
invocation. That is accepted rather than filtered: this SDK is a pure
wrapper, and narrowing an outbound enum the vendor declares
bidirectionally would advertise a contract the vendor does not have.
Whether the value is honoured on ingress is the vendor's answer to
give.

## `GET /v1/marketstate` serves the crypto feed only, and fails with an undocumented 500

Tracked upstream as #7.

**Divergence 1 — the declared scope is generic; the real scope is crypto.** The b2b swagger
declares the endpoint with a plain `isin: string` query parameter and the summary
"Get marketstate", implying any instrument. The only hint of the real restriction is the
`operationId`, `getCryptoPrices`, and the vendor's prose API documentation does
not mention the endpoint at all. In practice it answers the Baader crypto feed and nothing
else; the working response identifies its own source.

Probed read-only against production on 2026-08-05, three calls inside one second on one token:

| ISIN | Instrument | Status |
|---|---|---|
| `IE00BFY0GT14` | SPDR MSCI World UCITS ETF | 500 |
| `DE0007100000` | Mercedes-Benz (equity) | 500 |
| `XC000A2YY6Q6` | Bitcoin (the vendor's own sample ISIN) | 200 |

```json
{ "isin": "XC000A2YY6Q6", "sourceId": "BAADER_CRYPTO", "currency": "EUR",
  "quotationType": "QT_RATE", "quality": "REALTIME",
  "bid": {"value": 55944.942946, "quantity": 0.006, "datetime": "2026-08-05T17:00:51.912Z"},
  "ask": {"value": 55976.281736, "quantity": 0.006, "datetime": "2026-08-05T17:00:51.912Z"} }
```

A transient fault does not correlate with instrument class three times in one second.

**Divergence 2 — the failure status is undocumented, and the body is not a `ProblemDetail`.**
Swagger declares `200`, `401`, `403`, `404` and `412` for this path. The observed answer for an
out-of-scope instrument is none of them:

```json
{ "timestamp": "2026-08-05T17:00:52.127+00:00", "status": 500,
  "error": "Internal Server Error", "path": "/b2b/api/v1/marketstate" }
```

That is a raw Spring error body rather than the RFC 9457 `ProblemDetail` every other error
surface in this API returns. Two consequences for a caller: an out-of-scope instrument cannot
be distinguished from a broken service, and generic 5xx retry logic will retry a request that
can never succeed. The condition swagger models as `404` is the one actually being hit.

**SDK stance.** Vendor wins, as everywhere else: `get_crypto_prices` keeps the vendor's
`isin: str` parameter and performs no client-side instrument-class filtering, because the
restriction is the server's and a future widening should not need an SDK change to become
visible. The scope is recorded here so that a consumer reading the generic swagger does not
have to establish it with a production probe, which is what it cost the first time. Test and
docstring changes that pin the behaviour are tracked in issue old#595. The scope and the error
contract have both been reported to the vendor by a consumer
(`downstream-app` issue 290); assume neither changes.

## No historical price data exists anywhere in the API

Tracked upstream as #8.

Recorded as an absence rather than an inconsistency, because the cost it imposes is the same:
a consumer looking for price history will otherwise establish this by enumerating all 29
documented b2b paths, as one did.

There is no candle, chart, tick or OHLCV endpoint. The two places a price appears at all are
narrow:

- `marketstate` carries one close and one previous close per side, which is a pair of points
  and not a series — and, per the section above, only for crypto.
- `positions` carries a `currentPrice` per row, for instruments the portfolio already holds.

Realtime prices for anything else come from `POST .../orders/calculate/realtime`, which prices
a hypothetical order rather than publishing a quote, and is therefore constrained by the
account: a BUY calculation requires buying power covering the order it prices, and a SELL
calculation requires an unreserved holding.

**SDK stance.** Nothing to wrap — the SDK covers the documented endpoint set, and this gap is
the vendor's rather than the SDK's, so no feature request against the SDK would help. Raised
with the vendor as a feature request via `downstream-app` issue 290. Consumers
needing a series must accumulate it themselves from repeated readings.

## Bruno-vs-SDK request audit

Systematic diff (issue old#202) of every Bruno sample's request **body and
query string** against the SDK request builder, with the Swagger schema as a
third pillar to expose root cause. Method: read each `.bru` shape, the SDK
builder's on-the-wire shape (Pydantic `serialization_alias` under
`model_dump(by_alias=True, exclude_none=True)`, plus literal query keys), and
the Swagger request schema; then classify any divergence as `sdk-wrong`
(sub-cause `swagger-misled` when SDK matches Swagger but not Bruno),
`bruno-wrong`, `swagger-gap`, or `unknown`. Triage rule: **Bruno wins** over
Swagger. Sources: the vendor's bruno collection and b2b swagger spec, plus
`src/.../_resources/*_requests.py` + `_models/`. Audited 2026-06-03.

The two source contradictions it surfaced — swagger's undocumented
`entryFrom`/`entryTo` and Bruno's undocumented bare `/orders` path — are
tracked upstream as #13.

**Headline: no `sdk-wrong` divergence found.** Every request the SDK puts on
the wire matches the authoritative Bruno sample. The old#194 failure mode
(SDK followed Swagger against Bruno) does not recur in request construction.
One reachability gap and several Swagger-only gaps are recorded below.

| Endpoint (method + path) | Bruno body/params | SDK builder | Swagger | Divergence | Class | Follow-up |
|---|---|---|---|---|---|---|
| POST `/api/v1/portfolios/{id}/orders/calculate/basic` (incl. crypto, TSL) | `direction, isin, exchange, model, units, validityType?, custodyCountry?, accountNumber?, trailingStopType?, trailingStop?, stopLimit?, limit?` | `OrderRequest` — identical wire names via `serialization_alias` | `OrderRequest` discriminated union (per-model subtypes) — same names | none | — | — |
| POST `/api/v1/portfolios/{id}/orders/calculate/realtime` | `direction, isin, exchange, units, model?` (`QUOTE`), `custodyCountry?` | `RealtimeOrderRequest` — same; `model: Optional` emitted when set | `RealtimeOrderRequest` **omits `model`**; `QUOTE` absent from basic `OrderModel` enum | SDK exposes `model` to match Bruno; Swagger silent | swagger-gap | none — SDK already follows Bruno (see *`QUOTE` missing…* above) |
| POST `/api/v1/portfolios/{id}/orders/create/{basic,realtime}` | `{ "orderData": {…} }` (+ `customerId?` realtime) | `{orderData: …model_dump(by_alias, exclude_none)}` (+ `customerId?`) | `CalculatedOrderRequest` / `CalculatedRealtimeOrderRequest`: `orderData` | none | — | — |
| GET `/api/v1/portfolios/{id}/positions` and `/account/{aid}/positions` | `pageOffset, pageSize, sortDirection, sortColumns` | `Paging.to_query_params` + `sortDirection`/`sortColumns` — same keys | same four params | none | — | — |
| GET `/api/v1/portfolios/{id}/accounttransactions/{aid}` | `pageOffset, pageSize, sortDirection, sortColumns` | same | same | none | — | — |
| GET `/api/v1/portfolios/{id}/orders/{all,open,executed}` (+ account-scoped, + V2 partial-exec) | `orderDirection, orderStates?, pageOffset, pageSize, sortDirection?, sortColumns?, from?, to?` | `build_list_params` — identical keys | same, plus `entryFrom`/`entryTo` (and `number`/`isin`/`exchange`) | SDK omits `entryFrom`/`entryTo`; neither in Bruno | swagger-gap | optional — add `entry_from`/`entry_to` only if a use case appears |
| GET `/api/v1/portfolios/{id}/orders?orderStates=OPEN,CANCELLED` (bare collection) | `orderDirection, orderStates, pageOffset, pageSize` on the **segment-less** `/orders` path | **not constructible** — `OrderStateScope` forces an `/all\|/open\|/executed` segment; no scope-less builder | **no bare `/orders` path documented** | Bruno exercises an endpoint neither Swagger nor the SDK models | unknown | confirm whether `/orders/all?orderStates=…` is server-equivalent to bare `/orders?orderStates=…`; if not, add a scope-less list option |
| GET `/api/v1/marketstate?isin=` | `isin` | `{"isin": isin}` | `isin` (required) | none — request shape only | — | see *`GET /v1/marketstate` serves the crypto feed only…* above: the endpoint's scope and error contract diverge from swagger even though its request does not |
| GET `/api/v2/portfolios/{id}/tradeability/{isin}` (+ account-scoped) | `checkPortfolio?` | `checkPortfolio` (`str(bool).lower()`) | `checkPortfolio` (boolean) | none | — | — |
| GET `/api/v1/portfolios/{id}/orders/costreport/{exanteId}` | path only | path only | path only | none | — | — |
| No request shape to diff — GET health, GET order-by-number, DELETE cancel-order, GET `exchangeMappingList`, 2FA token create/status/refresh, logout, pending-transactions | no body/query | no body/query | — | none | — | — |

**No-witness note (not a divergence).** The SDK V1 tradeability builder targets
`/api/v1/portfolios/{id}/orders/tradeability?isin=…` — Swagger-documented
(b2b-api-docs.yaml) but **not** exercised by any Bruno sample (the collection
only ships V2 tradeability). It therefore can't be diffed against Bruno; left
as-is on the Swagger witness.

## V2 account transactions and order-by-internal-id: sandbox reconnaissance

Tracked upstream as #11 (the V2 transactions divergences), #12
(order-by-internal-id) and #13 (the V1 deprecation and the sort values
Bruno sends that the server ignores).

Both endpoints were about to be wrapped on the Swagger shape alone. This
is the record of what the sandbox actually does, probed live on
2026-08-13 with non-mutating `GET`s against one portfolio's cash account
(669 transactions, 667 orders, all terminal). The corpus files are
`account_transactions_v2/executed/GET_transactions.json` and
`orders_byid/executed/GET_order_byid.json`; the probes are
`tests/sandbox/readonly/test_account_transactions_v2_list.py`,
`tests/sandbox/readonly/test_order_by_internal_id.py` and — for the V1
claims below — `tests/sandbox/readonly/test_account_transactions_list.py`
and `tests/sandbox/readonly/test_orders_list.py`.

### Where the vendor sources are wrong

Every divergence this spike measured, in one place. "Wrong" here means
the live sandbox contradicts the source, not that the two sources merely
disagree with each other. Each row is expanded in the sections below.

| Source | Says | Sandbox does |
|---|---|---|
| Swagger | V2 sort parameter is `sortColumns` | Ignores it entirely; honours Bruno's `sortFields` |
| Swagger | `maxItems: 3` on the V2 sort array | Not enforced — a fourth value returns 200 |
| Swagger | V2 `pageOffset` / `pageSize` are optional and independent | All-or-nothing; either alone returns 400 |
| Swagger | V2 paging bounds `pageSize` 1..999, `pageOffset` 1..9999 | Maxima enforced; **minima are not** — `pageSize=0`/`-1` and `pageOffset=0` return 200 |
| Swagger + Gap 3 above | `pageOffset` is a 1-based page number | A 1-based **row** cursor — on V1 transactions, V2 transactions and the V1 order list alike (old#664) |
| Swagger | `AccountTransactionsV2.totalRows` (semantics unstated) | The full *filtered* result-set size, stable across offsets |
| Swagger | Order-by-internal-id answers 404 for an unknown id | Always 400 — the 404 is never sent |
| Swagger | V1 `.../accounttransactions/{accountNumber}` is `deprecated: true` | Answers 200 today; Bruno still ships it and no sunset date exists |
| **Bruno** | V1 `sortColumns=bookingDate` (camelCase) | Indistinguishable from unsorted and from garbage; the enum spelling is what sorts |
| **Bruno** | Order list `sortColumns=executionDateTime` | Ignored — while `creationDateTime` and `units`, from the same collection, do sort |
| **Bruno** | *(no request for order-by-internal-id at all)* | The endpoint exists and works |

The three Bruno rows matter beyond this spike: the repository's triage
rule is "Bruno wins over Swagger", and these are the first measured cases
of Bruno being the wrong one. The rule survives — Bruno won on the V2
parameter *name* in the same breath — but it is a heuristic about names,
not a warrant for its values, and it does not hold uniformly even within
one collection: of Bruno's three distinct order-list sort values, two
work and one does nothing.

**How much of this the probes re-verify.** Every parameter status, every
paging rule and every order-by-id claim below carries a case in those two
modules, so re-running the readonly tier re-establishes them against the
live sandbox. What the probes assert is the *relationship* — a narrowed
window returns fewer rows than an unbounded one — not the absolute counts
quoted below, which are the 2026-08-13 observation and will drift as the
sandbox account does. Two claims have no case at all, both marked where
they appear. The German `detail` string on a negative id is left
unasserted deliberately — probe diagnostics never echo a vendor body, so
that string cannot be checked without reintroducing the leak. And the
`106 distinct orders out of 667` measurement of the then-shipped
`orders.iter_all` is a **one-off observation**, not a probe: it recorded a
defect, so a committed test pinning it would have had to fail to be
honest. Its regression shipped with the fix (old#664, fixed in old#666) as the
readonly tier's drain probe, which walks the whole portfolio and compares
against the endpoint's own count. What the readonly tier also
re-establishes is the vendor behaviour underneath it — that the order
list's `pageOffset` advances by rows.

### Parameter status

A parameter is **confirmed** only when it produced an observable change
in the result set. **Accepted** means the server answered 2xx and
nothing more — indistinguishable from being ignored. **Inconclusive**
means the sandbox data could not tell the two apart. Only *confirmed*
parameters may be relied on by the implementing slices.

| Parameter | Status | Evidence |
|---|---|---|
| `sortFields` | confirmed | Ascending and descending under `BOOKING_DATE` return different first rows. An unknown member returns 400, so the server parses it as the typed enum. |
| `sortColumns` | accepted, never applied | Swagger's spelling. A garbage value returns 200 (not parsed at all), and `sortColumns=VALUE_DATE` returns the identical unsorted result set. |
| `sortDirection` | confirmed | `asc` and `desc` invert the order under `sortFields`. |
| `dateFrom` / `dateTo` | confirmed, jointly and separately | A two-week window returns 167 rows against 669 unbounded, and each bound narrows the set on its own — neither needs the other. |
| `dateMode` | confirmed | The same window returns 167 rows under `BOOKING_DATE` and 0 under `VALUE_DATE`. An unknown member returns 400. |
| `showExecutedTransactions` | confirmed | `false` empties the result set; `true` restores all 669. |
| `showOpenTransactions` | inconclusive | The account holds no open transactions, so `true` and `false` are indistinguishable — both return 0 when executed transactions are excluded. |
| `pageOffset` / `pageSize` | confirmed | See *Paging* below. |

#### What the SDK ships from that table

`AccountTransactionV2ListFilters` carries exactly the *confirmed* rows:
`dateFrom`, `dateTo`, `dateMode`, `showExecutedTransactions`, the sort
pair and the paging pair. Each has a readonly sandbox test asserting the
live result set changes when the SDK sends it, so a parameter that stopped
being honoured fails there rather than silently returning unfiltered rows.

**`showOpenTransactions` is deliberately not on the SDK surface.** It is
the one *inconclusive* row: the sandbox account holds no open transaction,
so the two values cannot be told apart, and all that was observed is that
the server accepts the parameter. Shipping it would publish a filter whose
behaviour nobody has seen. The re-entry condition is an account holding at
least one genuinely open transaction; the probe
`test_show_open_transactions_cannot_be_told_apart_on_this_account` fails
the moment that becomes true, which is the signal to reconsider. Recorded
in the parent PRD's Out of Scope as well.

### Sorting — Bruno wins over Swagger

Swagger names the V2 sort parameter `sortColumns`; the Bruno request
"Get Accounttransactions V2" sends `sortFields`. **The sandbox honours
`sortFields`.** This is the same failure mode as old#194 — following
Swagger against Bruno — and the triage rule applies unchanged: Bruno
wins. Its values are `TransactionSortField` members (`BOOKING_DATE`,
`VALUE_DATE`, `TRANSACTION_TYPE`) spelled as the enum, not as camelCase
field names.

**The V1 endpoint takes the same vocabulary, and Bruno is wrong about
it.** The vendor's V1 request sends `sortColumns=bookingDate`, and that
camelCase value is indistinguishable from an unsorted call *and* from an
outright garbage column name — all three return the account's default
newest-first order. `sortColumns=BOOKING_DATE` sorts. So the two versions
differ in the parameter **name** only (`sortColumns` on V1, `sortFields`
on V2), never in the value vocabulary, and the SDK's existing V1
`sort_columns` must be given enum members. This is a second, opposite
instance of the old#194 failure mode: here it is *Bruno* that misleads and
the enum spelling that works, so the "Bruno wins" rule is a heuristic for
the parameter name, not a licence to copy its values.

The V2 read path consumes this finding: `AccountTransactionV2ListFilters`
serialises `sortFields` with `TransactionSortField` members, and a readonly
sandbox test re-verifies that the live server honours what the SDK sends.

V1's `sortDirection` is **inconclusive** on this account. The unsorted
default is already newest-first, so `desc` returns exactly the default
order and cannot be told apart from the parameter being ignored; only
`asc` is observably applied. The probe therefore asserts the vocabulary
finding through `asc` alone.

Swagger declares `maxItems: 3` on the sort array. **It is not enforced**
— four values are accepted with a 200. The SDK should still respect the
declared limit rather than rely on the server's tolerance.

### `sortColumns` is declared everywhere and specified nowhere

Swagger declares `sortColumns` as a bare `array` of `string` — no enum,
no vocabulary, no statement of what an unrecognised value does — in
**all fifteen** of its list-endpoint declarations. Nothing in the
declaration distinguishes a column the server sorts on from one it has
never heard of, and the server does not distinguish them either: it
answers 200 to both.

**The parameter name predicts the failure mode.** Where a sort parameter
is declared as a typed enum, the server parses it and rejects an unknown
member with 400 — V2's `sortFields` (Bruno's name; absent from swagger
entirely) and `dateMode` both do. Where it is declared as a bare string
array — `sortColumns`, everywhere it appears — an unknown value is
accepted and silently dropped.

#### The vocabulary is per endpoint family, and the two families disagree

Account transactions take the **enum member spelling** and ignore the
camelCase field name: `BOOKING_DATE` sorts, `bookingDate` does not (see
the section above). The **order list is the exact reverse.** It takes
camelCase *field* names, matched case-insensitively, and ignores the
enum-style spelling:

| Order list `sortColumns` | Result |
|---|---|
| `creationDateTime`, `units`, `number`, `isin` | honoured |
| `UNITS`, `NUMBER`, `ISIN` | honoured — matching is case-insensitive |
| `CREATION_DATE_TIME`, `CREATION_DATE`, `EXECUTION_DATE_TIME` | ignored |
| `executionDateTime` | ignored — a real field, still not sortable |
| `NOT_A_COLUMN` | ignored |

Two things follow. **There is no single vocabulary rule for this API**:
whichever spelling a slice picks, it is right for one endpoint family and
wrong for the other, so each surface needs its own probe. And **being a
model field is not sufficient** — `executionDateTime` is declared on the
order model, is what Bruno's own "Get Executed Sell Orders" sends, and
changes nothing.

Measured by comparing ascending against descending per column, which is
the only sound test: equality with the *unsorted* order proves nothing,
because the default may coincide with the requested one. Positions were
probed the same way and are **inconclusive** — the sandbox portfolio
holds a single position, so no ordering is observable there.

The consequence for the SDK: **a 200 is not evidence that a sort was
applied.** Only an observable change is, which is why the
parameter-status rubric above separates *confirmed* from *accepted*. A
column name copied from a model field, a swagger property or a Bruno
request is a guess until a probe moves the order — as `bookingDate` and
`executionDateTime` both show, each a value the vendor's own collection
sends and the vendor's own server ignores.

### Paging — three surprises

**Both parameters or neither.** Swagger marks `pageOffset` and
`pageSize` optional and independent. In practice they are all-or-nothing:
either one alone returns 400, both together return 200, and omitting
both returns 200 with **the entire result set** — all 669 rows, no
implicit page. A `Paging` value object that serializes one without the
other turns a valid call into a 400.

**`pageOffset` counts rows, not pages.** With `pageSize=2` and a stable
sort, offset 1 returns rows 1–2 and offset 2 returns rows 2–3 — they
overlap by one row. The offset is a 1-based *row* cursor, so an
exhaustion loop must advance by `pageSize`, not by 1. This contradicts
the 1-based-page-number reading recorded above under *Pagination query
parameters* (Gap 3); the **V1** account-transactions endpoint behaves the
same way, witnessed by its own probe in
`tests/sandbox/readonly/test_account_transactions_list.py`, and so does
the **V1 order list** — which is why `orders.iter_all` walked the cursor
wrongly and returned a fraction of the result set until it was corrected
to advance by the page size (old#664, fixed in old#666). The
positions endpoint could not be
re-checked — the sandbox portfolio holds no positions — so that section
stands unamended for positions, and the discrepancy is flagged here
rather than silently resolved.

**Maxima are enforced, minima are not.** `pageSize=999` and
`pageOffset=9999` return 200; `pageSize=1000` and `pageOffset=10000`
return 400, so the declared ceilings are real. Below the range nothing
is enforced: `pageSize=0` and `pageSize=-1` return 200 with an empty
list, and `pageOffset=0` returns the same rows as offset 1.

### `totalRows` counts the whole result set

Swagger declares `AccountTransactionsV2.totalRows` without saying what
it counts. **The server populates it with the full result-set size, not
the returned page**: a five-row page against this account reports
`totalRows: 669`, unchanged across offsets. The number does respond
to filters — a narrowed date window reports 167 — so it is the size of
the *filtered* set. Re-measured against production on 2026-08-15 and
still true: a one-row page reports `totalRows: 358`.

**The exhaustion loop does not terminate on it anyway.** This endpoint
counts honestly, but the order list fills the same kind of field with the
returned page's length (see *The order list's `total` counts the returned
page* above), and one rule that trusts no count is worth more than three
loops each trusting a different field. `iter_pages_v2` therefore walks by
page shape like the rest (old#728), and `totalRows` is advisory metadata.

### The path segment is the cash account

Both transaction endpoints spell the segment `accountNumber`, while the
SDK's V1 method calls its parameter `account_id`. The working value is
the **cash settlement account**, surfaced identically by
`CustomerProfileAccountNumbers.account_number` and
`Portfolio.accounts[].account_id` — the probe confirms those two are the
same value, so either SDK source may be used. The **securities** account
number (`Portfolio.security_accounts[].account_number`) returns 400.
Note this is the opposite of the V2 account-scoped *order* list recorded
in the corpus README, which requires the securities account and rejects
the cash one — the same-looking segment means different things on the
two surfaces.

### V1 deprecation: Swagger says deprecated, Bruno and the server disagree

Tracked upstream as #13.

The current b2b Swagger marks
`GET /api/v1/portfolios/{portfolioId}/accounttransactions/{accountNumber}`
— the endpoint the SDK actually wraps — with `deprecated: true`. The
vendor's Bruno collection still ships "Get Accounttransactions" against
that exact path, and the sandbox answers it with 200 today. There is no
`/api/v1/portfolios/{id}/account/{accountNumber}/transactions` V1 twin —
that path returns **404**, probed rather than inferred from the swagger's
silence. The `/account/{accountNumber}/transactions` shape exists only on
V2, so the deprecation is a version-to-version migration, not a path
divergence within V1. No sunset date is announced anywhere in the vendor
material. This is the input old#631 consumes for its runtime deprecation
message.

### Order by internal id

Tracked upstream as #12.

Swagger declares this endpoint; nothing else witnessed it — no Bruno
request, and no captured response before this probe.

**The response is a bare `Order`.** A single order object at the top
level, with no `items`/`size`/`total` envelope, and carrying no field
the SDK's existing `Order` model lacks. Fifty lookups spanning all seven
order models found the model-specific fields (`limit`, `stopLimit`,
`trailingStop`, `trailingStopType`) exactly where the model already
declares them optional. The endpoint needs no new response type.

**`internalId` is `Order.id`.** The int64 the order list already
returns, not the string order `number` — passing the number returns 400.
The two are separate identifiers and the path accepts only the former.

**An unresolvable id returns 400, not 404.** Swagger documents a 404
response; the server never sent one. A well-formed but unknown id
returns 400 with the generic "Bad request from downstream service" body,
a negative id returns 400 with an RFC 9457 detail
(`"Transaktion nicht gefunden"`), and a non-numeric segment returns 400
from the framework before routing. A wrapper that maps 404 to its
not-found error will therefore never see it.

## See also

- Domain glossary: `../ubiquitous_language.md`
  (§ *Flagged ambiguities* covers the same items from a domain-language
  angle).
- Vendor reference: the vendor's B2B API documentation and swagger specs
  (`_vendor/`, not distributed with this repository).
- Original naming-triage report: GitHub issue old#94 (closed,
  swagger-strict verdict applied).
