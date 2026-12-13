# Tests Reach the SDK Through Its Public Surface

**Issue:** old#702
**Status:** accepted

---

## Context

The architecture rule says underscore modules are internal and are never
imported from tests, examples or docs. The suite did not follow it: most test
files imported `_transport`, `_resources`, `_cli` and friends, and the
`check-no-private-import` hook carried 21 per-directory `--allow-in-tests`
entries plus an `exclude: ^tests/sandbox/` to let them through. A refactor
that kept every public promise still broke dozens of tests, and the suite
stopped telling a reader what the package actually guarantees.

## Decision

Every test outside `tests/architecture/` reaches `smartbroker_plus_sdk` through
`smartbroker_plus_sdk`, `.trading`, `.market`, `.account` and `.exceptions`,
or through a public seam: an injected `httpx` client or transport, the
documented loggers, `python -m smartbroker_plus_sdk` with an argv.
`tests/architecture/test_tests_use_the_public_surface.py` enforces it by
walking each test module's syntax tree. It sees imports; attribute access,
including `getattr` / `setattr` with a constant name, off a name bound to the
package or a public sub-namespace by `import` or `from … import`; module paths
handed to the import machinery (`importlib`, `__import__`, `find_spec`,
`runpy`), to mockito's patching calls or to `monkeypatch`; and `sys.modules`
lookups by key. A path counts when it is a literal, a module-level constant or
a concatenation or f-string of those. It also rejects any import of
`tests/architecture/` from outside it, so the exempt tree cannot hand
internals to the rest of the suite.

The enforcement has honest limits. A syntax walk cannot follow a string
computed at run time, a constant defined inside a function, a rebound name or
any other indirection; review is the backstop for those. It polices which
*modules* a test reaches, not private attributes read off public objects such
as `OrderState._value2member_map_`. Logger names handed to `logging` or
`caplog` and `sys.modules` membership probes stay allowed: they name a module
without reaching into it.

Locked choices:

1. **One structural exemption.** `tests/architecture/` asserts on the module
   graph itself, which has no public spelling, and stays exempt.
2. **One operator-tool allowance, and the sweep covers `tools/`.** The suite
   imports the sandbox modules under `tools/`, so the guard walks that tree
   too: an internal reference there is as coupled as one in `tests/`.
   `tools/sandbox_credential.py` may use
   `smartbroker_plus_sdk._auth._credential_prefs`. It checks, before the
   guarded sandbox launcher starts the CLI, that the sandbox token cache
   stores the issuer `.env.sandbox` describes, and the CLI's preferences file
   has no public reader. The allowance names that module only and fails once
   it is no longer used. *Update (old#898):* the issuer now lives in the public
   token row, so the preflight reads it through `CachedToken` and the
   allowance is gone; the mechanism stays for a future operator tool. It replaces the allowance
   `tests/sandbox/bootstrap_token.py` held for `_cli._oauth_browser`: that
   script was retired, and `python -m tools.sandbox_login`, which runs
   `sbplus auth login` itself, took its place.
3. **No "pure internal unit" tier.** A cheap, fast test of an internal helper
   does not buy the right to pin the implementation. A tier with its own rules
   would also turn a mechanical check into a judgement call per file.
4. **The documentation contract is structural.** It parses documented
   commands against the real command tree without running them, so
   `test_documentation_contract.py` and `_doc_sources.py` live in
   `tests/architecture/`.
5. **A shared harness carries the seams.** One fail-closed fake network,
   `tests/_fake_broker.py`, answers both tiers. SDK tests build clients over
   it through `tests/_public_client.py` and `tests/transport/_wire.py` and
   assert on the requests it recorded. CLI tests use the `sbplus`, `broker`,
   `seed` and `browser` fixtures of `tests/cli/conftest.py`: an in-process run
   of the public entry point against the same fake broker, credentials seeded
   through the public stores and a fake browser that completes the PKCE flow.
6. **Stubs stop at stdlib and third-party seams.** Stub points are stdlib and
   third-party objects, for example `httpx.HTTPTransport`, `webbrowser.open`,
   `time.sleep`, `time.monotonic`, `asyncio.sleep`, `time.perf_counter`,
   `importlib.metadata.version`, `importlib.util.find_spec`,
   `tempfile.mkstemp`, `Path.home`, `socket.getfqdn` and the Typer stream
   factories such as `typer.get_text_stream`. The list is illustrative, not
   closed; what is closed is that no SDK module is patched by path.

### Adjudicated exports

- **Exported:** `ApiVersion`, from the root and `.market`. It types the public
  `check_tradeability` parameter and could not be named without an internal
  import.
- **Not exported: the Typer app, or any `smartbroker_plus_sdk.cli` namespace.**
  No consumer asked for it. The CLI's contract is argv, output and exit code,
  and `python -m smartbroker_plus_sdk` already is its public seam. An export
  would have committed Typer, the command tree and in-process embedding to
  1.x semver; adding one later is additive.
- **Not exported:** `CredentialPreferences` / `CredentialPreferencesStore`
  and the alias helpers (CLI policy, reached through `sbplus auth`), the
  resource classes, transport, retry and auth-policy types, the request
  descriptors and `wait_for_authorization_code`.

## Rejected alternatives

- **Keep a migration backlog for good.** The guard shipped with one, listing
  per file the exact internal modules still referenced. It only shrank and is
  now empty, so it was removed with its staleness checks.
- **Keep the per-directory hook allowances.** They let a test reach its own
  layer's internals, which is exactly the coupling the rule forbids.
- **Export whatever a test needed.** It would have grown the published
  surface to fit the suite instead of the consumers.
- **A public reader for credential preferences.** It would have answered the
  sandbox preflight without an allowance, but made the CLI's on-disk format a
  versioned part of the library for one development tool.

## Consequences

- Code that no public path reaches was deleted rather than tested through
  internals. Among the removals: `NullTokenCache`;
  `HttpTransport.request_raw`; the `retry_policy=` parameter and
  `RetryPolicy` itself, now two module constants, with its `max_delay` and
  validation, and the `HEAD` / `OPTIONS` retry entries; the CLI error handler's fallback to a problem
  document's status; `display_label`'s hostname fallback; `print_info`;
  `render_json`'s branch for a list of non-model entries; the plain-string
  bearer source of the auth policy and its awaitable dispatch; the
  transport's caller `headers=` parameter, `ResourceRequest.headers` and
  `request_list`'s `query_params=`; and other renderer and confirmation branches no command reaches (detail
  rendering of non-model records, a missing portfolio in the confirm
  summaries). The list is not exhaustive; the history of old#702 is.
