# Development Guide

## Dev Container (Recommended)

1. Open this project in VS Code
2. When prompted, click **"Reopen in Container"**
3. Wait for the container to build and `post-create.sh` to complete
4. You're ready — pre-commit hooks, linters, and tests are pre-configured

## System Python (Without VS Code)

The dev container is a convenience, not a gate. Everything the container does
after it starts is four commands, and they work the same on a plain checkout
with Python 3.11 or newer on the path.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements/dev.txt -c requirements/constraints.txt
python -m pip install -e . --no-deps
python -m pre_commit install
python ./tools/checks.py --short
python ./tools/tests.py --short
```

The virtual environment is the one thing the container does not need, because
the container *is* the isolation. Outside it, create one — the project's own
rule against `venv` applies to work done inside the container, not to a
checkout on your own machine.

Two capabilities do not come with this path. The end-to-end tier (`--e2e`,
`--all`) needs Docker, and `rg` — which the repository's search guidance
assumes — is a separate install. Neither blocks the unit tier or the checks
above.

`tests/architecture/test_documented_bootstrap_matches_post_create.py` compares
the block above with `.devcontainer/post-create.sh`, so an install step added
to one and not the other fails the suite.

## OAuth Callback in the Dev Container

Any command that needs a browser login — `sbplus auth login`, or any
command whose session has ended and triggers the auto-relogin path on an
interactive terminal — spans two machines. The browser opens on your **host**;
the callback server listens **inside the container**. Those are different
loopback interfaces, and only VS Code's port forwarding bridges them.

The port and path are not fixed — the callback server listens on whatever
the resolved environment registers with its authorization server, unless
`--redirect-uri` / `SMARTBROKER_REDIRECT_URI` overrides it:

| Environment | Loopback the flow uses |
|---|---|
| `sand`, and a custom `--auth-base-url` | `http://127.0.0.1:8765/callback` |
| `prod` | `http://127.0.0.1:9442/reachme` |

The rest of this section is written around the sandbox pair; for a
production login substitute `9442` and `/reachme` throughout.

Nothing in `devcontainer.json` declares that port. VS Code forwards it
automatically once it notices the listener, and it picks the next free
*local* port when 8765 is unavailable on the host — silently. Keycloak still
redirects the browser to `127.0.0.1:8765`, which now points somewhere else.

**Symptom.** The browser sits on `127.0.0.1:8765/callback?...` and never
resolves — `(pending)` in the Network tab, not "connection refused" — and the
CLI eventually reports `Authorization timed out`.

**Confirm it.** Open the VS Code **Ports** panel and read the *Local Address*
column for 8765. If it is anything other than `127.0.0.1:8765`, the browser
is talking to the wrong port. To check the container side independently, a
plain `GET` to the callback port answers `404` while the flow is waiting:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/favicon.ico
```

**Recover the run in progress.** Copy the whole URL out of the browser's
address bar and paste it into the waiting CLI. Interactive runs offer the
prompt ten seconds after the browser opens, and `sbplus auth login --manual`
asks for it straight away. The listener keeps serving throughout — if the
callback does arrive after all, it wins and the prompt is abandoned. This
path leaves the redirect URI recorded by the authorization server untouched,
so the exchange still matches. The `state` parameter is generated per run,
so a pasted URL only completes the invocation it belongs to; a restarted CLI
rejects it as a state mismatch.

The listener goes further and only counts a callback that carries the run's
`state`, exactly once. Any other request to the listener's port with OAuth
parameters (`code`, `error` or `state`), whatever its path — a tab left over
from an earlier run, or a page in the same browser requesting the address on
its own — is answered `400`, the CLI notes once on stderr that it ignored a
callback, and the wait goes on. Only the authorization server, redirecting the
browser this run opened, knows the state, so nothing else can end the login or
put its words in front of you. An authorization server that reports an error
without echoing the state is ignored the same way: the CLI waits until
`Authorization timed out`, and the error is in the browser's address bar. A
parameter given twice counts even when one of its values is blank, and a
request whose target does not parse as a URL is answered `400` without quoting
it. Each connection gets a few seconds to send its whole request, and never
past the login's deadline: one that sends nothing, or sends it a byte at a
time, is cut off, and one that is reset before its answer is dropped without
a word, so none holds up the login or writes to the terminal. A callback the
listener finishes reading after the deadline is not accepted.

> **Do not edit the port on the *authorize* URL.** Rewriting the address bar
> before you have logged in changes the `redirect_uri` the authorization
> server records against the issued code. The exchange then sends the port
> the CLI advertised, the two disagree, and the login fails with
> `invalid_grant: Incorrect redirect_uri`. Editing the *callback* URL after
> the fact is safe by comparison — nothing server-side changes — but pasting
> it into the CLI is safer still and needs no forwarding at all.

If the browser is redirected through an authority the flow never advertised,
the CLI now says so as the callback arrives, names both authorities, and
stops before spending a code it knows cannot be redeemed.

**Fix it properly.** Find out why the host cannot bind 8765. Two
interferences were observed in the incident that prompted this entry, in
this order:

| Symptom | Remedy |
|---|---|
| An unrelated container on the host was already holding 8765, so VS Code silently forwarded the container's listener to a different local port. | Find and stop the container holding the port (`docker ps` and inspect the published ports). |
| After that container was stopped, the port still did not work — stale forwarded-port entries remained in the VS Code **Ports** panel. | Remove the forwarded-port entries for 8765 in the **Ports** panel and let VS Code re-create them. |

Neither mechanism was verified beyond the observed behaviour; they are
recorded because they are what actually interfered.

On Windows, `netstat -ano | findstr :8765` (PowerShell) names an owning
process if there is one; if it comes back empty, the port is probably inside
a Windows reserved range — `netsh int ipv4 show excludedportrange
protocol=tcp` lists them, and `net stop winnat && net start winnat` re-rolls
the reservations. Failing that, move the flow to a port outside every
reserved range:

```bash
SMARTBROKER_REDIRECT_URI=http://127.0.0.1:8799/callback sbplus auth login --env=sand
```

This requires the OAuth client to accept the new redirect URI; if it is
pinned server-side you get an `invalid_redirect_uri` page instead of a hang.

## Quality Checks

```bash
python ./tools/checks.py              # Run all: Black + Flake8 + MyPy + Pyright + actionlint + ShellCheck
python ./tools/checks.py black        # Run a single check
python ./tools/checks.py flake8
python ./tools/checks.py mypy
python ./tools/checks.py pyright
python ./tools/checks.py actionlint
python ./tools/checks.py shellcheck
```

actionlint lints the tracked workflows directly under `.github/workflows/`
and checks their `run:` blocks through shellcheck; shellcheck lints every
tracked `*.sh`. Both take their files from `git ls-files`, so a path-narrowed
run hands each only its own kind of file and says `no files` when there is
none. Both run from the repository root only. actionlint refuses to run
without shellcheck, and while a `.github/actionlint.yaml` or
`.github/actionlint.yml` is present, tracked or not. A finding is fixed where
it is, never suppressed: no `# shellcheck disable=`, no `.shellcheckrc`, no
actionlint configuration file. A guard in `tests/architecture/` enforces
that, and a finding that cannot be fixed cleanly goes to the maintainer.
Both tools arrive with the dev requirements, so an existing dev container
needs `python -m pip install -r requirements/dev.txt -c requirements/constraints.txt`
once before the hooks find them.

