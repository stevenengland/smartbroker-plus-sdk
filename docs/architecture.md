# Architecture

> If this file diverges from `src/`, `src/` wins — update this file.

Compact module map for orientation. Deep details live in code and docstrings.

## Public surface

| Module | Responsibility | Key exports |
|---|---|---|
| `smartbroker_plus_sdk` | Package root; re-exports public clients, errors, and auth helpers | `SmartbrokerClient`, `AsyncSmartbrokerClient`, `OAuthClient`, `AsyncOAuthClient`, `CachedToken`, `FileTokenCache`, `ActiveCredential`, `ActiveCredentialStore`, `resolve_cache_dir` |
| `smartbroker_plus_sdk.trading` | Type-only slice: orders, modifications, positions | `Order`, `Orders`, `OrdersV2`, `OrderRequest`, `OrderListFilters`, `PositionListFilters`, models and enums |
| `smartbroker_plus_sdk.market` | Type-only slice: market state and tradeability | `Marketstate`, `Tradeability`, models |
| `smartbroker_plus_sdk.account` | Type-only slice: portfolios, cost reports, transactions, profile | `Portfolio`, `CostReport`, `AccountTransactions`, models |
| `smartbroker_plus_sdk.exceptions` | Public error hierarchy | `SmartbrokerApiError` and subclasses, including `SessionInvalidError` (with `SessionInvalidCause`), `TwoFactorTokenExpiredError` |

Everything else (leading underscore) is **internal** and may change without
notice — do not import from tests outside their own module, examples, or docs.

## Internal layout (`src/smartbroker_plus_sdk/`)

| Path | Role |
|---|---|
| `_auth/` | OAuth2/PKCE auth: token acquisition, refresh, bearer injection. |
| `_auth/_active_credential/` | Active-credential selection and persistence. |
| `_auth/_credential_prefs/` | Per-credential environment + alias preferences; lazy migration of legacy `alias=None` rows. |
| `_cli/_credential.py` | `Credential` / `CredentialEntry`, `ReservedCredential` enum + `RESERVED_BASE_URLS` map, alias validation / derivation / stringification helpers (`display_label`, `display_long`). |
| `_auth/_token_cache/` | File-backed token store (`CachedToken`, `FileTokenCache`). |
| `_auth/_two_factor_token_source.py` | `TwoFactorTokenSource` + `AsyncTwoFactorTokenSource`: cache-first deep module; wraps `TwoFactorClient` + `TokenCache` behind a single `.get(bearer)` entry point. |
| `_client.py` | `SmartbrokerClient` + `AsyncSmartbrokerClient` entry-point clients. |
| `_models/` | Pydantic v2 response/request models per domain (one file per domain). |
| `_resources/` | Per-endpoint resource classes (sync + async, one file per domain). |
| `_transport/` | `httpx` transport: auth policy, retries, TLS, response handling, URL builders. |
| `_error_mapping.py` | Maps vendor HTTP errors to `SmartbrokerApiError` subclasses. |
| `_exceptions.py` | `SmartbrokerApiError` error hierarchy. |
| `_cli/` | Typer + Rich CLI: entrypoints, subcommands, output helpers, error handler. |
| `_cli/_options.py` | Shared `typer.Option` factories — `portfolio_option`, `account_option`, `exchange_option`, `page_size_option` — used as per-parameter defaults so the `--portfolio` / `--account` / `--exchange` / `--page-size` flags and their `SMARTBROKER_*` environment variables behave identically across commands. |

## Key conventions

- **Sync/async parity:** every resource ships in both flavors
  (`SmartbrokerClient` ↔ `AsyncSmartbrokerClient`).
  Changing one without the other is a regression.
- **Cache-first 2FA wire-up:** the CLI factory installs `TwoFactorTokenSource.get` (or
  the async variant) on `TwoFactorGuardedHttpTransport` via
  `SmartbrokerClient.set_two_factor_source`; the guarded transport calls this source
  per request when building headers. The source returns a cached token when it is
  `APPROVED` and within the 5-minute safety margin; otherwise it refreshes via
  `PATCH` or mints a new token. SDK consumers who want the same behaviour call
  `set_two_factor_source` themselves; without it, the guarded transport falls back to
  per-request minting via `TwoFactorClient.acquire_approved_token`.
- **Curated sub-namespaces:** `trading/`, `market/`, `account/` are public type-only slices
  re-exporting models/enums/filters by domain. Resource classes stay internal.
- **Re-export idiom:** `from ._x._y import Z as Z` in `__init__.py` and sub-namespace
  `__init__.py` files so mypy/pyright treats symbols as explicitly public.
- **Response models:** Pydantic v2, `ConfigDict(frozen=True)`.
- **Errors:** raise only within the `SmartbrokerApiError` hierarchy from public
  APIs; never leak `httpx.*` or stdlib exceptions.
- **Transport stack:** `httpx` (sync + async), Pydantic v2, Typer + Rich (CLI).
- **Mocking:** `mockito` for unit tests; `testcontainers` + WireMock for E2E.

## Tests layout (`tests/`)

- Unit tests live beside the modules they cover, in `tests/<area>/`.
- E2E tests under `tests/e2e/`; require Docker and the `--e2e`/`--all` flag of
  `tools/tests.py`.
- Shared fixtures in `tests/conftest.py` (`when`, `unstub`).

## Sandbox capture (`tests/sandbox/`, `docs/api_official/`)

| Path | Role |
|---|---|
| `tests/sandbox/_sandbox_client.py` | Shared mutating-tier client assembly: builds an SDK client wired for sandbox order capture. |
| `tests/sandbox/capture_responses.py` | Sandbox-guarded operator script: drives the SDK against the sandbox and writes the redacted response corpus. |
| `tests/sandbox/_response_recorder.py` | Writes a single captured response to its `<model>/<method>_<endpoint>.json` corpus file. |
| `tests/sandbox/_response_redactor.py` | Pure, config-driven redactor: scrubs identifier fields to stable placeholders. |
| `tests/sandbox/_redaction.toml` | Declarative redaction config (`[placeholders]` table) consumed by the redactor. |
| `docs/api_official/captured_responses/` | Committed-redacted response corpus — the observed-reality API-truth pillar beside swagger and bruno. |

## Scripts (`tools/`)

| Script | Purpose |
|---|---|
| `checks.py` | Black + Flake8 + MyPy + Pyright. `--short` for terse output. Accepts a tool name (`black` / `flake8` / `mypy` / `pyright`) and/or file paths to narrow the run; narrowed `mypy` auto-adds `--follow-imports=silent`. |
| `tests.py` | Pytest wrapper. `--short` filters output; `--e2e` / `--all` pick markers. Accepts path/nodeid targets (e.g. `tests/foo.py::test_bar`); explicit targets drop the default `-m "not e2e"` marker and auto-disable coverage so single-file runs don't trip the 90% gate. |
| `build.py` | Build sdist + wheel and run twine check. |
| `fetch_api_docs.sh` | Refresh committed API documentation (local only). |
| `init_project.sh`, `setup_bare_metal.sh` | Setup helpers. |