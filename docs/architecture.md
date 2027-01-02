# Architecture

> If this file differs from `src/`, `src/` wins. Update this file.

This is a short module map for orientation. The details live in the code and
its docstrings.

## Public surface

| Module | Responsibility | Key exports |
|---|---|---|
| `smartbroker_plus_sdk` | The package root. It re-exports the public clients, errors and auth helpers. | `SmartbrokerClient`, `AsyncSmartbrokerClient`, `OAuthClient`, `AsyncOAuthClient`, `CachedToken`, `IssuerBinding`, `FileTokenCache`, `UnparsableRow`, `ActiveCredential`, `ActiveCredentialStore`, `resolve_cache_dir`, `Environment`, `AuthEndpoints`, `resolve_environment`, `resolve_custom_environment`, `build_authorize_url`, `generate_code_verifier`, `generate_code_challenge` |
| `smartbroker_plus_sdk.trading` | Type-only slice for orders, modifications and positions | `Order`, `Orders`, `OrdersV2`, `OrderRequest`, `OrderListFilters`, `PositionListFilters`, models and enums |
| `smartbroker_plus_sdk.market` | Type-only slice for market state and tradeability | `Marketstate`, `Tradeability`, `ApiVersion`, models |
| `smartbroker_plus_sdk.account` | Type-only slice for portfolios, cost reports, transactions and the profile | `Portfolio`, `CostReport`, `AccountTransactions`, models |
| `smartbroker_plus_sdk.exceptions` | Public error hierarchy | `SmartbrokerApiError` and subclasses, including `SessionInvalidError` (with `SessionInvalidCause`) |

Everything else has a leading underscore and is **internal**. It may change
without notice. Never import it from tests, examples or docs.
`tests/architecture/` is the one structural exemption. See
[Tests Reach the SDK Through Its Public Surface](decisions/tests-through-the-public-surface.md).

## Internal layout (`src/smartbroker_plus_sdk/`)

| Path | Role |
|---|---|
| `_auth/` | OAuth2 and PKCE authentication: token acquisition, refresh and bearer injection. |
| `_auth/_active_credential/` | The active-credential pointer on disk. The CLI reads and writes it through `ActiveCredentialFile`, and applications use the public `ActiveCredentialStore`, which the CLI never uses. |
| `_auth/_credential_prefs/` | The store of each credential's environment and alias preferences. The CLI reads it through its cache view, and the CLI's migration calls its writes. |
| `_auth/_legacy_filename.py` | `LegacyFilename` is the one rule both stores apply to a file that an older `sbplus` wrote under another name. |
| `_cli/_credential.py` | The credential value objects (`Credential`, `CredentialEntry`, `ReservedCredential`) and their helpers. The helpers validate, derive and display aliases, hide URL userinfo in refusals and notes, and read a token row's binding. |
| `_cli/_checked_target.py` | The issuer rule. `CheckedTarget` pairs a cached credential with the authorization server its token row binds, after the selectors are checked against that server. See [A Cached Credential Is Bound to Its Issuer and Its Secret](decisions/cached-credential-bound-to-its-issuer-and-secret.md). |
| `_cli/_secret_policy.py` | The secret rule. `choose_secret` picks the client secret a command uses by the command's `SecretPolicy`, and the module holds the refusals of a supplied secret. |
| `_cli/_seal.py` | `Seal` proves that a guarded value was built by its own module. Any other construction raises `TypeError`. |
| `_cli/_token_snapshot.py` | `TokenSnapshot` is a command's one read of a credential's token row. The issuer check and everything after it use that read. |
| `_cli/_credential_cache.py` | `CredentialCache` is the CLI's only way to the cached credentials. It reads them, migrates a cache that an older `sbplus` wrote, and hands out the stores a command writes through. |
| `_cli/_cache_view.py` | `CacheView` holds the cached credentials as one read found them, and every credential query of a command goes through it. It hands a credential out only as a `CredentialRead` (`_cli/_credential_read.py`). |
| `_cli/_alias_target.py` | Resolves the positional `<alias>` of `auth logout`, `auth refresh`, `auth status` and `auth use` to a cached credential. |
| `_cli/_prepared_credential.py` | `PreparedCredential` binds a checked target, its token and the secret its policy chose, before any request. Every function that sends or saves a cached credential's material takes one. |
| `_cli/_login_destination.py` | `LoginDestination` says where the browser exchange of `auth login` goes, with which secret, and what the login saves. `make_login_client` and the code exchange take one. |
| `_cli/_client_factory.py` | The only place the CLI builds a `SmartbrokerClient` or a `ClientSession`. It also persists a session's tokens and writes the pair of an automatic re-login. |
| `_auth/_token_cache/` | The file-backed token store (`CachedToken`, `FileTokenCache`). Each row holds a token pair, the session expiry and the issuer binding of the login that issued the pair. |
| `_auth/_token_cache/_cache_file_lock.py` | The OS lock that keeps writers of `tokens.json` in other processes from dropping each other's rows. Where the filesystem cannot lock, the writes run unlocked and one `WARNING` per process says so. |
| `_cli/_token_commit.py` | `TokenCommit` is the one rule for which cached row a command may write its new token over. `auth refresh` and `auth login` derive it from the value they send. |
| `_cli/_pkce_login.py` | `run_pkce` runs the browser login to a `LoginDestination` and commits its token through `TokenCommit`. It is the login counterpart of `_cli/_refresh_bearer.py`. |
| `_cli/_environment_claim.py` | The one-credential-per-environment rule that a login is judged by. |
| `_cli/_logout_removal.py` | What `auth logout` does with each credential it checked. It revokes each parsed row that binds a server at that server. It then removes each row unless another command changed it meanwhile. A row that did not parse or binds no server is removed without a request. |
| `_cli/_existing_login.py` | `log_in_existing` runs `auth login` for a credential that the picker or `--env` found in the cache. |
| `_cli/_login_completion.py` | What follows a login's commit: the preferences row and the active pointer, each reported on its own. |
| `_cli/_browser_exchange.py` | `exchange_in_browser` is the browser step that both `auth login` and the automatic re-login run. |
| `_auth/_session_expiry.py` | Session expiry. It turns `refresh_expires_in` into an absolute instant, holds the seven-day threshold shared with the CLI and logs the rate-limited near-end `WARNING`. |
| `_cli/_session_end.py` | How the CLI words the session end: the `auth status` line and the stderr notice in the last seven days. |
| `_client.py` | `SmartbrokerClient` and `AsyncSmartbrokerClient`, the entry-point clients. |
| `_models/` | Pydantic v2 response and request models, one file per domain. |
| `_resources/` | Per-endpoint resource classes, sync and async, one file per domain. |
| `_resources/_page_iteration.py` | Shared page-iteration helpers that the orders, positions and account-transactions iterators all drive. |
| `_transport/` | The `httpx` transport: auth policy, retries, TLS, response handling and URL builders. |
| `_error_mapping.py` | Maps vendor HTTP errors to `SmartbrokerApiError` subclasses. |
| `_response_excerpt.py` | Reads the content type and body of an error response. It builds the excerpt, which shows only values known to be safe. |
| `_path_redaction.py` | `redact_path` reduces a request path to the shape of its endpoint. Log lines, network error messages and the error excerpt use it. |
| `_truncation.py` | `truncate_body` cuts a long text and says how large the body was. The wire dump and the error excerpt use it. |
| `_exceptions.py` | The `SmartbrokerApiError` error hierarchy. |
| `_cli/` | The Typer and Rich CLI: entry points, subcommands, output helpers and the error handler. |
| `_cli/_options.py` | Shared `typer.Option` factories. Each flag and its `SMARTBROKER_*` environment variable behave the same in every command that uses them. |

