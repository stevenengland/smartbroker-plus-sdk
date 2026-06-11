# Extract `prepare_X` Helpers — Precursor to the Unasync Migration

**PRD:** #443
**Status:** Accepted

---

## Context

The SDK ships hand-written sync/async resource pairs whose method bodies
duplicate the same non-I/O work — a debug log plus a `build_*_request()`
call — before the one line that differs (`self._http.request(...)` vs the
`await` flavor). The main PRD #442 (Unasync) will generate the async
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
PRD #442 (Unasync) begins. The downstream Unasync migration that this
pattern enables is documented in the main PRD #442 and its own ADR.
