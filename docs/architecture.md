# Architecture

> If this file diverges from `src/`, `src/` wins — update this file.

Compact module map for orientation. Deep details live in code and docstrings.

## Public surface

| Module | Responsibility | Key exports |
|---|---|---|
| `smartbroker_plus_sdk` | Package root; re-exports public clients, errors, and auth helpers | `SmartbrokerClient`, `AsyncSmartbrokerClient`, `OAuthClient`, `AsyncOAuthClient`, `CachedToken`, `FileTokenCache`, `ActiveCredential`, `ActiveCredentialStore`, `resolve_cache_dir`, `Environment`, `AuthEndpoints`, `resolve_environment`, `resolve_custom_environment`, `build_authorize_url`, `generate_code_verifier`, `generate_code_challenge` |
| `smartbroker_plus_sdk.trading` | Type-only slice: orders, modifications, positions | `Order`, `Orders`, `OrdersV2`, `OrderRequest`, `OrderListFilters`, `PositionListFilters`, models and enums |
| `smartbroker_plus_sdk.market` | Type-only slice: market state and tradeability | `Marketstate`, `Tradeability`, `ApiVersion`, models |
| `smartbroker_plus_sdk.account` | Type-only slice: portfolios, cost reports, transactions, profile | `Portfolio`, `CostReport`, `AccountTransactions`, models |
| `smartbroker_plus_sdk.exceptions` | Public error hierarchy | `SmartbrokerApiError` and subclasses, including `SessionInvalidError` (with `SessionInvalidCause`) |

Everything else (leading underscore) is **internal** and may change without
notice — never import it from tests, examples, or docs. `tests/architecture/`
is the one structural exemption; see
[Tests Reach the SDK Through Its Public Surface](decisions/tests-through-the-public-surface.md).

## Internal layout (`src/smartbroker_plus_sdk/`)

