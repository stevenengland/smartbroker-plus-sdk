## Project Intention

**smartbroker-plus-api** — Python SDK for the Smartbroker+ B2B API

- **Audience:** Python developers integrating with the Smartbroker+ platform
- **Scope boundary:** Pure API wrapper — no trading strategies, analytics, or persistent token storage


## Commands

```bash
glab                                  # GitLab CLI (or: gh for GitHub)
python ./tools/checks.py              # Black + Flake8 + MyPy + Pyright
python ./tools/tests.py --short       # unit tests
python ./tools/tests.py --short --e2e # + E2E (requires Docker)
```

- **Pre-commit hooks** (black, flake8, mypy, pyright) run on `git commit`.
  Use a timeout of at least **120 seconds** when committing via tooling,
  as pyright in particular can be slow.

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


## Testing

- Mocking: **mockito** (not unittest.mock)
- E2E: **testcontainers**; requires Docker + `--e2e` flag
- Key fixtures: `when`, `unstub` (in `tests/conftest.py`)

## External APIs

The vendor API is documented in `docs/api_official`.
Use @docs/api_official/b2b_api_doc.md if any questions about the API arise.
If more details are needed, use the Swagger documentation in `docs/api_official/swagger`. 
Use the bruno collection in `docs/api_official/sb_brunocollection` only if Swagger is not enough to understand the API, as it is more verbose and token intensive.
