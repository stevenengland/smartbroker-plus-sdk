# Wide-Column Audit

## Inclusion rule

A field qualifies for `-o wide` output if and only if it is a **scalar leaf**:
`str`, `int`, `float`, `bool`, an enum, a date, or a datetime. Arrays and
nested objects are excluded from `-o wide`; they belong in `-o detail`.

Scalar leaves are *candidates* for `-o wide`, not automatic adds. The shipped
`wide=` tuple per command is the curated set listed in the originating PRD
(see PRD #177 per-command table). When the swagger evolves and surfaces a
new scalar leaf, treat it as an additive candidate for the next audit run —
weigh it against table width and audit value before adding. Sensitive
fields (e.g. `calculatedTan`) are always excluded; that exclusion is
enforced in `_output.py`.

## Scalar-leaf definition

A scalar leaf is a Pydantic field whose resolved type (after stripping
`Optional`) is one of the primitive categories above. Nested models
(e.g. `bid: QuoteData`) are not scalar and must not appear as a flat column.
Their scalar children (e.g. `bid.value`, `bid.quantity`) may.

## Header convention

Headers use spaced Title Case: split on camelCase word boundaries and
capitalise each word. Uppercase acronyms (`ID`, `ISIN`) are preserved.

Examples: `profileId` → `Profile ID`, `absChangeDay` → `Abs Change Day`.

Sensitive fields (e.g. `calculatedTan`) are never included in tabular
output, regardless of model state.

## Re-running the audit

When the swagger evolves, re-audit each command in scope:

1. Open the relevant leaf of the vendor's b2b swagger spec (hydrate the
   vendor documentation first — see [`docs/development.md`](../development.md)).
2. For each response field, classify scalar vs. nested.
3. Compare against the `wide=` tuple in the corresponding `_*_cmd.py` file.
4. Triage new scalar leaves as additive candidates; remove any column that
   became nested or sensitive. The PRD's per-command table is the
   reference for the curated set; deviations should land via a follow-up
   PRD or design note rather than an opportunistic add.
5. Run `python ./tools/checks.py --short` and `python ./tools/tests.py --short` to confirm no regressions.
