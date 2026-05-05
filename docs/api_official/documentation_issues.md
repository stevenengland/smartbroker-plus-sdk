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

## See also

- Domain glossary: `../ubiquitous_language.md`
  (§ *Flagged ambiguities* covers the same items from a domain-language
  angle).
- Vendor reference: `b2b_api_doc.md`, `swagger/*.yaml`.
- Original naming-triage report: GitHub issue #94 (closed,
  swagger-strict verdict applied).
