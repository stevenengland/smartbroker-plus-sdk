## Project Intention

**smartbroker-plus-api** — Python SDK for the Smartbroker+ B2B API

- **Audience:** Python developers integrating with the Smartbroker+ platform
- **Scope boundary:** Pure API wrapper — no trading strategies, analytics, or persistent token storage


## Environment

- **Dev container:** open in VS Code → "Reopen in Container". All tools pre-configured.
- **Python floor:** `>=3.11`.
- **Config split:** runtime packaging metadata lives in `pyproject.toml`; linter / type-checker / test settings live in `setup.cfg`. Never modify `setup.cfg` without consulting the user.
- **Pre-commit hooks** (black, flake8, mypy, pyright) run on `git commit`.
  Use a timeout of at least **120 seconds** when committing via tooling, as pyright in particular can be slow.


## Commands

```bash
gh # GitHub CLI
python ./tools/checks.py # Black + Flake8 + MyPy + Pyright
python ./tools/tests.py --short # unit tests
python ./tools/tests.py --short --e2e # + E2E (requires Docker)
python ./tools/build.py # build sdist + wheel and run twine check
```


## Architecture Rules

- **Public-surface invariant:** No unprefixed submodule may exist under `src/smartbroker_plus_api/` other than `__init__.py`, `exceptions.py`, `py.typed`, `__main__.py`, and the curated sub-namespace directories (`trading/`, `market/`, `account/`). All implementation lives in underscore-prefixed packages (`_auth/`, `_models/`, `_resources/`, `_transport/`, `_client.py`, `_exceptions.py`).
- **Re-export idiom:** Every symbol in `__init__.py`, `exceptions.py`, and sub-namespace `__init__.py` files must use the `from ._x._y import Z as Z` (or `from .._x._y import Z as Z` from sub-namespaces) form so mypy/pyright treats it as explicitly public.
- **Internal-import rule:** Internal modules must import from other internal modules using their private paths (e.g. `from smartbroker_plus_api._models._common import ...`), never through the public re-export surface (`smartbroker_plus_api.__init__`).
- **Curated sub-namespaces:** `trading/`, `market/`, and `account/` are public type-only slices re-exporting models, enums, and filters grouped by domain. Resource classes remain internal, and `SmartbrokerClient` / `AsyncSmartbrokerClient` stay the single entry-point clients.
- **Sync/async parity rule:** Every public client/resource ships in both sync (`Foo`) and async (`AsyncFoo`) flavors with matching method names and return types. Both classes live in the same `_resources/<name>.py` file. Every test covering `Foo` must have an async counterpart for `AsyncFoo` in the same test file.
- **New-resource checklist:**
    1. Add domain models to `_models/<name>.py`.
    2. Add `Foo` + `AsyncFoo` to `_resources/<name>.py`.
    3. Wire both flavors into `_client.py` (`SmartbrokerClient` and `AsyncSmartbrokerClient`).
    4. Re-export public symbols from `__init__.py` via the `from ._x._y import Z as Z` idiom.
    5. Slot symbols into the curated sub-namespace (`trading/`, `market/`, `account/`) when the domain fits.
    6. Update `setup.cfg [flake8] per-file-ignores` only when a new file needs a specific WPS relaxation, with an inline comment explaining why.
    7. Add sync + async coverage to `tests/resources/test_<name>.py`.
    8. Add CLI wiring in `_cli/_<topic>_cmd.py`; use existing output helpers (`_output.py`, `_output_format.py`) and `_error_handler.py` for consistent exit codes.
    9. Verify `python ./tools/checks.py` and `python ./tools/tests.py --short` green, coverage ≥ 90 %.


## Code Standards

- **setup.cfg**: NEVER modify without consulting the user
- No `noqa` or `type: ignore` suppressions — exception: `noqa` is acceptable
  on Pydantic field definitions whose names/aliases must match the vendor API 1:1
  (e.g. WPS110/WPS226 on API-dictated identifiers)
- Single class or main component per file
- Google style docstrings
- TDD: write tests before or alongside implementation
- Fixing issues: also diagnose why existing tests missed it; improve them
- When applicable, use available skills to improve output quality:
  - **tdd** skill — use for all new features and bug fixes
  - **clean-code** skill — use when writing or refactoring production code
- If you commit, write commit messages as a human developer would.
- Default to NO comments - only add comments when the WHY is not obvious.
- Follow [Conventional Commits](https://www.conventionalcommits.org/) for commit messages (mirrors `CONTRIBUTING.md`).


## Testing

- Mocking: **mockito** (not unittest.mock)
- E2E: **testcontainers**; requires Docker + `--e2e` flag
- Key fixtures: `when`, `unstub` (in `tests/conftest.py`)
- **Two tiers of CLI tests:**
  - *Unit tests* (`test_cli_output.py`, `test_cli_payload_loader.py`, `test_cli_error_handler.py`,
    `test_cli_logging_setup.py`) — test the helper module directly; docstring says "Unit tests for the _X helper module".
  - *CLI-surface tests* (`test_cli_auth_cmd.py`, `test_cli_orders_cmd.py`, etc.) — use `CliRunner`
    and assert only on stdout/stderr/exit code.


## External APIs

The vendor API is documented in `docs/api_official`.
Use @docs/api_official/b2b_api_doc.md if any questions about the API arise.
If more details are needed, use the Swagger documentation in `docs/api_official/swagger`.
Use the bruno collection in `docs/api_official/sb_brunocollection` only if Swagger is not enough to understand the API, as it is more verbose and token intensive.
