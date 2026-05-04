# Wide-Column Audit

## Inclusion rule

A field qualifies for `--wide` output if and only if it is a **scalar leaf**:
`str`, `int`, `float`, `bool`, an enum, a date, or a datetime. Arrays and
nested objects are excluded from `--wide`; they belong in `--detail`.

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

1. Open the relevant swagger leaf (e.g. `docs/api_official/swagger/`).
2. For each response field, classify scalar vs. nested.
3. Compare against the `wide=` tuple in the corresponding `_*_cmd.py` file.
4. Add missing scalar leaves; remove any that became nested or sensitive.
5. Run `python ./tools/checks.py --short` and `python ./tools/tests.py --short` to confirm no regressions.
