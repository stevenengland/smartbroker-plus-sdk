# Cause Enums over Subclasses for Directly Raised Errors

**PRD:** old#769  
**Status:** accepted

---

## Context

The SDK's exception hierarchy discriminates error reasons in two different ways,
and until now the choice between them was made case by case with no recorded
rule.

The **messageKey family**: vendor problem responses carry a `messageKey`, and
`_MESSAGE_KEY_MAP` (`_error_mapping.py`) maps each known key to a typed
exception, mostly flat subclasses of `ValidationError`. PRD old#469
([typed-exceptions-turbocert-mininv-bp.md](typed-exceptions-turbocert-mininv-bp.md))
weighed whether to keep that one-class-per-key taxonomy at all, and decided to
continue it.

The **directly raised family**: `TwoFactorError` was raised bare at nine sites
across five modules, carrying five distinct messages that call for at least
three different responses — a device merely awaiting approval, a token a human
actively declined, and a protocol fault no retry will clear. Callers could tell
them apart only by matching message text, which is not a supported contract.
Issue old#543 addressed exactly one branch by adding a subclass,
`TwoFactorApprovalTimeoutError`. Repeating that per branch costs a public class,
a release, and permanent surface area for every new distinction.

Meanwhile `SessionInvalidError` had introduced a third shape: a `cause`
attribute typed as `SessionInvalidCause`, which absorbs new reasons as enum
members instead of as classes.

So two accepted patterns coexisted with no stated boundary between them. A
contributor adding a new error case would find old#469's "continue the per-key
pattern" and reasonably apply it to a case where the cause-enum shape fits
better — or the reverse.

## Decision

**The discriminator follows how the exception is constructed.**

- **Constructed by the polymorphic error factory → subclass.**
  `exception_for_response` and `exception_for_status` (`_error_mapping.py`) are
  declared over `type[SmartbrokerApiError]` and construct whatever class the
  maps return, passing only a message or a problem detail. A class reachable
  from those maps must therefore stay constructible with no additional required
  arguments, which rules out a required `cause`. The per-key subclass taxonomy
  of old#469 stands unchanged.

- **Raised directly at a code site → cause enum.** An exception raised by an
  explicit `raise` in SDK control flow can require a `cause`, because every
  construction site is visible to the type checkers. `SessionInvalidError` and
  `TwoFactorError` take this shape.

Two supporting rules make the boundary enforceable rather than advisory.

1. **`cause` is required and keyword-only, with no default.** This is what turns
   the guarantee from a convention into a build-time check: a raise site added
   later that forgets to classify itself fails mypy and pyright, both of which
   already gate pre-commit and CI. A defaulted `cause` would remove all
   mechanical pressure to classify and let a new site ship unclassified by
   omission — the precise failure this pattern exists to prevent.

2. **An architecture invariant asserts that every class registered in
   `_MESSAGE_KEY_MAP` and `_STATUS_CODE_EXCEPTION_MAP` is constructible from a
   problem detail alone.** Requiring an argument on a subclass narrows the
   signature its base class accepts. That is a Liskov violation whose failure
   mode is a runtime `TypeError` the type checkers cannot see, because the
   factory is declared over the base class. The invariant lives in
   `tests/architecture/test_error_mapping_invariants.py` and makes a future
   registration of a cause-requiring class fail at build time.

Four alternatives were weighed and rejected:

1. **Keep adding a subclass per 2FA branch**, continuing what old#543 started.
   Rejected: it grows the public exception surface permanently for what is one
   failure mode with several reasons, and costs a release per distinction.

2. **Default `cause` to `UNKNOWN`.** Rejected: fully backward compatible, but it
   removes the mechanical pressure to classify and leaves callers with two
   mechanisms — check the type, then check the cause.

3. **Default `cause`, plus an AST-walking test asserting every raise site passes
   one.** Rejected: a bespoke lint that must be kept in sync and can be skipped
   or xfailed, in place of a guarantee the type checkers already give for free.

4. **Cover only the bare raises, leaving the four subclasses uncaused.**
   Rejected: a caller branching purely on `cause` would see an incomplete
   picture and would still need to know that subclasses exist.

## Consequences

`TwoFactorError` and its four subclasses become breaking to **construct**:
`cause` is required, and the problem-detail argument becomes keyword-only. The
latter is chosen for forward signature freedom — a positional argument freezes
its position permanently, while keyword-only leaves the constructor free to gain,
reorder or retire arguments later.

Catching code is unaffected. The subclasses keep their identity, so existing
`except` arms continue to work, and construction is the only surface that
changes.

`UNKNOWN` exists on `TwoFactorCause` but is never passed by code under `src/`,
because every raise site is classified. It is there to give external
constructors a legal value and to absorb a future unclassifiable branch without
an enum change. This differs deliberately from `SessionInvalidCause`, where
`UNKNOWN` arrives through a classifier fallback on an unrecognised server
response.

The architecture invariant retroactively covers `SessionInvalidError`, which has
carried the same latent exposure since it was introduced.
