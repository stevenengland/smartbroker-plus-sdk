# Unasync for Sync/Async Parity

**PRD:** #442
**Status:** Implemented

---

## Context

Every public orchestration class in this SDK still ships in two
near-identical sync/async flavors. The duplication is the dominant
ongoing maintenance tax: adding one endpoint costs ~2× the
implementation, test, and wiring work, and parity-drift bugs reach
users because the existing architecture invariants check only
method-name parity, not body drift.

The precursor #443 already collapsed the *request-shaping*
duplication: each resource method now reduces to a single I/O line over
a shared, pure `prepare_X()` helper returning
`(ResourceRequest, model_class)`. That extraction makes per-resource
conversion thin — but the *orchestration* (the methods that drive I/O,
sequence steps, and surface results) is still doubled, and that is
where the cost lives.

Async is chosen as the source-of-truth: it is the more general shape (a
sync execution is a degenerate async one), and it is the direction
httpx itself maintains. The generated sync twins are committed to the
repo so that `pip install -e .` and the `sbplus` CLI entry point work on
a fresh clone without running any build step.

## Decision

Adopt PyPI **unasync** (from python-trio) as the generation mechanism —
the established package, no fork; vanilla token-level mapping is
sufficient for this codebase. Hand-write the async version of each
resource, auth orchestrator, and select transport class; emit the sync
twin via `tools/unasync.py`.

- **Inline config in `tools/unasync.py`** — the token-replacement map
  (unasync defaults extended with the project-specific class renames,
  e.g. `AsyncOrders → Orders`) and the per-file include list live in the
  same file as the runner, matching the `tools/checks.py` /
  `tools/tests.py` convention.
- **Two-line GENERATED header on every twin** (exact text):

  ```
  # GENERATED FROM _orders_async.py — DO NOT EDIT.
  # Run `python tools/unasync.py` to regenerate after editing the source.
  ```

- **`--check` gate** — `python tools/unasync.py --check` runs as a
  pre-commit hook slotted between black and flake8 (so it does not waste
  pyright cycles on stale code), and again in CI before the test suite.
  Exit code 1 if any generated file is stale.
- **Single generic parity invariant** — `tests/architecture/test_unasync_parity.py`
  walks `src/`, lists all `_*_async.py` files, asserts the paired `_*.py`
  exists with the GENERATED header, and asserts regen produces zero
  diff. The converted set grows naturally; no per-file invariant edits.
- **Public-surface split** — the top-level `SmartbrokerClient` and
  `AsyncSmartbrokerClient` in `_client.py` stay hand-written; their
  `_SyncClientResourcesMixin` / `_AsyncClientResourcesMixin` are
  generated. The `AuthPolicy` / `AsyncAuthPolicy` Protocols stay
  hand-written (Protocols must live on both sides for static analysis);
  the concrete impl classes are generated.
