# Extract `prepare_X` Helpers — Precursor to the Unasync Migration

**PRD:** old#443
**Status:** Accepted

> **Amended by** [Tests Reach the SDK Through Its Public Surface](tests-through-the-public-surface.md)
> (2026-11-28, old#702): the per-helper pure-function unit tests mandated below
> are replaced by public resource tests that assert the request on the wire.

---

## Context

The SDK ships hand-written sync/async resource pairs whose method bodies
duplicate the same non-I/O work — a debug log plus a `build_*_request()`
call — before the one line that differs (`self._http.request(...)` vs the
`await` flavor). The main PRD old#442 (Unasync) will generate the async
classes from the sync ones, and that generation is far safer when each
method body is already reduced to a single I/O line over a shared,
pure helper.

## Decision

Introduce a pure `prepare_X()` helper in each existing `_X_requests.py`
module, where `X` is the resource method name. The helper folds the
debug log and the `build_*_request()` call into one function returning
`(ResourceRequest, model_class)` — with the model slot `None` for void
endpoints such as `health.check`. Both the sync and async resource
methods call the *identical* helper and retain only their I/O line.
Each helper gets pure-function unit tests (no mocking, no I/O) in the
matching `tests/resources/test_X_requests.py`; existing resource-method
tests are left unchanged, proving behavior preservation.

## Status

Accepted. Proven first on the three thinnest read-only resources
(`health`, `profile`, `exchange_mapping`); the remaining resources and
the auth orchestrators follow in later precursor slices before the main
PRD old#442 (Unasync) begins. The downstream Unasync migration that this
pattern enables is documented in the main PRD old#442 and its own ADR.

**Auth orchestrators.** The `OAuthClient` pair and the optional
`TwoFactorTokenSource` were extracted first. The firmly-scoped
`TwoFactorClient`/`AsyncTwoFactorClient` pair was extracted in the
dedicated follow-up slice old#509, with the pure-function tests that satisfy
its behavior AC, restoring the uniformly-thin-bodied baseline before
PRD old#442 touches 2FA. No 2FA surface remains deferred.

## Notes

- **Helper name.** The shipped helpers are named `prepare_X` (no leading
  underscore), matching the existing `build_*_request` sibling style in
  the same `_X_requests.py` modules. This is the authoritative name; the
  PRD draft's `_prepare_X` wording predates it.
- **Purity.** "Pure" here means no I/O, no `httpx`, no `await` — the
  helpers are referentially transparent over their inputs *apart from a
  relocated debug log* (a `warning` log in the OAuth helpers). Folding the
  per-method debug line into the helper is deliberate: it removes the
  sync/async duplicated log lines, and logging is flavor-neutral.
