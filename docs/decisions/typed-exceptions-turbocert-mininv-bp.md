# Typed Exceptions for Turbo-Certificate and Min-Investment-Exceeds-BP Refusals

**PRD:** old#469  
**Status:** accepted

> **Superseded rationale.** The Rationale below asserts that every mapped
> `messageKey` is a `ValidationError`. That has since been falsified by two
> mapped keys which deliberately are not — `ASSET_NOT_FOUND` (`NotFoundError`)
> and `REQUEST_ERROR` (`PriceQueryFailedError`) — so `except ValidationError`
> is no longer a complete handler for mapped refusals. The Context's reference
> to `map_message_key_to_exception` is also stale: that function was deleted
> and the key table now lives in `_error_mapping.py`. Rejected alternative 3,
> deferred here as warranting its own PRD, is settled by
> [`exposed-message-key-over-exhaustive-refusal-classes.md`](exposed-message-key-over-exhaustive-refusal-classes.md),
> which locks the map as permanently partial and exposes the key on the
> exception. The decision below — the two classes and their parents — stands
> unchanged.

---

## Context

The B2B API returns order refusals on calculate / create / modify as RFC-9457
problem responses carrying a `messageKey`. The SDK maps each known `messageKey`
to a dedicated typed exception in `_MESSAGE_KEY_MAP` (`_exceptions.py`), resolved
by `map_message_key_to_exception`; unmapped keys fall back to the generic
`ValidationError`. Every mapped key today resolves to a flat subclass of
`ValidationError` (`MinimumInvestmentNotReachedError`, `StopLimitTooLowError`,
`BuyingPowerExceededError`, etc.), so `except ValidationError` catches the whole
order-refusal family and each specific reason is also catchable on its own.

Two keys were missing from the map and fell through to the generic
`ValidationError`, leaving callers unable to branch on them by type the way they
branch on the siblings:

- `TURBOCERTIFICATE_NOT_ALLOWED` — turbo-certificate trading is blocked until the
  customer passes the knowledge quiz (change note 2026-05-05).
- `MININVAMOUNT_EXCEEDS_BP` — the minimum investment amount for the asset exceeds
  the customer's current buying power (change note 2026-03-06).

Three design questions were open: the parent class for each new exception, the
class names, and whether to keep the one-class-per-key taxonomy at all.

## Decision

Add two exceptions, both flat subclasses of `ValidationError`, and map them
one-to-one in `_MESSAGE_KEY_MAP`, continuing the established per-key pattern:

- `TurboCertificateNotAllowedError` ← `TURBOCERTIFICATE_NOT_ALLOWED`
- `MinimumInvestmentExceedsBuyingPowerError` ← `MININVAMOUNT_EXCEEDS_BP`

Three alternatives were weighed and rejected:

1. **Turbo error under `AuthorizationError`.** The tradeability response frames
   turbo-gating as an authorization reason (`authorizedReasons`,
   `authorized: false`), which argued for the separate `AuthorizationError`
   family. Rejected: on the order endpoints the refusal arrives as a 400-style
   body `messageKey`, the same channel as every other mapped refusal, not as an
   HTTP-403 authorization failure. Parenting it under `AuthorizationError` would
   make it the lone refusal key that escapes `except ValidationError` and would
   mix body-`messageKey` errors into the HTTP-status-derived auth family.
   Moreover, the authorization / eligibility view of turbo certificates already
   has a typed home on the tradeability surface — the `is_turbo_certificate_blocked`
   accessor and the `TURBOCERTIFICATE_NOT_ALLOWED` authorized-reason constant,
   delivered by PRD old#464 — so this exception does not need to carry that
   semantics; it is the order-error (validation) view only.

2. **`MININVAMOUNT_EXCEEDS_BP` nested under `BuyingPowerExceededError`.** The key
   names a buying-power shortfall, so nesting it would let
   `except BuyingPowerExceededError` catch it too. Rejected: it would introduce
   the first two-level-deep refusal exception and break the parallel with its
   conceptual pair `MinimumInvestmentNotReachedError`, which is a flat
   `ValidationError` subclass. Because the key falls back to generic
   `ValidationError` today, no caller catches it as `BuyingPowerExceededError`
   now, so no existing convenience is lost by keeping it flat.

3. **Pivot to a few-classes + exposed-`messageKey` taxonomy (Stripe-style).**
   Rejected as out of scope: it would break every caller that catches a specific
   subclass and warrants its own PRD.

Class names are descriptive English mirroring the sibling convention (e.g.
`NumbersNotAllowedError`), not key-literal abbreviations.

## Rationale

Keeping both new exceptions as flat `ValidationError` subclasses preserves the
single invariant that makes the refusal taxonomy predictable: every mapped
`messageKey` is a `ValidationError`, so a broad `except ValidationError` keeps
working unchanged while callers gain precise types for the two new reasons. The
spec's authorization wording for turbo certificates belongs to the tradeability
surface, not the order-error channel, so it does not bind the order-refusal
taxonomy. Symmetry between the two minimum-investment keys keeps the family
self-consistent. Extending the per-key map is non-breaking and matches how every
prior key was added; the larger taxonomy question is acknowledged and explicitly
deferred rather than silently settled.
