# Decisions — PRD #95: PRD: Close CLI blueprint gaps from nextlabs PR #129

*Curated from slice anchors on 2026-04-26.*

### D1 — Place auth public surface flat at root, not in a sub-namespace

- **Category:** decision
- **Source:** prd-from-grill-me
- **Rationale:** Mirrors nextlabs (validated upstream): CachedToken/FileTokenCache/etc. are cross-cutting, not domain-typed; sub-namespace would imply a fifth peer to .trading/.market/.account.
- **Refs:** src/smartbroker_plus_sdk/__init__.py, /tmp/nextlabs_rest_api/src/nextlabs_sdk/__init__.py


### D2 — Cap auto-relogin at single TTY-guarded retry, no backoff

- **Category:** decision
- **Source:** prd-from-grill-me
- **Rationale:** Stripe-CLI / nextlabs pattern: ask once, then give up. Backoff or N>1 retry risks loops on permanent failures and surprises in 2FA flows.
- **Refs:** src/smartbroker_plus_sdk/_cli/_error_handler.py, /tmp/nextlabs_rest_api/src/nextlabs_sdk/_cli/_error_handler.py:156-182


### D3 — Scope third ring to CLI smoke E2E only

- **Category:** decision
- **Source:** prd-from-grill-me
- **Rationale:** SDK + CLI E2E are both unbuilt; full coverage is out of slice budget. 1–2 CliRunner+WireMock tests prove the ring exists; broader coverage is a follow-up.
- **Refs:** tests/e2e/conftest.py, /tmp/nextlabs_rest_api/tests/e2e/test_cli_flows.py


### D4 — Enforce closed-hierarchy invariant via architecture test

- **Category:** arch
- **Source:** prd-from-grill-me
- **Rationale:** cli_error_handler relies on `except SmartbrokerApiError`; a stray non-subclass exception bypasses the handler and leaks a traceback. Test ratchets the invariant.
- **Refs:** src/smartbroker_plus_sdk/_cli/_error_handler.py, src/smartbroker_plus_sdk/_exceptions.py, tests/architecture/


### D5 — Re-auth path reuses _oauth_browser, not a bespoke listener

- **Category:** arch
- **Source:** prd-from-grill-me
- **Rationale:** wait_for_authorization_code already owns the loopback HTTP server + PKCE callback handling. Duplicating the listen-loop in the error handler doubles the surface where ports/SSL/PKCE bugs can hide.
- **Refs:** src/smartbroker_plus_sdk/_cli/_oauth_browser.py, src/smartbroker_plus_sdk/_cli/_error_handler.py


### D6 — Discriminate 2FA expiry from generic TwoFactorError

- **Category:** arch
- **Source:** prd-from-grill-me
- **Rationale:** Retry must fire only on token-expiry, never on user-rejection or vendor-side rejection. Subclass/flag forces the auth layer to label the cause; handler keys on the label, not heuristics.
- **Refs:** src/smartbroker_plus_sdk/_exceptions.py, src/smartbroker_plus_sdk/_auth/, src/smartbroker_plus_sdk/_cli/_error_handler.py

### D7 — E2E ring uses subprocess, not Typer's CliRunner

- **Category:** decision
- **Source:** apply
- **Rationale:** PRD #95 named Typer's `CliRunner` as the e2e test driver, but slice (d) shipped subprocess invocation of the installed `sbplus` console script. The wider boundary is deliberate: it exercises the entrypoint shim, packaging, and env-var plumbing — none of which `CliRunner` reaches. In-process `CliRunner` coverage already saturates `tests/cli/` (18 files) via the `_UnstylingRunner` fixture, so an e2e companion would duplicate that surface. The trade-off is harder failure diagnosis (subprocess stderr vs. caught exceptions); compensated by the dedicated `tests/cli/` ring keeping the in-process boundary covered.
- **Refs:** tests/e2e/conftest.py, tests/e2e/test_cli_flows.py, tests/cli/conftest.py