| Path | Role |
|---|---|
| `_auth/` | OAuth2/PKCE auth: token acquisition, refresh, bearer injection. |
| `_auth/_active_credential/` | Active-credential selection and persistence. |
| `_auth/_credential_prefs/` | Per-credential environment + alias preferences; lazy migration of legacy `alias=None` rows. |
| `_cli/_credential.py` | `Credential` / `CredentialEntry`, `ReservedCredential` enum + `RESERVED_BASE_URLS` map, alias validation / derivation / stringification helpers (`display_label`, `display_long`, `login_command`, and `display_redacted` / `redacted_url` for refusals). |
| `_cli/_checked_target.py` | The issuer rule: `CheckedTarget` pairs a cached `CredentialEntry` with its stored authorization server. Only `check_target` / `check_targets` build one, refusing a selector (`--env`, `--auth-base-url` and their variables) that names another server; any other construction, `dataclasses.replace` included, raises. `require_issuer()` raises the no-stored-server error. `make_client`'s build step, `make_cached_client`, `refresh_bearer`, `bound_secret`, logout's revocation, the status block view, login's refresh-first path and automatic re-login through `ClientSession` take one; login's browser fallback takes its issuer from one. The no-auth builder `make_client_no_auth` and the PKCE exchange still take a loose credential, endpoints and secret. |
| `_auth/_token_cache/` | File-backed token store (`CachedToken`, `FileTokenCache`), schema v3; also persists the session expiry. |
| `_auth/_token_cache/_cache_file_lock.py` | OS lock on `tokens.json.lock` (`fcntl` on POSIX, `msvcrt` on Windows), taken by `FileTokenCache.save`, `delete` and `_replace_if` around their read-modify-replace of the cache file, so writers in other processes never drop each other's rows. `load` and `keys` take no lock. `_replace_if` writes only over a row that is still there and, unless the caller passes no expected access token, still holds the expected one; it reports `ReplaceOutcome.SAVED`, `ROW_CHANGED` or `ROW_GONE` and never recreates a missing row. `auth refresh` and `auth login` commit their token through `_cli/_token_commit.py`; `_cli/_commit_report.py` turns the outcome into the command's message and exit code. Where the filesystem cannot lock at all, the read-modify-replace runs unlocked, as before the lock existed, and one `WARNING` per process says so: concurrent writers may then drop each other's rows, and a conditional write's compare and replace are no longer one step. On POSIX that is `ENOLCK`, `ENOTSUP` / `EOPNOTSUPP` or `ENOSYS` from `flock`, and any other lock error is raised. On Windows the lock is polled with `msvcrt.LK_NBLCK`: `EACCES` (held by another) keeps waiting, any other error falls back; the blocking `LK_LOCK` reports every failure as `EDEADLOCK` and so cannot tell the two apart. The CLI shows that warning on stderr at every verbosity (`_cli/_logging_setup.py`, `_cli/_stderr_warning_handler.py`). |
| `_cli/_token_commit.py` | `TokenCommit`: the one rule for which cached row a command may write the token it obtained over, decided once per command from the row it started from and whether it binds a secret. No row at the start: the token creates it (`save`). A row, and the command binds a secret it was given or prompted for (`auth refresh --rotate-client-secret`, an `auth login` given or typing the secret): it replaces whatever row is there, but never recreates one a logout removed (`_replace_if` with no expected token). A row, and the command reuses the cached secret (a plain `auth refresh`, an `auth login` reusing it): it replaces only the row it started from. A data command's refresh commits through `_replace_if` directly, expecting the token it started from. |
| `_cli/_pkce_login.py` | `run_pkce`: the browser login (authorization-code grant with PKCE), committing its token through a `TokenCommit`. The token-committing twin of `_cli/_refresh_bearer.py`. |
| `_auth/_session_expiry.py` | Session expiry: turns `refresh_expires_in` into an absolute instant, holds the seven-day threshold shared with the CLI, and logs the rate-limited near-end `WARNING`. |
| `_cli/_session_end.py` | How the CLI words the session end: the `auth status` line and the stderr notice in the last seven days. |
| `_client.py` | `SmartbrokerClient` + `AsyncSmartbrokerClient` entry-point clients. |
| `_models/` | Pydantic v2 response/request models per domain (one file per domain). |
| `_resources/` | Per-endpoint resource classes (sync + async, one file per domain). |
| `_resources/_page_iteration.py` | Shared page-iteration helpers: the `PagedFilters` protocol, the preset-paging guard, and the per-page filter computation the orders, positions and account-transactions iterators all drive. |
| `_transport/` | `httpx` transport: auth policy, retries, TLS, response handling, URL builders. |
| `_error_mapping.py` | Maps vendor HTTP errors to `SmartbrokerApiError` subclasses. |
| `_exceptions.py` | `SmartbrokerApiError` error hierarchy. |
| `_cli/` | Typer + Rich CLI: entrypoints, subcommands, output helpers, error handler. |
| `_cli/_options.py` | Shared `typer.Option` factories — `portfolio_option`, `account_option`, `exchange_option`, `page_size_option` — used as per-parameter defaults so the `--portfolio` / `--account` / `--exchange` / `--page-size` flags and their `SMARTBROKER_*` environment variables behave identically across commands. |

## Key conventions

- **Sync/async parity:** every resource ships in both flavors
  (`SmartbrokerClient` ↔ `AsyncSmartbrokerClient`). The async
  `_X_async.py` file is the source of truth; the sync `_X.py` twin is
  generated by `tools/unasync.py` and committed (it carries a
  `DO NOT EDIT` header). Edit the source, run the generator, commit
  both. The top-level client classes in `_client.py` stay hand-written.
  See [`docs/decisions/unasync-for-sync-async-parity.md`](decisions/unasync-for-sync-async-parity.md).
- **One bearer transport:** every resource, the order and order-modification
  resources included, sends through the client's single bearer transport. The
  OAuth client refreshes the access token before a request once it is inside
  the 60-second safety margin, so no request is replayed after a 401.
- **Session expiry:** the OAuth client records the fixed session end from
  every token response and exposes it as `refresh_expires_at`; an ended
  session raises `SessionInvalidError`, which the CLI maps to exit code 11.
  See [`docs/session_lifetime.md`](session_lifetime.md) and
  [`docs/decisions/absolute-session-lifetime-from-the-token-endpoint.md`](decisions/absolute-session-lifetime-from-the-token-endpoint.md).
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
- Tests reach the SDK through its public surface only, enforced by
  `tests/architecture/test_tests_use_the_public_surface.py`. One fake network,
  `tests/_fake_broker.py`, answers both tiers, with vendor bodies from
  `tests/_wire_shapes.py`. SDK tests build clients over it with
  `tests/_public_client.py` and `tests/transport/_wire.py` and assert on the
  requests it recorded; CLI tests run `python -m smartbroker_plus_sdk`
  in-process through the `sbplus`, `broker`, `serve`, `seed` and `browser`
  fixtures of `tests/cli/conftest.py`. Stubs stop at stdlib and third-party
  seams.
