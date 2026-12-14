# Keep a single OrderRequest over a discriminated union

**Issue:** old#460  
**Status:** accepted

---

## Context

The 2026-05 Smartbroker+ B2B swagger splits the single order-request schema
into per-model schemas (`LimitOrderRequest`, `MarketOrderRequest`,
`StopLimitOrderRequest`, `StopMarketOrderRequest`,
`TrailingStopLossOrderRequest`, `OcoOrderRequest`) under a discriminator on the
`model` field.

The SDK models order requests as a single `OrderRequest`
(`_models/_orders.py`) whose optional price fields (`limit`, `stop_limit`,
`trailing_stop`, `trailing_stop_type`) are gated per model by a
`model_validator` driven by the `_ORDER_TYPE_REQUIRED_FIELDS` mapping.

The wire JSON the SDK emits is byte-for-byte what the discriminated per-model
schemas describe. The swagger change is a **documentation-shape change with no
behavior gap** — no field renames, no new fields, no changed serialization.

The question raised by old#460: should the SDK mirror the discriminated union
(one Pydantic model per `model` value under `Field(discriminator="model")`)?

## Decision

**Keep the single `OrderRequest`. Do not mirror the swagger discriminated
union.**

The discriminated union in the swagger is an artifact of how the vendor
authors a spec for code-generated clients (the same idiom Stainless and
openapi-generator emit mechanically). This SDK is a hand-written, ergonomics-
first wrapper; the comparable hand-written SDKs (Stripe, AWS `boto3`, Octokit)
keep a single request shape with optional fields and validate per variant
rather than exploding into one class per branch.

For this API the six order models differ only in which one or two optional
price fields are required. A literal union would:

- produce ~12 near-duplicate classes (each order model × the parallel
  `RealtimeOrderRequest` axis),
- break the ergonomic single-class public API and force a deprecation, and
- double the sync/async parity surface and the test matrix,

all for a behavior-equivalent result — the only gain being per-variant
constructor typing and validation messages that the existing
`model_validator` already produces at runtime.

The validation already in place is the right altitude for the gain on offer.
Per-model factory helpers (e.g. `OrderRequest.limit(...)`) were considered as a
lighter middle ground and deliberately left out of scope: the runtime
validator already rejects wrong field combinations with a clear message, so
factories would add public surface and tests for a marginal autocomplete-only
benefit. They can be revisited if call-site footguns are observed in practice.

## Consequence — STOP_MARKET required-field gap (fixed)

Auditing the required-field mapping while resolving old#460 surfaced a real,
union-independent correctness gap: `_ORDER_TYPE_REQUIRED_FIELDS` had **no entry
for `STOP_MARKET`**, so the SDK accepted a STOP_MARKET order with no stop
price and sent it to the wire.

A live sandbox probe (2026-06) settled the contract empirically: a BUY
STOP_MARKET `calculate` carrying `stopLimit` returns HTTP 200, while the same
request without it is rejected with `"stopLimit is required if model is
STOP_MARKET or STOP_LIMIT"`. This matches the swagger, which lists `stopLimit`
as required on `StopMarketOrderRequest`.

The mapping now requires `stop_limit` for `STOP_MARKET`, enforced before the
wire and guarded by both a unit test and the captured `stop_market/buy/
POST_calculate.json` corpus fixture (observed reality). This is a behavior fix
shipped alongside this decision, not part of the union question.