## Tests

```bash
python ./tools/tests.py --short       # Unit tests (filtered output)
python ./tools/tests.py --short --e2e # E2E tests (requires Docker)
python ./tools/tests.py               # Full pytest output
```

### Examples

`examples/` holds runnable SDK examples: an application-owned PKCE login, and
sync and async quickstarts that restore the session it stores.
`tests/examples/test_examples.py` runs each one offline against the fake
network in `tests/_fake_broker.py`, checks that none reads the CLI's
`SMARTBROKER_*` configuration, and starts a fresh interpreter to prove none
loads the CLI; the last two checks cover every file in `examples/` without
being told. `--doctest-modules` imports every example, so all work sits
behind `if __name__ == "__main__":`. Each example
is a standalone file a reader can copy: the few lines that store a session
repeat rather than live in a shared helper, and the tests feed the login's
stored session to both quickstarts so the copies cannot drift apart.

### Artifact tier

`tests/artifacts/` checks the package as a consumer receives it. It installs
the built wheel and the built sdist into fresh virtual environments, once
SDK-only and once with `[cli]`, constrained by `requirements/constraints.txt`,
and probes each install from outside the source tree: the installed version,
the public imports, the entry points, the typing marker, the license and
dependency metadata, and what the sdist ships.

```bash
python tools/build.py
python ./tools/tests.py --short tests/artifacts
```

The tier needs network access, because pip resolves the dependencies from
the index, and a fresh build: rebuild after any change to `pyproject.toml` or
`MANIFEST.in`, or the tests judge stale files. It is collected only when an
explicit target lies inside `tests/artifacts`, so the unit, `--e2e` and `--all`
runs, and a broad target such as `tests/`, never create a virtual environment. `SB_ARTIFACT_DIST` points it at a different
directory than the default `dist/`.

CI runs it in `check_and_coverage` right after the build, uploads that same
`dist`, and every `platform_testing` row downloads it and runs the tier again,
so every Python version and operating system smokes the bytes the required
job built.

## Vendor Documentation

The vendor's own API documentation — the combined portal markdown, the
swagger specs and the bruno collection — is **not distributed with this
repository**. It is vendor-owned material and lives in a separate private
mirror, the *vendor documentation mirror*.

Nothing in the default workflow needs it: the unit and E2E tiers, the
linters and the type checkers all pass without it. It is required only to
run the sandbox response capture, which reads the swagger specs to redact
URL path parameters, and it is useful when reasoning about vendor
behaviour.

Maintainers with mirror access hydrate it into a gitignored working
directory:

```bash
SB_VENDOR_DOCS_REMOTE=<mirror-remote> ./tools/hydrate_vendor_docs.sh
```

The script clones the mirror on first run and updates it afterwards,
always into `docs/api_official/_vendor/`. That directory is gitignored, so
vendor material is never committed here. Re-run the script to pick up
vendor updates.

Our own analysis of the vendor documentation stays public and tracked:
[`docs/api_official/documentation_issues.md`](api_official/documentation_issues.md)
records where the vendor's sources contradict each other, and
[`docs/api_official/captured_responses/`](api_official/captured_responses/README.md)
holds the observed-reality response corpus.

## Sandbox Tests

A separate tier of tests runs against the live Smartbroker+ sandbox.
They are opt-in, never collected by the unit or E2E presets, and require
OAuth credentials. CI does not run them.

### Tiers

