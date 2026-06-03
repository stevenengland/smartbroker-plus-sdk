# Vendor API documentation issues

Catalogue of upstream Smartbroker+ API / swagger inconsistencies that
the SDK preserves on principle. The triage rule is "vendor wins": when
the SDK and the vendor docs disagree on a name or shape, the vendor's
spelling stays. This file records the cases where that rule produces
something surprising and the SDK's stance on each.

Sources referenced throughout: `b2b_api_doc.md`,
`swagger/b2b-api-docs.yaml`, `swagger/token-service-api.yaml`,
`swagger/transaction-service-api.yaml`.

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

**Divergence.** The b2b swagger (`b2b-api-docs.yaml`) defines the basic-flow `OrderModel` enum
without a `QUOTE` value. The same swagger schema for `RealtimeOrderRequest` omits the `model`
field entirely, implying that realtime calculate requests carry no order-model discriminator.

The Bruno collection (`sb_brunocollection`) tells a different story: the SELL realtime calculate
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

## Bruno-vs-SDK request audit

Systematic diff (issue #202) of every Bruno sample's request **body and
query string** against the SDK request builder, with the Swagger schema as a
third pillar to expose root cause. Method: read each `.bru` shape, the SDK
builder's on-the-wire shape (Pydantic `serialization_alias` under
`model_dump(by_alias=True, exclude_none=True)`, plus literal query keys), and
the Swagger request schema; then classify any divergence as `sdk-wrong`
(sub-cause `swagger-misled` when SDK matches Swagger but not Bruno),
`bruno-wrong`, `swagger-gap`, or `unknown`. Triage rule: **Bruno wins** over
Swagger. Sources: `sb_brunocollection/`, `src/.../_resources/*_requests.py` +
`_models/`, `swagger/b2b-api-docs.yaml`. Audited 2026-06-03.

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
| GET `/api/v1/marketstate?isin=` | `isin` | `{"isin": isin}` | `isin` (required) | none | — | — |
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
- Vendor reference: `b2b_api_doc.md`, `swagger/*.yaml`.
- Original naming-triage report: GitHub issue #94 (closed,
  swagger-strict verdict applied).
