# Reachability sandbox tier

## Purpose

Cascade-level probes that confirm a developer's local credentials and
the live sandbox cooperate end-to-end *before* the readonly or mutating
tiers are run. The tests validate URL shape, the bearer-token mint,
the 2FA-token mint, and that the portfolios endpoint deserialises —
nothing here mutates account state. Distinct from the readonly tier
(which asserts on resource payloads) and the mutating tier (which
creates, modifies, and cancels orders). Not part of CI.

A failure here short-circuits the rest of the sandbox suite: the
top-level sandbox conftest marks `sandbox_readonly` /
`sandbox_mutating` tests as **skipped** with the originating
reachability cause when any `sandbox_reachability` test fails during
the same session.

## Prerequisites

- **Env vars** —
  - `SB_SANDBOX_BASE_URL` (consumed by `test_harness_smoke`; the smoke
    skips when absent).
  - `SB_SANDBOX_CLIENT_ID`, `SB_SANDBOX_CLIENT_SECRET` (consumed by
    `test_token_mint`, `test_portfolios_decode`, and
    `test_2fa_token_mintable`; tests skip with a bootstrap hint when
    either is unset).
- **Portfolio** — *none required*. `test_portfolios_decode` only
  enumerates portfolios visible to the bearer token; it does not need
  a partner-provisioned portfolio.
- **2FA device** — push-notification capable. Required only for
  `test_2fa_token_mintable`, which exercises the full 2FA mint cascade
  (`POST /token-service/api/v1/`) and waits for `APPROVED`. The other
  reachability tests do not touch the 2FA flow.
- **Bearer token** — a valid cached token from a prior
  `sbplus auth login --env=sand` run, OR willingness to complete the
  PKCE browser flow on first run (the in-process loader falls back to
  PKCE automatically; no second command required).
- **`test_bootstrap_validation`** is a pure unit test — `mockito`
  stubs every collaborator. It needs no env vars, no network, and no
  bearer token.

## How to run

```bash
python tools/tests.py --sandbox=reachability
```

Run this tier first when bringing up a new sandbox environment or
rotating credentials — a failure here is more informative than the
downstream skip cascade it triggers.

## CLI parity table — cascade probes

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_harness_smoke.py::test_sandbox_url_contains_sand_domain` | `echo "$SB_SANDBOX_BASE_URL" \| grep -F '.sand.'` | Match returned; assertion passes | Pure env-var shape check. Skips when `SB_SANDBOX_BASE_URL` is unset. |
| `test_token_mint.py::test_token_mint` | `sbplus auth login --env=sand` (first run, PKCE) **then** `sbplus auth list` | Cached bearer token present; `access_token` non-empty | Mints (or loads) a fresh bearer via the `SmartbrokerClient` token cascade; asserts `access_token` and `refresh_token` both non-empty. |
| `test_portfolios_decode.py::test_portfolios_decode` | `sbplus portfolios list` | At least one row rendered; first row decodes to a `Portfolio` | Confirms the full request → JSON → Pydantic decode path. Asserts ≥1 portfolio visible to the credentials. |
| `test_2fa_token_mintable.py::test_two_factor_token_mintable` | `sbplus auth 2fa create` *(approve push on device)* <br>then<br> `sbplus auth 2fa status <id>` | 2FA token id returned with `status=APPROVED` | Exercises the full 2FA cascade: `POST /token-service/api/v1/` then poll `GET /{id}/status` until `APPROVED`. Requires the user to approve the push notification. |

## CLI parity table — bootstrap unit tests

| Test ID | CLI Equivalent | Expected Outcome | Notes |
| --- | --- | --- | --- |
| `test_bootstrap_validation.py::TestValidateEnvVars::test_raises_when_client_id_missing` | — (internal unit test; no CLI surface) | `SystemExit` matching `SB_SANDBOX_CLIENT_ID` | Asserts `validate_env_vars({})` exits with the expected message. |
| `test_bootstrap_validation.py::TestValidateEnvVars::test_passes_when_client_id_present` | — (internal unit test; no CLI surface) | No exception raised | Asserts `validate_env_vars({"SB_SANDBOX_CLIENT_ID": "..."})` returns cleanly. |
| `test_bootstrap_validation.py::TestValidateEnvVars::test_raises_when_both_missing` | — (internal unit test; no CLI surface) | `SystemExit` raised | Asserts `validate_env_vars({})` raises regardless of message contents. |
| `test_bootstrap_validation.py::TestCheckSandGuard::test_raises_when_sand_not_in_url` | — (internal unit test; no CLI surface) | `SystemExit` matching `\.sand\.` | Refuses to bootstrap against a non-`.sand.` host. |
| `test_bootstrap_validation.py::TestCheckSandGuard::test_passes_when_sand_in_url` | — (internal unit test; no CLI surface) | No exception raised | Accepts a well-formed `.sand.` URL. |
| `test_bootstrap_validation.py::TestCheckSandGuard::test_raises_for_empty_url` | — (internal unit test; no CLI surface) | `SystemExit` raised | Refuses to bootstrap with an empty URL. |
| `test_bootstrap_validation.py::TestBootstrapFunction::test_bootstrap_persists_token_to_cache` | — (internal unit test; no CLI surface) | Cached `access_token`/`refresh_token` match the stubbed values | Stubs `wait_for_authorization_code` and `SmartbrokerClient`; verifies the bootstrap flow writes to `FileTokenCache`. |
| `test_bootstrap_validation.py::TestBootstrapFunction::test_bootstrap_overwrites_existing_token` | — (internal unit test; no CLI surface) | Cache contains the *new* token, not the prior one | Same flow with a pre-seeded cache entry; asserts overwrite, not append. |