| Tier              | Browser? | Network? | Mutates state? | What it validates                                                                  |
| ----------------- | -------- | -------- | -------------- | ---------------------------------------------------------------------------------- |
| `reachability`    | no       | yes      | no             | Token mint, basic API connectivity, fixture wiring.                                |
| `readonly`        | no       | yes      | no             | Read-only SDK and `sbplus` CLI calls (portfolios, positions, profile, …).          |
| `mutating`        | no       | yes      | yes            | Order create / modify / cancel against a dedicated mutating portfolio. Not in CI. |
| `pkce_roundtrip`  | yes      | yes      | no             | Live PKCE browser flow round-trip; never reuses cached tokens.                     |

```bash
python ./tools/tests.py --short --sandbox=reachability
python ./tools/tests.py --short --sandbox=readonly       # bare --sandbox aliases this
python ./tools/tests.py --short --sandbox=mutating       # order create/modify/cancel
python ./tools/tests.py --short --sandbox=pkce_roundtrip # interactive
```

The `mutating` tier additionally requires `SB_SANDBOX_MUTATING_PORTFOLIO_ID`
(may equal the readonly portfolio id) and optionally `SB_SANDBOX_RUN_ID`
(auto-generated short uuid if absent). Orders need nothing beyond the
bearer, so no further token is minted. See
[`tests/sandbox/mutating/README.md`](../tests/sandbox/mutating/README.md)
for prerequisites and the per-test CLI parity table.

### Token resolution

The `sandbox_client` fixture resolves credentials in this order:

1. `SB_SANDBOX_ACCESS_TOKEN` + `SB_SANDBOX_REFRESH_TOKEN` env vars
   (CI-friendly; both must be set; refreshes stay in-process).
2. The **sandbox token cache**: a `sandbox/` directory below the SDK token
   cache (default: `~/.cache/smartbroker-plus/sandbox/`, moved by
   `SMARTBROKER_CACHE_DIR` or `XDG_CACHE_HOME`). It holds the sandbox login
   only, so no command that reads it can reach a production credential.
3. Skip with a hint to log in.

When tokens come from the file cache and are within 30 seconds of
expiry, the fixture refreshes them before yielding the client and
writes the new pair back to the same cache file.

### One-time setup

1. Copy and fill in `.env.sandbox` (sandbox base URL, client id, etc.).
2. Log in once, in a browser. This writes the token, the stored issuer and
   the active pointer into the sandbox token cache, which the test tier and
   the guarded launcher both read:

   ```bash
   python -m tools.sandbox_login    # or --manual to paste the callback URL
   ```

   A login made with plain `sbplus auth login` lands in your own token cache
   and is not seen by either.
   A sandbox login cached by a release before the issuer binding (a token
   row without an issuer) is refused by both; run the login again.

### Operator scripts

Three sandbox-guarded scripts run outside the test presets. Before doing
anything, all three require `SB_SANDBOX_BASE_URL` to be an HTTPS URL at an
origin the SDK declares for the sandbox, or one listed in `APPROVED_ORIGINS`
in `tools/sandbox_target.py`. That list is empty, and widening it is a
reviewed code change, never a setting in `.env.sandbox`. The test tier
applies the same rule to `SB_SANDBOX_BASE_URL`, `SB_SANDBOX_AUTH_BASE_URL` and
`SB_SANDBOX_ENV`, and only it honours the `SB_SANDBOX_ALLOW_NON_SAND`
bypass.