- Production code does not reset state for the in-process harness. The
  logging handler is still attached once, and `auto_configure_from_env`
  serializes its first-time setup, so two clients built on two threads attach
  one handler. The body limit has no public reset, so every test that applies
  the trace tier runs in a fresh process: `python -m smartbroker_plus_sdk`
  against the fake broker over loopback (`fresh_sbplus`), or a `python -c`
  child for library mode. The in-process harness restores only logger level,
  handlers and propagate.
- The snake_case `account_number_for_payment` spelling of an order-data file
  is still accepted by `orders place`, so the confirmation summary keeps
  showing its account; a test drives that spelling through the command.
- The browser-login wait has no public knob, so it is covered through
  `sbplus auth login` by stubbing `time.monotonic` and `time.sleep` at the
  stdlib seam (locked choice 6), with no new option or environment variable:
  the paste prompt's ten-second offer delay, the run without a terminal and
  the timeout at the default 300 s deadline. Only the listener's real-time
  pacing stays unasserted.
- `check-no-private-import` keeps only the `tests/architecture/**` entries the
  architecture tests use; other internal imports there carry a
  `# private-import-allow:` pragma. The suite's
  own underscore-named helpers are not SDK internals: one
  `--allow-in-tests=tests/**:tests` entry covers them instead of a pragma per
  import.
- The attribute and patch-string guard resolves a name in its lexical scope,
  so a parameter or local of the same name shadows an SDK import. The import
  machinery and patchers are recognised by name, as `f()` or `m.f()`, or
  through a direct import alias such as
  `from importlib import import_module as load`. Rebinding by assignment
  (`load = import_module`) stays outside the guard.
- The live `pkce_roundtrip` test drives `sbplus auth login --env=sand` into a
  temporary cache and checks it through `sbplus auth status`,
  `sbplus auth refresh` and `FileTokenCache`.
- This record amends
  [the `prepare_X` precursor](extract-prepare-helpers-precursor-to-unasync.md):
  its pure-function unit tests per helper are folded into the public resource
  tests, which assert the same request on the wire.
- This record also amends
  [exposed wire status and final attempt](exposed-wire-status-and-final-attempt-over-cause-chains.md).
  §6: the retry count is no longer configurable through any public path, so
  there is no caller-supplied count left to reject at construction. §7: the
  CLI's `status:` line shows the exception's `status_code` only and no longer
  falls back to the problem document's status.
