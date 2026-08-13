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

## Pagination query parameters: `pageOffset` and `pageSize`

Discovered while implementing the positions list endpoint (PR #200).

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

## `QUOTE` missing from the basic-flow swagger enum; `RealtimeOrderRequest.model` absent from schema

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
deliberate; the rule that separates them is in the next section.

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
docstring changes that pin the behaviour are tracked in issue #595. The scope and the error
contract have both been reported to the vendor by a consumer
(`downstream-app` issue #290); assume neither changes.

## No historical price data exists anywhere in the API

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
with the vendor as a feature request via `downstream-app` issue #290. Consumers
needing a series must accumulate it themselves from repeated readings.

## Bruno-vs-SDK request audit

Systematic diff (issue #202) of every Bruno sample's request **body and
query string** against the SDK request builder, with the Swagger schema as a
third pillar to expose root cause. Method: read each `.bru` shape, the SDK
builder's on-the-wire shape (Pydantic `serialization_alias` under
`model_dump(by_alias=True, exclude_none=True)`, plus literal query keys), and
the Swagger request schema; then classify any divergence as `sdk-wrong`
(sub-cause `swagger-misled` when SDK matches Swagger but not Bruno),
`bruno-wrong`, `swagger-gap`, or `unknown`. Triage rule: **Bruno wins** over
Swagger. Sources: the vendor's bruno collection and b2b swagger spec, plus
`src/.../_resources/*_requests.py` + `_models/`. Audited 2026-06-03.

**Headline: no `sdk-wrong` divergence found.** Every request the SDK puts on
the wire matches the authoritative Bruno sample. The #194 failure mode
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

## See also

- Domain glossary: `../ubiquitous_language.md`
  (§ *Flagged ambiguities* covers the same items from a domain-language
  angle).
- Vendor reference: the vendor's B2B API documentation and swagger specs
  (`_vendor/`, not distributed with this repository).
- Original naming-triage report: GitHub issue #94 (closed,
  swagger-strict verdict applied).