| Script | Purpose | Prerequisites |
|---|---|---|
| `python -m tools.sandbox_login` (run from the repo root) | The one sandbox onboarding: `sbplus auth login` for the `.env.sandbox` credential, into the sandbox token cache. Opens a browser; accepts only `--manual`. | `.env.sandbox` with `SB_SANDBOX_BASE_URL`, `SB_SANDBOX_CLIENT_ID`, `SB_SANDBOX_CLIENT_SECRET`. |
| `python -m tests.sandbox.capture_responses` (run from the repo root) | Drive the SDK against the sandbox and write the redacted response corpus under `docs/api_official/captured_responses/`. | `SB_SANDBOX_BASE_URL` (an approved sandbox origin), `SB_SANDBOX_CLIENT_ID`, `SB_SANDBOX_CLIENT_SECRET`, `SB_SANDBOX_MUTATING_PORTFOLIO_ID`, plus a hydrated `docs/api_official/_vendor/` (see [Vendor Documentation](#vendor-documentation)). |
| `python -m tools.sandbox_cli <args>` (run from the repo root) | Run the CLI against the sandbox only. Reads `.env.sandbox` literally, drops inherited `SMARTBROKER_*` and `SBP_LOG`, and runs every command, `auth status`, `refresh` and `logout` included, against the sandbox token cache without credential selectors. Before starting, it requires that cache to hold exactly the configured credential, active, with the issuer `.env.sandbox` describes. Refuses `-v`, `auth login`, aliases, `--all` and target-changing globals. It passes `SB_SANDBOX_CLIENT_SECRET` to every command, which refuses a secret that is not the cached one: after rotating it in `.env.sandbox`, bind it once with `python -m tools.sandbox_cli auth refresh --rotate-client-secret`. Does not redact — pipe stdout through `skills/sbplus/redact.py` (with `--text` for `auth status`, which prints text), and send stderr to a file that only the operator reads; an agent reports the exit code instead. | `.env.sandbox` with `SB_SANDBOX_BASE_URL`, `SB_SANDBOX_CLIENT_ID`, `SB_SANDBOX_CLIENT_SECRET`, `SB_SANDBOX_PORTFOLIO_ID`, `SB_SANDBOX_ACCOUNT_NUMBER`, and a `python -m tools.sandbox_login` login. |

See [`docs/api_official/captured_responses/README.md`](api_official/captured_responses/README.md)
for the corpus layout and redaction contract.

The capture operator is the **producer** of the corpus; the `mutating`
tier verifies it. They share the SELL resting descriptors, the
`bracket_resting_sell` helper, and the `MERCEDES_BENZ_GETTEX` asset, but
split by role: capture writes the corpus best-effort, while the mutating
tests hard-fail and assert the committed corpus is complete and redacted
without rewriting it. See the
[mutating tier README](../tests/sandbox/mutating/README.md#relationship-to-the-captured-responses-corpus)
for the full comparison.

### CI

Set `SB_SANDBOX_ACCESS_TOKEN` and `SB_SANDBOX_REFRESH_TOKEN` from
GitHub Secrets. The env-var path is read-only and supports
in-process tests; `*_cli.py` subprocess tests still need a populated
file cache.

### Troubleshooting

- *"Sandbox tokens unavailable"* — run `python -m tools.sandbox_login`.
- *`RetryExhaustedError: All 3 retries exhausted` after `ReadTimeout`* —
  the sandbox answered slower than the client waits. Modification
  properties on a freshly placed order have been measured at ~10 s.
  Sandbox clients allow 60 s (`SANDBOX_TIMEOUT_SECONDS`); the SDK's own
  clients default to `DEFAULT_TIMEOUT_SECONDS` (30 s) and accept a
  `timeout=` constructor argument.
- *"Sandbox token refresh failed"* — the refresh token has expired;
  re-run the login command.
- A `reachability` failure auto-skips downstream `readonly` and
  `mutating` tests in the same run.

## Login Session Troubleshooting

Orders are authorised by the login session alone; there is no separate
second-factor step to run first. When a command reports that the session has
ended, exit code `11`, run `sbplus auth logout` and then `sbplus auth login`.

| Symptom | Cause | Fix |
|---|---|---|
| `Session Expired`, exit code 11 | The login session reached its fixed end, or the server ended it | `sbplus auth logout`, then `sbplus auth login` |
| Browser hangs on the environment's loopback (`127.0.0.1:8765/callback` on sand, `127.0.0.1:9442/reachme` on prod), then `Authorization timed out` | A login, or the automatic re-login after the session ended, opened a browser, and the callback port is forwarded to a different local port | Paste the callback URL at the prompt; see [OAuth Callback in the Dev Container](#oauth-callback-in-the-dev-container) |
| `Ignored a callback that does not carry this login's state` on stderr, then `Authorization timed out` | A callback this run did not ask for reached the listener: a tab from an earlier run, a page requesting the callback address, or an authorization-server error that did not echo the state | Finish the login in the tab this run opened, or paste its callback URL at the prompt; an error the server sent is in the ignored tab's address bar |
| `Authorization Code Rejected: … (invalid_grant: Incorrect redirect_uri)` | The port was edited on the *authorize* URL, so the server recorded a redirect URI the exchange does not send | Re-run the login and use `--manual` instead of editing the address bar |

## Logging

See [docs/logging.md](logging.md) for logger names, the `SBP_LOG`
environment variable, CLI-vs-library tier mapping, library-mode usage,
redaction guarantees, and trace-tier guidance.

## CLI Output Columns

See [docs/dev/wide-column-audit.md](dev/wide-column-audit.md) for the
swagger→model→CLI inclusion rule, the scalar-leaf definition, and the header
convention used for `-o wide` output.

## Dependency Automation

`requirements/constraints.txt` is the **compiled lock**: the full pinned
closure produced by `pip-compile` from three **source inputs** —
`pyproject.toml` (runtime ranges), `requirements/dev-compile.in`
(development tool names) and `requirements/overrides.in` (deliberate
transitive pins). Never hand-edit it; regenerate it with `python
tools/lock.py`.

A plain regeneration keeps every pin the lock already records, so it never
clears a `pip-audit` finding on its own. To move only the affected pins, name
each flagged package: `python tools/lock.py --upgrade-package anyio
--upgrade-package urllib3`. The generated header stays unchanged, and
`--check` refuses the option. pip-compile keeps every other pin, so it may
settle on an older release of a named package rather than move a pin that
holds it back: rerun `pip-audit`, and name the blocking dependencies too until
it is clean. If the fixed version is out of reach — a runtime range in
`pyproject.toml` or another package's cap blocks it — widen or pin
deliberately in the source inputs instead of editing the lock.

### Who owns what

Renovate's native `pip-compile` manager is the **sole owner** of that graph.
It reads the compile command out of the lock's generated header, delegates
`pyproject.toml` to its own PEP 621 extractor and the `.in` files to its
requirements extractor, and attaches the regenerated compiled lock to every
source-input update. Standalone `pep621` / `pip_requirements` ownership is
deliberately disabled — two owners is how a runtime floor once moved without
its lock.

| Update | Where it lands | Metadata | Automerge |
|---|---|---|---|
| Runtime dependency (incl. the `cli` extra) | `pyproject.toml` range floor, `rangeStrategy: bump`, plus the regenerated lock | `fix(deps)` | patch / minor / digest only |
| Development tool with a bare name | Bundled lock-file maintenance | `chore(deps-dev)` | yes |
| Indirect (transitive) dependency | Bundled lock-file maintenance | `chore(deps-dev)` | yes |
| Exact pin in `requirements/overrides.in` | The override input plus the lock | `fix(deps)` | no |
| `pip-tools` (the **compiler pin**) | See below | `chore(deps-dev)` | no |

Runtime dependencies stay expressed as ranges: Renovate widens the floor
rather than pinning the published contract. Dependencies whose 0.x minors
break their API — `httpx` and `typer` — are bounded to their current minor,
so every new minor is a deliberate widening rather than a silent upgrade.

### Upgrading the compiler

The compiler pin lives in two places that must agree, and changing it
changes generated output — so it is manual by design. To complete a
`pip-tools` update:

1. Set the new version in `requirements/dev-compile.in`.
2. Set the same version in `constraints.pipTools` in
   `.github/renovate.json5`.
3. Run `python tools/lock.py` and commit the regenerated compiled lock.

`constraints.pipTools` is deprecated upstream but load-bearing: it is what
pins the compiler Renovate runs when it regenerates the lock. It stays until
a Renovate migration offers a replacement.

### Upgrading the development Python

The Python minor of the devcontainer image (`.devcontainer/Dockerfile`) is
the development Python. Everything that depends on it moves together with
the image bump, which Renovate opens for manual review:

- Every single-version workflow job sets up that minor as a literal
  `python-version`; `tests/test_workflow_python_versions.py` fails while one
  still names the old minor.
- `constraints.python` in `.github/renovate.json5` names the same minor, so
  Renovate regenerates the lock under it. No test guards this copy.
- The compiled lock is regenerated under the new image with
  `python tools/lock.py`, which refuses to run under any other minor.

### Dashboard and validation

The **dependency dashboard** issue lists pending, rate-limited and blocked
updates — the place to look when an expected update has not appeared.

Two checks guard the integration itself, both scoped to
dependency-integration changes rather than every pull request:

- `renovate-config-validator` validates the configuration schema.
- A local Renovate extraction writes an **extraction report** that
  `tools/renovate_guard.py` checks for the required source-to-lock
  ownership associations. Reproduce it locally with:

  ```bash
  RENOVATE_PLATFORM=local RENOVATE_REPORT_TYPE=file \
    RENOVATE_REPORT_PATH=renovate-report.json npx --yes renovate@44.26.0
  python tools/renovate_guard.py --report renovate-report.json
  ```

  Local-mode warnings about a missing GitHub token, a comments-only override
  input, `requires-python` and build-system requirements are expected and
  ignored by the guard.

### The merge guarantee, and its limit

`check_and_coverage` installs the pinned compiler and runs `python
tools/lock.py --check` **before** the constrained development environment,
so a source/lock contradiction is reported as itself instead of resurfacing
later as a pip resolver error. It remains the single required
branch-protection status; there is no second lock status.

The guarantee is therefore precise: neither Renovate automerge nor an
ordinary protected merge can land a stale compiled lock. A repository
administrator can still deliberately bypass failing checks — that escape
hatch is a governance decision and is outside what this automation can
promise.

## The Documentation Contract

`tests/architecture/test_documentation_contract.py` treats this
repository's own markdown as an executable specification. It governs every
**git-tracked** `.md` file — the gitignored vendor mirror under
`docs/api_official/_vendor/` is deliberately outside it, because it is absent
in CI — and checks four kinds of documented construct:

- every `sbplus` invocation parses against the real Typer command tree;
- every fenced Python block compiles, and every name it imports from
  `smartbroker_plus_sdk` exists;
- every documented `client.<resource>.<method>()` resolves on the real
  classes;
- every local link points at a file that is there, and a `#fragment` on a link
  to a markdown file names a heading in that file.

The rule contributors trip over: **the contract never executes anything.**
A documented command is verified by parsing only, and a documented method by
attribute resolution. A developer machine has a warm token cache, so running
an `sbplus` command — `--help` included — reaches the live vendor API.

The harvesting lives in `tests/architecture/_doc_sources.py`. Both files
sit under `tests/architecture/` because parsing a documented command needs
the real command tree, which has no public spelling: the contract is a
structural check, and that tree is exempt from the rule that tests reach the
SDK through its public surface. Each internal import there carries a
`# private-import-allow:` pragma naming why. Run it on its own with:

```bash
python ./tools/tests.py --short tests/architecture/test_documentation_contract.py
```

A required option that declares an `envvar` may be omitted in documented
commands: the `sbplus` skill instructs operators to export
`SMARTBROKER_PORTFOLIO` and `SMARTBROKER_ACCOUNT` and leave the flags off.

## Text Encoding Outside `src/`

Every text read or write under `tests/`, `tools/`, `skills/` and `examples/`
names its encoding. Without one Python decodes with whatever codec the locale supplies,
which is cp1252 on a Windows runner and ASCII under a bare `C` locale — and
this repository's markdown and sources are UTF-8, so neither can read them. An
ordinary prose edit that adds one non-ASCII character then breaks the platform
matrix, which is how this rule was found.

`tests/architecture/test_no_locale_bound_text_calls.py` enforces it. The guard
walks the abstract syntax tree of every module under those four trees rather
than matching lines, so it sees a call and its keyword arguments instead of the
same text quoted in a docstring, and it reports every offending call in one run
as `path:line`:

```bash
python ./tools/tests.py --short tests/architecture/test_no_locale_bound_text_calls.py
```

What the guard checks is that the keyword is *present and names a codec*, not
how the value is spelled: `encoding="utf-8"` and `encoding=_ENCODING` are both
accepted. `encoding=None` is not, because it is the locale spelled out, and
neither is a value the call computes — `encoding=locale.getpreferredencoding()`
names the locale as surely as omitting the argument does.

Three boundaries are deliberate:

- **Binary handles are left alone.** `open(p, "rb")` takes no encoding
  argument, and the guard does not ask it for one. It does not police the
  reverse either: passing `encoding=` to a binary handle raises `ValueError`
  the moment the line runs, which needs no separate guard.
- **`.open()` is exempt on two shapes that open no file** — a receiver named
  `webbrowser`, and a call carrying `...`, which is how mockito spells a
  stubbed call. Every other `.open()`, bare included, is checked.
- **`src/` is outside the rule.** It has no bare text read and gains no
  encoding argument.

A pipe is two halves, and naming the encoding fixes only ours. A `subprocess`
call that decodes a child's output also passes `errors="replace"`, because the
child still encodes with *its* locale codec: on the Windows runner that is
cp1252, and a strict UTF-8 decode of cp1252 bytes turns an unrelated test into
a `UnicodeDecodeError` instead of a readable assertion. Where we own the child
— `skills/sbplus/redact.py` — it reads and writes bytes and does its own UTF-8
decoding, so its stdio codec never depends on the operator's locale.

## Pre-commit Hooks

Pre-commit hooks run automatically on `git commit`. They execute:
- **detect-secrets** — credential scanning against `.secrets.baseline`;
  runs first so a rejected commit fails before the type checkers
- **black** — code formatting
- **unasync-check** — `python tools/unasync.py --check`; fails if any
  generated sync twin is stale (slotted between black and flake8)
- **flake8** — linting (wemake-python-styleguide)
- **mypy** — type checking
- **pyright** — type checking (Pylance engine)
- **actionlint** — `python3 ./tools/checks.py actionlint` on a commit that
  touches `.github/workflows/`; lints every tracked workflow, including the
  shell in its `run:` blocks through shellcheck
- **shellcheck** — `python3 ./tools/checks.py shellcheck` on a commit that
  touches a shell script; lints every tracked `*.sh`
- **check-mockito** — rejects `unittest.mock` and `monkeypatch.setattr` in
  the test suite; mocking is mockito throughout
- **check-no-basic-config** — rejects `logging.basicConfig` under `src/` and
  `tests/`; a library never configures the root logger
- **check-no-private-import** — rejects imports of underscore modules; tests
  reach the SDK through its public surface. Only `tests/architecture/` imports
  internals (two `--allow-in-tests` entries, otherwise a
  `# private-import-allow:` pragma). The architecture sweep covers `tools/`
  and `examples/` as well; `tools/sandbox_credential.py` holds the one
  operator-tool allowance

The last three come from the shared
[sten-precommit-hooks](https://github.com/stevenengland/sten-precommit-hooks)
repository; the rest run from this environment. Hooks run only on commit, so
the unit suite applies the same three rules to every tracked file as well,
reading the import allowances from the hook arguments: a commit made where
the hooks were not installed still fails `python ./tools/tests.py`. The sweep
is a hand-kept mirror of the hook package at the pinned `rev:` and fails when
that `rev:` moves, so a bump means re-reading the guards. Where it departs
from the hooks it is deliberately stricter: it ignores a `files:` override,
reads only the single-token `--allow=X` form, and matches `src` and `tools`
path segments on the repository-relative path rather than the resolved one.
Running the hook package's own code is the intended replacement for the
mirror. Run the sweep on its own with:

```bash
python ./tools/tests.py --short tests/architecture/test_commit_hook_guards_hold_over_the_tree.py
```

detect-secrets stays a hook only: its verdict depends on its plugin set and
the audited baseline.

The hook reads import lines only. The same rule, extended to attribute chains,
`sys.modules` lookups and module paths handed to the import machinery, mockito
or `monkeypatch`, is enforced by an architecture test, which also rejects any
import of `tests/architecture/` from outside it. It walks the syntax tree, so a
module path computed at run time is beyond it; see
[`docs/decisions/tests-through-the-public-surface.md`](decisions/tests-through-the-public-surface.md):

```bash
python ./tools/tests.py --short tests/architecture/test_tests_use_the_public_surface.py
```

> **Sync/async twins:** edit the async `_X_async.py` source, then run
> `python tools/unasync.py` to regenerate its committed sync `_X.py`
> twin (never hand-edit a twin — it carries a `DO NOT EDIT` header). The
> same `--check` runs in CI before the test suite. Rationale:
> [`docs/decisions/unasync-for-sync-async-parity.md`](decisions/unasync-for-sync-async-parity.md).

> **Note:** Use a timeout of at least **120 seconds** when committing via
> tooling, as pyright in particular can be slow.

To run hooks manually:

```bash
pre-commit run --all-files
```

## Secret Scanning

`detect-secrets` runs twice: as the first pre-commit hook, and in
`code_security.yml` over `git ls-files`. Both read the same committed
`.secrets.baseline`. The hook is local and skippable with `--no-verify`;
the workflow runs on every pull request to `main` regardless, which is
what catches a commit that skipped the hook. It is not a required status
check, so it reports rather than blocks. A `[skip ci]` in the pull
request title does not skip it. Rationale and the gitleaks
comparison:
[`docs/decisions/detect-secrets-for-credential-scanning.md`](decisions/detect-secrets-for-credential-scanning.md).

The baseline is an allowlist of **verified false positives** — every
entry is audited `is_secret: false`. It holds the RFC 7636 Appendix B
PKCE test vectors, the dummy `DE0001234567`-shaped ISINs and account
numbers, and the placeholder client-secret fixtures. Entries are
keyed to a hashed string at a line, so a real credential next to an
allowlisted fixture still trips the hook.

When a new fixture trips a plugin, either annotate the line:

```python
_CLIENT_SECRET = "test-secret"  # pragma: allowlist secret
```

or, for anything more than a one-off, re-scan and audit:

```bash
detect-secrets scan --baseline .secrets.baseline   # re-anchor / add entries
detect-secrets audit .secrets.baseline             # mark each one
```

Never add an entry you have not looked at — an unaudited baseline is
just a record of what the tool happened to find.

The version lives in exactly one place: the hook `rev:` in
`.pre-commit-config.yaml`. The workflow reads it from there at install
time, because a different version means a different plugin set and the
baseline is keyed to it. No manager in `.github/renovate.json5` owns
that pin, so upgrading is manual — bump `rev`, re-scan, re-audit
anything the new plugin set adds.

To reproduce the CI scan locally:

```bash
git ls-files -z | xargs -0 detect-secrets-hook --baseline .secrets.baseline
```

### Scanning the whole history

Both copies scan the working tree, never the pack. A credential that was
committed and later deleted is invisible to them — which is exactly the
shape of old#632 — so the history is scanned separately, by hand, when it
matters: before the repository goes public, and after any pack rewrite.

Run the scan in a fresh clone or a mirror clone. Every object in such a
pack is reachable from a ref, and the completeness check below relies
on that. A clone from a local path copies the object files as they are,
unreachable objects included. Clone over the network, or pass
`--no-local`.

The recipe writes every blob in the pack out under its original file
name. It checks that no blob is missing, then scans the result as a
directory:

```bash
dump=$(mktemp -d)
git rev-list --all --objects \
  | git cat-file --batch-check='%(objecttype) %(objectname) %(rest)' \
  | while read -r type sha path; do
      [ "$type" = blob ] || continue
      out="$dump/$sha-${path##*/}"
      [ -e "$out" ] || git cat-file blob "$sha" > "$out"
    done
ls "$dump" | cut -d- -f1 | sort > scanned.txt
git cat-file --batch-all-objects --batch-check='%(objecttype) %(objectname)' \
  | awk '$1 == "blob" {print $2}' | sort > expected.txt
cmp scanned.txt expected.txt
(cd "$dump" && detect-secrets scan --all-files .) > history.json
```

Each of these details fails silently if it is ignored:

- `git cat-file` reports the type of each object, and only blobs are
  written out. `git rev-list` also lists trees with a path.
  `git cat-file blob` fails on a tree and leaves an empty file.
- The path is read as the rest of the line, so a path with spaces stays
  whole. A filter that splits on spaces drops every file whose path
  contains one.
- `cmp` compares the dumped blobs with every blob in the pack. It prints
  nothing when the two sets match. Any output means the scan does not
  cover the whole history. In a clone that holds unreachable objects it
  also reports those.
- The original file name must be kept. The plugins are filetype-aware,
  and an extensionless dump finds nothing.
- The scan must run from inside the dump directory against a relative
  path. `detect-secrets scan` given an absolute path reports no results
  at all.

A run that finds zero secrets across the whole pack is a signal to check
the recipe, not a clean bill of health.

Triage what comes out by comparing each `hashed_secret` against
`.secrets.baseline`. Anything already in the baseline is a fixture that
has been audited; ignore the baseline's own blobs, whose stored hashes
the scanner re-detects. What remains is the list to look at by hand.

`detect-secrets` reads only blobs. A value that is known to have leaked
can also sit in a commit message or an annotated tag message. Search for
such values as literals, in every object in the pack, reachable or not:

```bash
git cat-file --batch-all-objects --unordered --batch \
  | grep -a -c -F -f "$literals"   # must print 0
```

`$literals` names a file outside the repository with one known value per
line. List every spelling of a value, for example an IBAN with and
without the spaces between its groups.

## Cutting a Release

The release process is entirely PR-based — no manual tag pushes or version-bump commands needed.

1. **Edit `version.txt`** on a feature branch (e.g. change `0.2.0` → `0.3.0`).
2. **Open a PR** and merge it to `main`.
3. **`release_publishing.yml` takes over on the push to `main`:**
   - `detect-and-tag-new-version` runs on a push only. [salsify/action-detect-and-tag-new-version](https://github.com/salsify/action-detect-and-tag-new-version) reads `version.txt` and creates a matching git tag if the version changed.
   - `build-and-upload-artifacts` installs nothing but `build` and `twine`, constrained by `requirements/constraints.txt`, builds with `python tools/build.py` (sdist + wheel, validated by `twine check`), records the sha256 of every file in `dist` as a job output and uploads `dist`. No development dependency is installed in this job, so none can change the bytes that are published.
   - `test-and-smoke` installs the development dependencies, runs the code checks and the unit and E2E tests, then downloads that `dist`, checks it against the recorded digests and runs the [artifact tier](#artifact-tier) against it.
   - When a new tag was created and both jobs passed, `pypi_publish` uploads that `dist` to **PyPI** through the `pypi` environment, and `pypi-test-publish` uploads it to **Test PyPI** through the `testpypi` environment. The publish jobs check out nothing and install nothing: each downloads the artifact, checks it against the recorded digests and hands it to the publish action.
   - Release notes are drafted via release-drafter after the PyPI upload.

A push that leaves `version.txt` unchanged builds and tests `main` and publishes nothing. No condition in the workflow reads a commit message or a pull request, so neither can start a test release or widen what a run publishes. GitHub's own [skip instructions](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/skip-workflow-runs) are the exception that can only subtract: `[skip ci]` or a similar marker in the pushed commit's message suppresses the whole push run before any condition is read, so a version bump pushed with one is neither tagged nor published.

The tag is created at the start of the run, before the build and the tests finish. A release whose build, tests or upload fail leaves that tag in place without a published version (existing behaviour).

What is published is what was smoked because of a digest hand-off. The build job writes the sha256 of each file in `dist` into a job output; `test-and-smoke` and each publish job check the downloaded `dist` against it before using it, and fail on a changed, missing or extra file. The build job is also the only job that uploads `dist`, its upload never overwrites, and no job's token holds `actions: write`, but those alone do not settle it: an artifact can be replaced through a job's runtime token, which is not the `GITHUB_TOKEN` those permissions limit. `tests/test_artifact_smoke_wiring.py` and `tests/test_release_publishing.py` pin these properties of the workflow, and `tests/test_release_dist_digests.py` runs the two digest scripts against a scratch `dist`.

### `.devN` pre-releases (Test PyPI)

A test release is a manual run of the workflow from `main`; nothing in a commit or a pull request starts one. Anyone with write access to the repository can start it, and the `testpypi` environment decides whether it may publish:

- On GitHub: **Actions → Release Publishing → Run workflow**, branch `main`.
- From a terminal:

  ```bash
  gh workflow run release_publishing.yml --ref main
  ```

The build job finds the most recently uploaded release on Test PyPI (by the upload time of its files; a release whose files were all deleted is not a candidate) and takes its base version `X.Y.Z`. The next version is `X.Y.Z.devN` with `N` one above the highest `.devN` on that base among every release the index lists, deleted ones included, because a deleted release's file names cannot be uploaded again (a final release with no `.devN` on its base gives `.dev1`). When no release on the index has files, `version.txt` gives the base and the same numbering applies. It builds that version. `tools/next_dev_version.py` computes it from the index's answer and the HTTP status the workflow step passes to it: a 404 means the project is not on Test PyPI yet, so `version.txt` plus `.dev1` seeds the first test release; any other status than 200, and index data the script cannot read, fails the run. `pypi-test-publish` uploads it once the checks, the tests and the artifact tier pass. A test release never creates a tag and never publishes to PyPI. Started from any other branch, a run uses that branch's copy of `release_publishing.yml`, not the one on `main`: this copy's condition publishes nothing outside `main`, but an edited copy on another branch can say anything, and what stops it is the environments' deployment branch rule (see below), not this file.

No `.devN` tag is created; the canonical `version.txt` is unchanged.

To withdraw a test release, **yank** it on Test PyPI (the release's Options → Yank). A yanked release stays on the index with its files, so the numbering above keeps stepping past it. Do not delete a whole release: the index then stops listing it while Test PyPI keeps its file names reserved, so a deleted number above every listed one on that base is picked again and the upload is rejected on every retry. Deleting only some files is fine, since the release stays listed.

If a release was deleted anyway, start the next run with a minimum `.devN` number one above the highest deleted one. On GitHub, fill in the **Lowest .devN number for this test release …** field on the Run workflow form (the `min_dev_number` input); from a terminal:

```bash
gh workflow run release_publishing.yml --ref main -f min_dev_number=6
```

The next version is then `X.Y.Z.devN` on the base chosen as above, with `N` at least the number given; a lower number changes nothing. The build job refuses a value that is not a whole number from 1 to 999999 before it runs anything with it. Leave the field at its default `1` for a regular test release.

### Release environments (one-time setup)

The publish jobs authenticate by trusted publishing: each mints a short-lived OIDC token, which PyPI exchanges for an upload credential. Two settings outside this repository decide whose token that can be. The workflow names them but cannot check them.

1. **GitHub, Settings → Environments.** Create `pypi` and `testpypi`. For each, set **Deployment branches and tags** to **Selected branches and tags** with the single branch rule `main` and no tag rule. Optionally add required reviewers, so that every release or test release waits for an approval, and turn off the administrator bypass. Deployment branch rules and required reviewers depend on the repository's visibility and the account's plan: if the Environments page offers no deployment branch rule for this repository, the `environment:` lines in the workflow add no protection, and any branch's copy of the workflow can publish through a trusted publisher bound to the environment. A job that names an environment the repository lacks creates it when it runs, without any rule, so create both before the first release.
2. **PyPI and Test PyPI, the project's Publishing settings.** The trusted publisher names this repository, the workflow `release_publishing.yml` and the environment: `pypi` on pypi.org, `testpypi` on test.pypi.org. A publisher without an environment accepts a token from any branch whose workflow has that file name, so remove it once the environment-bound one exists.

Not covered: `python -m build` installs the build backend (`setuptools`, from `build-system.requires` in `pyproject.toml`) into an isolated environment straight from the index, so it is not pinned, and `requirements/constraints.txt` pins versions without hashes.