## Key conventions

### Sync and async parity

Every resource ships in both flavors, `SmartbrokerClient` and
`AsyncSmartbrokerClient`. The async `_X_async.py` file is the source of
truth. `tools/unasync.py` generates the sync `_X.py` twin, which is committed
and carries a `DO NOT EDIT` header. Edit the source, run the generator and
commit both. The top-level client classes in `_client.py` stay hand-written.
See [`docs/decisions/unasync-for-sync-async-parity.md`](decisions/unasync-for-sync-async-parity.md).

### One bearer transport

Every resource sends through the client's single bearer transport. This
includes the order and order-modification resources. The OAuth client
refreshes the access token before a request once the token is inside the
60-second safety margin. So no request is replayed after a 401.

### Session expiry

The OAuth client records the fixed session end from every token response. It
exposes that end as `refresh_expires_at`. An ended session raises
`SessionInvalidError`, which the CLI maps to exit code 11. See
[`docs/session_lifetime.md`](session_lifetime.md) and
[`docs/decisions/absolute-session-lifetime-from-the-token-endpoint.md`](decisions/absolute-session-lifetime-from-the-token-endpoint.md).

### Issuer binding

A cached token row records the authorization server that issued its pair.
Every cached OAuth use in the CLI takes the server from that row, never from
the preferences file or a selector.
[`_cli/_checked_target.py`](../src/smartbroker_plus_sdk/_cli/_checked_target.py)
holds the rule. A login judges the one-credential-per-environment rule again
right before it writes its row, without a lock. See
[`_cli/_environment_claim.py`](../src/smartbroker_plus_sdk/_cli/_environment_claim.py).

### Other conventions

- `trading/`, `market/` and `account/` are public type-only slices. They
  re-export models, enums and filters by domain. Resource classes stay
  internal.
- `__init__.py` and the sub-namespace `__init__.py` files re-export with
  `from ._x._y import Z as Z`, so mypy and pyright treat each symbol as
  explicitly public.
- Response models use Pydantic v2 with `ConfigDict(frozen=True)`.
- Public APIs raise only within the `SmartbrokerApiError` hierarchy. They
  never leak `httpx.*` or stdlib exceptions.
- The stack is `httpx` (sync and async), Pydantic v2, and Typer with Rich for
  the CLI.