- `tests/examples/` runs every runnable example in `examples/` offline over
  the same fake network.

## Sandbox capture (`tests/sandbox/`, `docs/api_official/`)

| Path | Role |
|---|---|
| `tests/sandbox/_sandbox_client.py` | Shared mutating-tier client assembly: builds an SDK client wired for sandbox order capture. |
| `tests/sandbox/capture_responses.py` | Sandbox-guarded operator script: drives the SDK against the sandbox and writes the redacted response corpus. Raw responses exist only in a private temporary directory that the script removes when the run ends. |
| `tests/sandbox/_capture_session.py` | Per-run capture state: the session that collects descriptor failures and memoises spot prices, the stop request, and the raw-directory contract. |
| `tests/sandbox/_descriptor_driver.py` | Drives each capture-manifest order descriptor through resolve, calculate and place, then settles, cancels or self-brackets it, recording failures without aborting the run. |
| `tests/sandbox/_readonly_capture.py` | Readonly and error-provoking capture surfaces: one SDK call each into a private raw directory, redacted into its corpus family. |
| `tests/sandbox/_corpus_writer.py` | Redacts raw capture responses (fields, then URLs) and writes them into the corpus by order model and direction or by surface family. |
| `tests/sandbox/_url_spec.py` | Resolves the `[url_redaction]` vendor swagger specs: required ones fail closed when absent, optional ones are skipped with a warning. |
| `tests/sandbox/_stop_request.py` | Records the capture script's SIGTERM or SIGHUP instead of raising it, so the run stops only between complete order flows and its teardown always finishes. |
| `tests/sandbox/_response_recorder.py` | httpx response hook: while `SB_SANDBOX_CAPTURE_DIR` names an existing directory, writes each raw, unredacted response body to `<METHOD>_<path>.json` in it. It skips responses from the authorization server's OpenID Connect token and logout endpoints before reading their bodies, and it never creates the directory. The capture script creates it, redacts the corpus from there and removes it. |
| `tests/sandbox/_response_redactor.py` | Pure, config-driven redactor: scrubs identifier fields to stable placeholders. |
| `tests/sandbox/_redaction.toml` | Declarative redaction config (`[placeholders]` table) consumed by the redactor, plus the `[url_redaction]` table, whose `required_spec_files` and `optional_spec_files` lists point at the hydrated vendor swagger. |
| `docs/api_official/captured_responses/` | Committed-redacted response corpus — the observed-reality API-truth pillar beside swagger and bruno. |
| `docs/api_official/_vendor/` | Hydration target for the vendor documentation mirror. Gitignored and not distributed with this repository; see [`docs/development.md`](development.md). |

## Scripts (`tools/`)

| Script | Purpose |
|---|---|
| `checks.py` | Black + Flake8 + MyPy + Pyright. `--short` for terse output. Accepts a tool name (`black` / `flake8` / `mypy` / `pyright`) and/or file paths to narrow the run; narrowed `mypy` auto-adds `--follow-imports=silent`. |
| `tests.py` | Pytest wrapper. `--short` filters output; `--e2e` / `--all` pick markers. Accepts path/nodeid targets (e.g. `tests/foo.py::test_bar`); explicit targets drop the default `-m "not e2e"` marker and auto-disable coverage so single-file runs don't trip the 90% gate. |
| `unasync.py` | Generate sync `_X.py` twins from their `_X_async.py` sources (runner + inline config). `--check` fails if any twin is stale; wired as a pre-commit hook and CI gate. See [`docs/decisions/unasync-for-sync-async-parity.md`](decisions/unasync-for-sync-async-parity.md). |
| `build.py` | Build sdist + wheel and run twine check. |
| `hydrate_vendor_docs.sh` | Check out the vendor documentation mirror into the gitignored `docs/api_official/_vendor/` (local only, reads `SB_VENDOR_DOCS_REMOTE`). |