- **Hand-written foundation primitives** — a small set of transport-band
  classes stay hand-written with both flavors co-located in one file:
  `_transport/_http_transport.py`, `_resources/_guarded_resource.py`, and
  `_transport/_two_factor_guard.py`. They wrap the HTTP transport and accept
  flavor-divergent callback types — `Callable[[], str]` on the sync side
  versus `Callable[[], Awaitable[str]]` on the async side (the bearer,
  refresher, and 2FA token sources). The generator rewrites identifiers and
  strips `async`/`await`, but it cannot unwrap `Awaitable[T] → T` inside a
  type expression, so a generated sync twin would carry an incorrect
  `Awaitable`-returning signature. These files are therefore excluded from
  `PAIRS` by design, not by omission, and their both-flavors-in-one-file
  shape is pinned by the architecture invariants. Revisit only if the
  generator later gains an `Awaitable`-unwrapping capability, at which point
  these primitives could convert uniformly with the rest of the band.

  For `_http_transport.py` specifically, the final-boss tranche (#529) ran
  the required behavioral spike before deciding: a controlled `MockTransport`
  fixture exercised both `httpx.Client` and `httpx.AsyncClient` across the
  knobs the divergence concern names — `close`/`aclose`, `httpx.Limits`, and
  the timeout types. The two clients behave identically wherever the transport
  observes them; the only divergence is the method *name* `close`/`aclose`, a
  token-renamable identifier, not a behavioral gap. The genuine blocker is the
  retry helper's `Callable[[], Awaitable[_Ret]]` callback signature, which
  token-level unasync cannot unwrap. The determination is therefore **stay
  twin**: no `_http_transport_async.py` is introduced, and the pair stays
  hand-written with both flavors co-located. This is the documented fallback,
  not a failure. The spike lives at
  `tests/transport/test_http_transport_client_parity_spike.py`.

`unasync` is a dev-time build tool, not a runtime import: the published
wheel keeps the same runtime dep set (`httpx`, `pydantic`, `typer`,
`rich`).

## Alternatives Considered

A full evaluation was performed against seven distinct approaches before unasync was selected. The matrix below summarizes the comparison. Industry adoption notes reflect the HTTP-SDK lane specifically (where the choice is most relevant), not the general async-Python landscape.

| Option | Kills the 2× endpoint-add tax? | New runtime dep | New build/CI tooling | Drift impossible? | Pyright stress | Industry adoption (HTTP SDK lane) | Reversible? |
|---|---|---|---|---|---|---|---|
| **1. Runner[M] + Step generators** (the #164 original proposal) | yes | none | none | yes (one body) | high (unbound-M overloads) | research-y; no mainstream HTTP SDK ships this as-is; effect-ADT idea borrowed from the sans-IO ecosystem (h11, wsproto-adjacent) | per-resource flip — yes |
| **2. Unasync** (write async → generate sync) — **SELECTED** | yes | none | small (~150 LoC tool + CI gate) | yes (build re-emits sync) | none | **httpx** (this SDK's own dep!), **httpcore**, **anthropic-python pre-Stainless**, encode/ ecosystem | flip generator off — yes |
| **3. Greenlet trampoline** (SQLAlchemy 2.0 model) | yes | `greenlet` (C-ext) | none | yes (one body) | none | **SQLAlchemy 2.0**, **psycopg3** — ORM/db world; no HTTP SDK uses it | very hard once embedded |
| **4. Codegen** (Stainless / custom) | yes | none | large (spec lang, generator, CI gate, tests-for-the-tool) | yes | none | **openai-python**, **anthropic-python** (now), **stripe-go**, **plaid-python**, **groq**, **mistralai** | once spec-driven, hard to leave |
| **5. anyio / sniffio runtime bridge** | partly | `anyio` (already transitive via httpx) | none | yes (async-only impl) | low | **httpcore** (parts), **anyio**, **starlette** — but not full HTTP SDKs | medium |
| **6. Status-quo + AST-diff parity invariant** | no | none | tiny (~80 LoC test) | yes (drift, not duplication) | none | **requests** (sync-only); **redis-py**, **stripe-python** ship twin without this; you'd be ahead of the pack | trivially |
| **7. Max body-extraction within twin-class shape** | no (~70% of body lines collapse) | none | none | partial (extracted bodies share; I/O lines still twin) | none | the default floor most twin-class SDKs already hit; this PRD captures it as the **precursor PRD** | trivially |

**Why Unasync over each alternative:**

- **vs Runner[M] + Step generators**: Runner[M] is more elegant at the type level and matches an internal pattern already proven by `poll_flow`. But it is novel in the HTTP-SDK lane, the pyright overload resolution risk on unbound `M` is non-trivial, and the proposal's own fallback ("two thin runner facades over a single concrete dispatcher") is a strict subset of the design that gives up the elegance. Unasync delivers the same de-duplication win without the type-system risk, the new mental model (effect ADTs), or the conceptual novelty.
- **vs Greenlet**: Greenlet is the gold standard for ORM/db code where deep call stacks under a single session benefit from stack-walking magic. This SDK's resource methods are thin delegators; the value-per-LoC-saved is much lower than SQLAlchemy's. The C-extension dependency, traceback weirdness, and httpx streaming/cancellation edge cases are real downsides without a comparable upside in this domain.
- **vs Codegen (Stainless / custom)**: Codegen is the industry-dominant answer for HTTP SDKs at scale. It is the right tool when the cost amortizes across many languages or many hundreds of endpoints. At this SDK's scale (one language, ~30 endpoints), the infrastructure cost (spec language, generator, tests-for-the-tool, CI gate, sandbox/observed-corpus sync) outweighs the duplication cost. The pre-built `_X_requests.py` modules are already 80% of what a codegen pipeline would emit — a generator would be re-doing extraction work with more machinery.
- **vs anyio / sniffio runtime bridge**: Runtime detection of async vs sync context adds an implicit dispatch layer that surprises async users who do not expect their event-loop thread to be commandeered. The pattern has legitimate uses (low-level transport code; libraries that don't ship two clients), but for a public HTTP SDK with two explicit client classes, the explicitness of unasync is preferable.
- **vs Status-quo + AST-diff parity invariant**: Closes the drift-detection leak but does not reduce the maintainer cost per new endpoint. The 2× tax stays. Useful as a temporary safety net if Unasync is deferred, but explicitly NOT chosen here because it is a stopgap, not a destination.
- **vs Max body-extraction within twin-class shape**: This is exactly the precursor PRD's content. It captures the durable extraction wins that make the Unasync conversion thinner per PR. It is included in the project as the **precursor**, not as the alternative.

## Status

Implemented. This ADR landed with the tracer band's first PR (tooling +
the `LoggingTransport` / `AsyncLoggingTransport` conversion), which
proved the pipeline. The full migration is now complete and merged to
`main` — every resource, auth orchestrator, client mixin, and auth-policy
impl class is generated from its `_*_async.py` source, with the
foundation primitives (`_http_transport.py`, `_guarded_resource.py`,
`_two_factor_guard.py`) kept twin by the documented `Awaitable[T] → T`
fallback. Status may later move to `Superseded by ADR-NNN` if a future
re-architecture replaces unasync (e.g., adopting Stainless codegen).

The precursor #443 (the `prepare_X` extraction that reduces each
resource body to a single I/O line) is a hard prerequisite and ships
fully before conversion begins.
