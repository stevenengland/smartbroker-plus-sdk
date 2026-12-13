# Modification-history is exercised once, in the shared resting-SELL bracket

**PRD:** old#449
**Status:** accepted

---

## Context

The live-sandbox mutating tier and the captured-responses corpus must cover
the `orders/{number}/modification-history` endpoint for resting-SELL orders.
Five resting models reserve depot units and so share the same self-bracketing
shape — MARKET-BUY inventory → place resting SELL → modify → cancel → flatten:
LIMIT, STOP_LOSS, STOP_LIMIT, plus the vendor-blocked OCO (old#432) and
TRAILING_STOP_LOSS (#1), whose modify stage the sandbox vendor currently
rejects.

The modification-history read could have been wired into each tracer
individually, next to its own modify call, or once into the bracket helper the
tracers already share.

## Decision

Wire the `modification-history` GET once into the shared resting-SELL bracket
(`tests/sandbox/mutating/_bracketing.py`), after the modify leg and before the
cancel, addressing the order by its number. The capture path
(`tests/sandbox/capture_responses.py`) records it as part of the SELL leg's
corpus triplet.

## Consequences

- One bracket step covers all five resting models; there is no per-tracer
  duplication of the modification-history call.
- OCO and TRAILING_STOP_LOSS inherit the step automatically. While their modify
  stage stays vendor-blocked their tracers are `xfail(strict=False)`, so a
  vendor unblock flips them green with no further wiring (see old#432, #1).
- The bracket is the single place to change if the modify/cancel/flatten
  ordering or the history-read contract ever changes.
