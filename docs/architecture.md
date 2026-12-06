# Architecture

> If this file diverges from `src/`, `src/` wins — update this file.

Compact module map for orientation. Deep details live in code and docstrings.

## Public surface

| Module | Responsibility | Key exports |
|---|---|---|
| `smartbroker_plus_sdk` | Package root; re-exports public clients, errors, and auth helpers | `SmartbrokerClient`, `AsyncSmartbrokerClient`, `OAuthClient`, `AsyncOAuthClient`, `CachedToken`, `FileTokenCache`, `UnparsableRow`, `ActiveCredential`, `ActiveCredentialStore`, `resolve_cache_dir`, `Environment`, `AuthEndpoints`, `resolve_environment`, `resolve_custom_environment`, `build_authorize_url`, `generate_code_verifier`, `generate_code_challenge` |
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
| `_auth/_active_credential/` | Active-credential selection and persistence. `ActiveCredentialFile` reads and writes the pointer and changes nothing when it reads: while only the legacy `active_account.json` exists it reads that file, and `rename_legacy_file` moves it into place. `clear()` removes a legacy pointer as well, so a cleared pointer never comes back from that file. The public `ActiveCredentialStore` holds one such file and renames the legacy file when it is built, as the SDK has always done; it exposes only `load`, `save`, `clear` and `path`, and the CLI never uses it. |
| `_auth/_credential_prefs/` | Per-credential environment + alias preferences. Reading changes nothing: rows come back as stored, a legacy `alias=None` row included, and while only the legacy `account_prefs.json` exists the store reads that file. `rename_legacy_file` and `write_aliases` (which aliases only rows still without one) are the writes the CLI's migration calls. `load_rows` also returns the environment every raw row names, a malformed one's included, for the CLI's one-credential-per-environment rule; `save` judges no such rule. |
| `_auth/_legacy_filename.py` | `LegacyFilename`: the one rule both stores apply to a file an older `sbplus` wrote under another name. Reads take the legacy file while it is the only one; `rename` moves it into place, best effort. |
| `_cli/_credential.py` | `Credential` / `CredentialEntry`, `ReservedCredential` enum + `RESERVED_BASE_URLS` map, alias validation / derivation / stringification helpers (`display_label`, `display_long`, `login_command`, and `display_redacted` / `redacted_url` for refusals and notes, which hide URL userinfo). `issuer_preferences` reads a token row's binding: `None` for a row without an issuer, or whose named environment no longer declares the issuer it stored. `server_named` resolves the server a description names. |
| `_cli/_checked_target.py` | The issuer rule: `CheckedTarget` pairs a cached `CredentialEntry` with the authorization server its token row binds and the `TokenSnapshot` it was checked with. Only `check_target` / `check_targets` build one, each from a `CredentialRead` taken whole (so the entry and the row it is checked with always belong together), refusing a selector (`--env`, `--auth-base-url` and their variables) that names another server than the row binds (a row binding none: than its preferences name); any other construction, `dataclasses.replace` included, raises. `binds_issuer` says whether a cached row binds a server; `require_issuer()` raises the error naming the credential and its login for a row that binds none; `require_login_server()` names where a browser login of it goes. Its issuer is the server the `CredentialRead` resolved from its token row, `None` without a row or for a row that binds none; the server the preferences name is consulted only to judge the selectors and in `require_login_server()`. The status block view takes one and prints its snapshot; every other consumer takes the `PreparedCredential` or `LoginDestination` built from one. See [A Cached Credential Is Bound to Its Issuer and Its Secret](decisions/cached-credential-bound-to-its-issuer-and-secret.md). |
| `_cli/_secret_policy.py` | The secret rule: `SecretPolicy` (`REUSE_BOUND`, `ROTATE`, `LOGIN_TARGETED`, `LOGIN_PICKED`, `LOGIN_NEW`) and `choose_secret`, the only code that reads a supplied or cached client secret; it reads the cached one only from the token row its checked target carries, and a login fallback reuses it only from a row that binds its server. It returns a `ChosenSecret`: the secret and whether the command binds it, which is true for `ROTATE` and `LOGIN_NEW`, false for `REUSE_BOUND`, and true for the two login fallbacks when they took the supplied secret or found none to reuse, so login prompts. `CachedPolicy` and `LoginFallbackPolicy` narrow the policies a call site accepts, so a policy that does not fit it is a type error; `choose_secret`'s overloads pair `LOGIN_NEW` with no target and every other policy with a checked one, and it raises `ValueError` for a caller that gets past the checker. Holds the bound-secret refusals and the rotation message. |
| `_cli/_seal.py` | `Seal`: the construction proof of the guarded values (`CheckedTarget`, `CredentialRead`, `TokenSnapshot`, `PreparedCredential`, `LoginDestination`, `TokenCommit`). Each of their modules holds one private seal, passes it as the `proof` init-only field from its producers, and refuses any other proof in `__post_init__`, so `dataclasses.replace` or `type(value)(...)` builds none; a seal made elsewhere is a different object. |
| `_cli/_token_snapshot.py` | `TokenSnapshot`: the one read of a credential's token row, kept with its cache key; only `snapshot_token` builds one. The row is one value in one of three states: the token, `UnparsableRow.ROW` for a row that is there but does not parse, or `None` for no row. `snapshot_token` takes it from one call to `FileTokenCache.read_row`, one read of the cache file, so a row another process removes meanwhile reads as missing, never as unparsable. Every command that checks a target reads it before the check, as part of the `CredentialRead` `check_target` takes; the command proceeds, sends and reports errors from that one read. `auth logout` removes an unparsable row with a note on stderr, and nothing is prepared or sent for it. |
| `_cli/_credential_cache.py` | `CredentialCache`, opened per command by `open_credential_cache`: the CLI's only way to the cached credentials, and the owner of the migration policy for a cache an older `sbplus` wrote. It builds the token cache, the active pointer and the preferences store once. `read()` changes nothing and returns a `CacheView` whose legacy rows already carry the alias the migration gives them (derived from the key's base URL, suffixed `-2`, `-3`, … on collision). Migrating renames the legacy files, writes back the aliases that view derived (best effort: an unwritable directory is a logged warning) and announces on stderr each alias it wrote (all of them when the write failed), its key's URL userinfo removed; it returns the `CredentialStores` the command writes through, which nothing else hands out. There are two ways in. `migrate(view, checked)` takes, beside the view, what the command's selector and secret checks produced (`CheckedTarget`s or `PreparedCredential`s), so the commands that check a selector (`auth logout`, `auth refresh`, `auth status`, data commands through `make_client`) reach their stores only after those checks; `auth refresh` and `make_client` raise the missing-issuer refusal before it too. `migrate_unchecked(view)` serves the commands that check none: `auth status --all`, `auth list` and `auth login` migrate right after reading, even with an empty token cache, and `auth use` right after its no-credential check. `auth use` thus still migrates before it looks the alias up, as it did before this module existed; that order is kept as it was, not required by the interface. Login reads and migrates once: the aliases its own row may not take come from that one view, less the row a replacement removed. |
| `_cli/_cache_view.py` | `CacheView`: the token keys, the active key, the preferences rows and the environment each raw preferences row names, of one read, the keys read-only. A credential leaves it only as a `CredentialRead` (`_cli/_credential_read.py`): its entry with the one read of its token row, sealed like `CheckedTarget` and built only by `read_credential`, which only the view calls. `read_credential` resolves the server that row binds once (`issuer`, with `bound` saying whether there is one) and builds the entry from the same binding: the row's server, environment and alias win over a leftover preferences row. `CacheView.read` pairs them, reading each row at most once per view, and every query goes through it: `active()`, `named(alias)` (every credential with a preferences row or a bound row, those whose rows bind them searched first for an alias they carry, while a reserved alias, which names a credential by its environment's API URL, keeps the order of the preferences rows and then the token cache), `would_name(alias, entry)` for the command a failed activation names, by the same lookup, `cached()` for `auth list` and `auth status --all`, `offered()` for the login picker (cached rows with preferences or a binding), `configured(excluded)` for every configured credential but the excluded keys, such as those whose aliases a login may not take, `in_environment(env)` for the credential `auth login --env` finds, and `environment_holder(env, keys)` for the one-credential-per-environment rule (which counts a preferences row that does not parse, and leaves the excluded keys unread). No caller reads the preferences rows. |
| `_cli/_alias_target.py` | The one resolver of an auth subcommand's positional `<alias>` (`logout`, `refresh`, `status`, `use`): a raw cache key is refused first, an unknown alias exits 1 with the resolver's message, and no alias means the active credential where the command allows it. |
| `_cli/_prepared_credential.py` | `PreparedCredential`: a `CheckedTarget`, the token its snapshot read and the secret its `SecretPolicy` chose, bound by `prepare_credential`, its only producer, before any request, together with whether that secret binds. Its policy is a `CachedPolicy`. `make_client` builds one, and its `ClientSession` carries it as the session's only credential material, which persistence and automatic re-login read. `make_cached_client`, `refresh_bearer` and logout's revocation take one. `prepare_credential` takes the row only through the target, so it compares no keys. |
| `_cli/_login_destination.py` | `LoginDestination`: the credential, authorization server and secret of login's browser exchange, the snapshot of the credential's row, whether the secret binds, and the environment and alias the login saves with the pair. Built only by `new_credential_destination` (which reads the row once the secret is known, as login always has), `named_destination` (the alias a new credential's login asks for afterwards) and `fallback_destination` (which takes a `LoginFallbackPolicy` and the checked target, with the login's one read, and goes to `require_login_server()`), and each prompts for a missing secret as login always has; a typed secret binds. `make_login_client` and login's code exchange take one. |
| `_cli/_client_factory.py` | The only place the CLI builds a `SmartbrokerClient`: `make_client`, `make_cached_client` and `make_login_client` over the factory-private low-level builder. `make_client` first hands back a resumed session (below); otherwise it resolves the credential through the command's `CacheView` and migrates the cache only once its checks have passed. It is also the only builder of a `ClientSession`, which carries the command's token cache, and holds session persistence, which derives the row it writes from the row the session was prepared from, so it keeps that row's secret and binding. Inside `resume_session`, which the error handler opens for the command it retries after an automatic re-login, `make_client` returns that re-authenticated session's client without resolving the credential, opening the credential cache or reading its row again. `log_in_again` runs the re-login's exchange on a fresh client at the server the credential's row binds, one with no rotation hook, seeds the session's client with the new pair and writes it once with `persist_tokens`, through the session's own token cache; it returns what that one write did, so the re-login can stop when a logout removed the row meanwhile. |
| `_auth/_token_cache/` | File-backed token store (`CachedToken`, `FileTokenCache`), schema version per row; persists the session expiry and the issuer binding (`issuer`, `environment`, `alias`). A row carrying binding data is written as v4; one carrying none is written as the v3 row earlier releases read. v2/v3 rows load without an issuer. `CachedToken.renewed` derives a refreshed row from the one it renews, keeping its binding; `from_token_response` takes a row's binding as the keyword-only `binding`, an `IssuerBinding` (`_issuer_binding.py`, exported from the package root) whose fields it stores as given; the CLI's browser login builds its row through it. `FileTokenCache.read_row(key)` tells a row's three states apart from one read of `tokens.json`: the token, `UnparsableRow.ROW` (`_unparsable_row.py`, exported from the package root) for a row that is there but holds no token, or `None` for no row; it is not part of the `TokenCache` interface. `load` delegates to it and still returns the token or `None`. The classification is one private function over the parsed store. |
| `_auth/_token_cache/_cache_file_lock.py` | OS lock on `tokens.json.lock` (`fcntl` on POSIX, `msvcrt` on Windows), taken by `FileTokenCache.save`, `delete` and `_replace_if` around their read-modify-replace of the cache file, so writers in other processes never drop each other's rows. `load`, `read_row` and `keys` take no lock. `_replace_if` writes only over a row that is still there and, unless the caller passes no expected access token, still holds the expected one; it reports `ReplaceOutcome.SAVED`, `ROW_CHANGED` or `ROW_GONE` and never recreates a missing row. `auth refresh` and `auth login` commit their token through `_cli/_token_commit.py`; `_cli/_commit_report.py` turns the outcome into the command's message and exit code. Where the filesystem cannot lock at all, the read-modify-replace runs unlocked, as before the lock existed, and one `WARNING` per process says so: concurrent writers may then drop each other's rows, and a conditional write's compare and replace are no longer one step. On POSIX that is `ENOLCK`, `ENOTSUP` / `EOPNOTSUPP` or `ENOSYS` from `flock`, and any other lock error is raised. On Windows the lock is polled with `msvcrt.LK_NBLCK`: `EACCES` (held by another) keeps waiting, any other error falls back; the blocking `LK_LOCK` reports every failure as `EDEADLOCK` and so cannot tell the two apart. The CLI shows that warning on stderr at every verbosity (`_cli/_logging_setup.py`, `_cli/_stderr_warning_handler.py`). |
| `_cli/_token_commit.py` | `TokenCommit`: the one rule for which cached row a command may write the token it obtained over, decided once per command from the row it started from and whether it binds a secret. It is derived, never assembled beside the credential: `refresh_commit(prepared)` and `login_commit(destination)` are its only producers, any other construction raises, and `refresh_bearer` and `run_pkce` derive it themselves from the value they send. Its row is the one that value's token and secret were read from, and it writes under that row's key; whether it binds is the `ChosenSecret.binds` the value's policy decided. No row at the start: the token creates it (`save`). A row, and the command binds a secret it was given or prompted for (`auth refresh --rotate-client-secret`, an `auth login` given or typing the secret, or creating a credential): it replaces whatever row is there, but never recreates one a logout removed (`_replace_if` with no expected token); a refresh's commit renews its row, so it also requires the row to still bind the server, environment and alias it started from, and a rotation never undoes a login another command made at another server meanwhile. A row, and the command reuses the cached secret (a plain `auth refresh`, an `auth login` reusing it): it replaces only the row it started from. A data command's refresh commits through `_replace_if` directly, expecting the token it last saw. |
| `_cli/_pkce_login.py` | `run_pkce`: the browser login (authorization-code grant with PKCE) to a `LoginDestination`, committing its token through the `TokenCommit` derived from it. The row it writes is the login's commit: pair, secret, issuer, environment and alias in one replacement. Between the code exchange and that write, a row that claims a named environment is judged again by the one-credential-per-environment rule (`_cli/_environment_claim.py`), on the cache as it is then. The only CLI code that builds a token row from a token response. The token-committing twin of `_cli/_refresh_bearer.py`. |
| `_cli/_environment_claim.py` | The one-credential-per-environment rule a login is judged by: `require_environment_free` judges it on a cache view, leaving the keys the login may hold the environment under unread, and `require_still_free` judges it again for a `LoginDestination` on a fresh view right before a browser login writes, leaving out only the key it writes under, so a credential the login replaced and that was logged in to again meanwhile still counts. Nothing is locked between that check and the write. |
| `_cli/_logout_removal.py` | What `auth logout` does with each credential it checked: `remove_checked` revokes each parsed row at the server it binds with what the command read, then removes each row through `FileTokenCache._remove_if` only while it still reads as the command read it (a token compared whole, binding included, or still unparsable), promoting a bound row's description to its preferences row in the same locked step for a single logout; it returns the credentials another command replaced meanwhile, which are kept. `clear_pointer_to` clears the active pointer only when it names a credential the logout removed. |
| `_cli/_existing_login.py` | `log_in_existing`: `auth login` for a credential the picker or `--env` found, with the login's one read of its row, checked with `check_target`. While that row binds its server it reuses a valid token, else refreshes, else falls back to a browser login there; a refresh that loses to another command's write keeps the newer row. A row binding none gets a note naming the server its preferences name, then a browser login there with a supplied or typed secret. |
| `_cli/_login_completion.py` | What follows a login's commit: the preferences row (for a new credential) and the active pointer, each attempted and its failure reported as itself, as one that left the login saved, with a command that activates that credential (`auth use <alias>` only when the alias names it, by `CacheView.would_name`). |
| `_cli/_browser_exchange.py` | `exchange_in_browser`: the browser step both `run_pkce` and the automatic re-login take (PKCE verifier, challenge and state, the redirect URI, the authorize URL, waiting for the code, the code exchange), on the client and with the client id, server and announcement each passes in. It knows no destination or commit: login commits the token it returns, the re-login hands it to `log_in_again`, which writes it once. The client must have been built for the client id at the server passed in; each caller derives all three from one value. |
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
- **Issuer binding:** a cached token row records the authorization server
  that issued its pair, written by the login in the same record as the pair
  (its commit, through `login_commit`), before the preferences row and the
  active pointer. Every cached OAuth use in the CLI (refresh, revocation,
  data commands, login's refresh, automatic re-login) takes the issuer from
  that row, through the `CheckedTarget` checked with the command's one read
  of it (resolved once, by `read_credential`), never from the preferences file
  or a selector; a row without one stops before any OAuth request and needs
  a fresh `sbplus auth login`. The same read describes the credential: the
  row's environment and alias win over a leftover preferences row in every
  query of the `CacheView`. Rewrites keep the binding because each writer
  derives its row from the row it started from. The
  one-credential-per-environment rule is judged on the login's view before
  the browser opens, and again on a fresh view (the login's own row left
  unread) right before its token row is written; that second check is not
  one locked step with the write, so two logins of different credentials
  for the same environment that pass it in the same instant can both
  succeed. `tests/architecture/test_cli_issuer_binding_invariants.py`
  guards that only the issuer check resolves a stored credential's server
  and that no other CLI writer builds a token row.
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
| `checks.py` | Black + Flake8 + MyPy + Pyright + actionlint + ShellCheck. `--short` for terse output. Accepts a tool name (`black` / `flake8` / `mypy` / `pyright` / `actionlint` / `shellcheck`) and/or file paths to narrow the run; narrowed `mypy` auto-adds `--follow-imports=silent`; actionlint and shellcheck lint tracked files of their own kind only. |
| `tests.py` | Pytest wrapper. `--short` filters output; `--e2e` / `--all` pick markers. Accepts path/nodeid targets (e.g. `tests/foo.py::test_bar`); explicit targets drop the default `-m "not e2e"` marker and auto-disable coverage so single-file runs don't trip the 90% gate. |
| `unasync.py` | Generate sync `_X.py` twins from their `_X_async.py` sources (runner + inline config). `--check` fails if any twin is stale; wired as a pre-commit hook and CI gate. See [`docs/decisions/unasync-for-sync-async-parity.md`](decisions/unasync-for-sync-async-parity.md). |
| `build.py` | Build sdist + wheel and run twine check. |
| `hydrate_vendor_docs.sh` | Check out the vendor documentation mirror into the gitignored `docs/api_official/_vendor/` (local only, reads `SB_VENDOR_DOCS_REMOTE`). |
