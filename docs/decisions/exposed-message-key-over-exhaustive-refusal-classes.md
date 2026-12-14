# Exposed Message Key over Exhaustive Refusal Classes

**PRD:** old#783  
**Status:** locked

---

## Context

The vendor answers a refusal with an RFC 9457 problem body, and where it
supplies a machine-readable code that code lives in `properties.messageKey`.
The SDK maps thirteen keys to typed exception classes. The vendor's own error
table documents twenty, and the vendor also answers some conditions with no key
at all — the same condition can arrive keyed in one situation and keyless in
another. So the unmapped refusal is the ordinary case, not the edge case.

The SDK has always parsed the key onto the exception it raises, but nothing a
consumer is meant to read said so. The base exception class documented no
attributes while three of its own subclasses documented theirs, and the single
worked example of reading a key lived inside the CLI's private error handler,
which the architecture rules tell consumers not to read. Consumers therefore
transcribed the key table by hand, matched on `str(exc)` — German prose the
glossary explicitly warns is too generic to identify a refusal — or concluded
the capability was absent.

The underlying question is whether the class taxonomy should keep growing until
it covers every key. It has been asked three times and answered twice with a
deferral:

- **The error-mapping centralisation (old#68, April 2026)** observed that a new
  key defaults to `ValidationError`, so "callers cannot distinguish 'limit step
  invalid' from 'stop-limit too low' programmatically without string-matching
  `problem_detail.message_key`", and concluded: "That is an error-surface
  decision, but it is worth making explicitly." It then shipped the
  centralisation without making it.
- **[`typed-exceptions-turbocert-mininv-bp.md`](typed-exceptions-turbocert-mininv-bp.md)
  (PRD old#469)** raised it again as rejected alternative 3 — "Pivot to a
  few-classes + exposed-`messageKey` taxonomy (Stripe-style)" — and deferred it
  on the grounds that it "warrants its own PRD".

This record closes both. It is `locked` rather than `accepted` because the
question's history is precisely one of re-litigation; the status is what stops
a fourth round.

## Decision

The key-to-class map is **partial by design and permanently so**. A key earns a
dedicated exception class when there is a reason for one; reading the key is
the supported way to handle everything else. The SDK exposes the key as a
first-class part of the public error surface so that reading it is an ordinary
thing to do rather than a workaround.

## Locked choices

### 1. `message_key` is a read-only property on the base exception class

`SmartbrokerApiError.message_key` delegates to the problem detail's own key
accessor. It lives on the base class because the problem detail it reads is set
there, so every exception in the hierarchy inherits it, and it is a property
rather than a method to match the accessor it delegates to.

The name is the vendor's own vocabulary, matching the problem detail's accessor
and the CLI's rendered label. `code` and every other synonym are rejected: a
second name for one concept is how a glossary rots.

### 2. It returns `Optional[str]`, never an empty string

`None` covers both "no problem detail was attached" and "the attached one
carries no key". Collapsing those into an empty-string fallback would erase the
keyed/keyless distinction the documentation exists to teach, and would make a
falsy comparison silently correct for the wrong reason.

### 3. The accessor complements the problem detail; it does not deprecate it

The key answers *which* refusal this was and nothing else. The vendor's
suggested next limit, the field-level violations and the HTTP status behind an
unmapped key are reachable only through `problem_detail`, which stays public
and documented. Both are documented together, key first.

### 4. Shipped examples catch the base exception, not `ValidationError`

An unrecognised key falls back to the class its HTTP status implies, so an
unmapped key on a 404 is a `NotFoundError` and a validation-only handler misses
it. `PriceQueryFailedError` makes the same point for a *mapped* key: it sits
beside `ValidationError` rather than under it, because a failed live-price
query is not a request the caller can correct. Every example that inspects a
key therefore catches `SmartbrokerApiError`.

### 5. The vendor key table lives in the error-mapping module

The architecture map assigns vendor-error-to-exception mapping to
`_error_mapping.py` and the exception hierarchy to `_exceptions.py`. The table
is mapping. It previously sat in the hierarchy module and was read across a
private cross-module import — the exact coupling the split exists to prevent.
The move costs an explicit import of the mapped classes, which is an honest
statement of what the table references.

### 6. The relocation is an executable invariant, not only prose

`tests/architecture/test_error_mapping_invariants.py` fails the build if
`_MESSAGE_KEY_MAP` or the superseded `map_message_key_to_exception` is defined
anywhere outside `_error_mapping.py`, so the relocation cannot silently
reverse.

### 7. The superseded mapper is deleted, not repaired

`map_message_key_to_exception` survived the old#68 centralisation with a docstring
promising a `ValidationError` fallback for unrecognised keys — behaviour that
work had just replaced with the status-derived fallback. It had no callers
outside tests and was never re-exported on any public surface. Repairing the
docstring would have preserved a symbol nothing calls; routing the live path
back through it would have regressed documented behaviour.

## Rejected alternatives

1. **Grow the taxonomy to cover all twenty documented keys.** Rejected: it
   cannot close the gap. Seven of the twenty have no captured response body, so
   each class would be designed from the vendor's German prose table, which
   [`documentation_issues.md`](../api_official/documentation_issues.md)
   independently documents as unreliable. Worse, exhaustiveness is unreachable
   in principle — the vendor answers some conditions with no key at all, and
   adds keys on its own schedule. Every class is public API permanently, so the
   cost of guessing wrong is a release. The seven remain deliberately unmapped,
   gated on capturing a real body per key.

2. **Replace the typed classes with the key alone (a strict Stripe-style
   pivot).** Rejected: it breaks every consumer that catches a specific
   subclass today, for no gain the additive accessor does not already deliver.
   The map is affirmed, not resized.

3. **Expose the key as a method, or as a plain attribute set in `__init__`.**
   Rejected: a method reads as work being done, and a stored attribute would
   duplicate state the problem detail already owns and could drift from it. A
   property that delegates has one source of truth.

4. **Document the idiom without adding the accessor.** Rejected: the capability
   was already reachable through `problem_detail.properties`, and documenting
   that path is what consumers had been failing to find. Discoverability by
   autocomplete is the part that actually works; a documentation section only
   helps a reader who already suspects the capability exists.

## Consequences

Consumers get one supported way to identify any refusal, keyed or keyless,
without knowing the shape of the vendor's problem body. Maintainers get a
written answer to the taxonomy question, so a new vendor key is a decision
about whether a class is *warranted* rather than a re-run of this analysis.
Adding a key remains one edit in one module.

The partial map stays visible rather than hidden: a consumer who finds no class
for their key finds the key instead, and the documentation says that is the
intended path.