- Unit tests mock with `mockito`. E2E tests use `testcontainers` and WireMock.

## Tests layout (`tests/`)

- Unit tests live beside the modules they cover, in `tests/<area>/`.
- E2E tests live under `tests/e2e/`. They need Docker and the `--e2e` or
  `--all` flag of `tools/tests.py`.
- Shared fixtures live in `tests/conftest.py` (`when`, `unstub`).
- Tests reach the SDK through its public surface only.
  `tests/architecture/test_tests_use_the_public_surface.py` enforces this.
- One fake network, `tests/_fake_broker.py`, answers both tiers, with vendor
  bodies from `tests/_wire_shapes.py`. SDK tests build clients over it with
  `tests/_public_client.py` and `tests/transport/_wire.py`. They assert on
  the requests it recorded.
- CLI tests run `python -m smartbroker_plus_sdk` in-process through the
  `sbplus`, `broker`, `serve`, `seed` and `browser` fixtures of
  `tests/cli/conftest.py`.
- Stubs stop at the standard library and third-party code.
- `tests/examples/` runs every runnable example in `examples/` offline over
  the same fake network.

## Sandbox capture (`tests/sandbox/`, `docs/api_official/`)

| Path | Role |
|---|---|
| `tests/sandbox/_sandbox_client.py` | Shared client assembly for the mutating tier. It builds an SDK client wired for sandbox order capture. |
| `tests/sandbox/capture_responses.py` | Sandbox-guarded operator script. It drives the SDK against the sandbox and writes the redacted response corpus. Raw responses exist only in a private temporary directory that the script removes when the run ends. |
| `tests/sandbox/_capture_session.py` | Per-run capture state: the session that collects descriptor failures and memoises spot prices, the stop request and the raw-directory contract. |
| `tests/sandbox/_descriptor_driver.py` | Drives each capture-manifest order descriptor through resolve, calculate and place, then settles, cancels or self-brackets it. It records failures without aborting the run. |
| `tests/sandbox/_readonly_capture.py` | Read-only and error-provoking captures. Each makes one SDK call into a private raw directory and is redacted into its corpus family. |
| `tests/sandbox/_corpus_writer.py` | Redacts raw capture responses (fields, then URLs) and writes them into the corpus by order model and direction or by surface family. |
| `tests/sandbox/_url_spec.py` | Resolves the `[url_redaction]` vendor swagger specs: required ones fail closed when absent, optional ones are skipped with a warning. |
| `tests/sandbox/_stop_request.py` | Records the capture script's SIGTERM or SIGHUP instead of raising it, so the run stops only between complete order flows and its teardown always finishes. |
| `tests/sandbox/_response_recorder.py` | An httpx response hook. While `SB_SANDBOX_CAPTURE_DIR` names an existing directory, it writes each raw, unredacted response body to `<METHOD>_<path>.json` in it. It skips responses from the authorization server's OpenID Connect token and logout endpoints before reading their bodies, and it never creates the directory. The capture script creates it, redacts the corpus from there and removes it. |
| `tests/sandbox/_response_redactor.py` | A pure, config-driven redactor. It scrubs identifier fields to stable placeholders. |
| `tests/sandbox/_redaction.toml` | Declarative redaction config (`[placeholders]` table) consumed by the redactor, plus the `[url_redaction]` table, whose `required_spec_files` and `optional_spec_files` lists point at the hydrated vendor swagger. |
| `docs/api_official/captured_responses/` | The committed-redacted response corpus. It is the observed-reality API-truth pillar beside swagger and bruno. |
| `docs/api_official/_vendor/` | Hydration target for the vendor documentation mirror. It is gitignored and not distributed with this repository. See [`docs/development.md`](development.md). |

## Scripts (`tools/`)

| Script | Purpose |
|---|---|
| `checks.py` | Black + Flake8 + MyPy + Pyright + actionlint + ShellCheck. `--short` gives terse output. Accepts a tool name (`black` / `flake8` / `mypy` / `pyright` / `actionlint` / `shellcheck`) and/or file paths to narrow the run. A narrowed `mypy` run adds `--follow-imports=silent`. actionlint and shellcheck lint only the tracked files of their own kind. |
| `tests.py` | Pytest wrapper. `--short` filters output. `--e2e` and `--all` pick markers. Accepts path and nodeid targets, for example `tests/foo.py::test_bar`. Explicit targets drop the default `-m "not e2e"` marker and turn coverage off, so single-file runs do not trip the 90% gate. |
| `unasync.py` | Generates sync `_X.py` twins from their `_X_async.py` sources (runner and inline config). `--check` fails if any twin is stale. It runs as a pre-commit hook and a CI gate. See [`docs/decisions/unasync-for-sync-async-parity.md`](decisions/unasync-for-sync-async-parity.md). |
| `build.py` | Builds the sdist and the wheel and runs twine check. |
| `hydrate_vendor_docs.sh` | Checks out the vendor documentation mirror into the gitignored `docs/api_official/_vendor/`. It runs locally only and reads `SB_VENDOR_DOCS_REMOTE`. |
