# smartbroker-plus-sdk

Typed Python SDK wrapping Smartbroker+ API.
Python 3.11+. Dev guide: @docs/development.md. Module map:
@docs/architecture.md. Domain glossary: @docs/ubiquitous_language.md.
Scope: Pure API wrapper + CLI

ALWAYS read @AGENTS_PRIVATE_INSTRUCTIONS.md if exists.

## Security
Never expose IDs like `accountNumber`, `portfolioId`. Never expose tokens. Redact.

Driving `sbplus` against a live sandbox or production environment: read
@skills/sbplus/SKILL.md first and pipe every invocation through
`skills/sbplus/redact.py`. That skill is also what external agents install.

## Environment

Devcontainer. Deps preinstalled in system Python. Use `pip`. No
`venv`/`pipx`/`uv`/`poetry` for work inside the container. A checkout
outside it follows the System Python section of @docs/development.md.

## Commands

```bash
gh                                       # GitHub CLI
python ./tools/checks.py --short         # Black+Flake8+MyPy+Pyright (terse)
python ./tools/checks.py                 # Same, verbose
python ./tools/tests.py --short          # Unit (filtered)
python ./tools/tests.py --short --e2e    # E2E only
python ./tools/tests.py --short --all    # Unit + E2E
python ./tools/tests.py --short tests/artifacts  # Artifact tier (run python tools/build.py first)
python tools/unasync.py                  # Regenerate sync twins from `_X_async.py`
python tools/unasync.py --check          # Fail if any sync twin is stale (pre-commit/CI gate)
```

Narrowed invocations (prefer over raw pytest/flake8/mypy/pyright —
wrappers filter output and save tokens):

```bash
# one tool, project-wide
python ./tools/checks.py --short flake8

# one tool, one file (mypy auto-adds --follow-imports=silent)
python ./tools/checks.py --short mypy src/smartbroker_plus_sdk/_client.py

# all tools, narrowed to path(s)
python ./tools/checks.py --short src/smartbroker_plus_sdk/exceptions.py

# single test by nodeid (coverage auto-disabled when targets given)
python ./tools/tests.py --short tests/test_foo.py::TestX::test_y

# explicit e2e file — default marker overridden, no need for --e2e
python ./tools/tests.py --short tests/e2e/test_foo.py
```

Pre-commit hooks (detect-secrets, black, flake8, mypy, pyright) on
`git commit`. Secrets: `.secrets.baseline` allowlists audited false
positives — see the Secret Scanning section of @docs/development.md.
Timeout **120 s+** — pyright slow.

## Exploration scope

Keep searches tight. Saves tokens, avoids context poisoning.

- Code: `src/`, `tests/`. Scripts: `tools/`.
- Docs: on-demand only.
- Use `ripgrep` (`rg`) / `grep` tool — honors `.gitignore`.
- Shortened tool output: `head`, `tail`, `git log --oneline -20`,
  `git diff -- <path>`, `pytest --short`. Full dumps on failure only.
- Skip: caches (gitignored), `tmp/`, `plans/`, `htmlcov/`, `coverage.xml`.

## Architecture rules

Full module map: @docs/architecture.md.

- Public surface: `smartbroker_plus_sdk`, `.trading`, `.market`, `.account`, `.exceptions`.
  Underscore modules internal — never import them from tests, examples, or docs;
  `tests/architecture/` is the one structural exemption — enforced by
  `tests/architecture/test_tests_use_the_public_surface.py`.
- Sync/async parity: the async `_X_async.py` is the source of truth; the sync `_X.py` twin is generated
  by `python tools/unasync.py` and committed — never hand-edit a twin (it carries a `DO NOT EDIT` header).
  Edit the source, regenerate, commit both. `SmartbrokerClient` / `AsyncSmartbrokerClient` in `_client.py`
  stay hand-written. See @docs/decisions/unasync-for-sync-async-parity.md.
- Text I/O under `tests/`, `tools/` and `skills/` names its encoding; a subprocess that
  decodes a child's output also passes `errors="replace"`.
  `tests/architecture/test_no_locale_bound_text_calls.py` sweeps those trees and names the
  offending `path:line`. `src/` is outside the rule.
- Stack: `httpx`, Pydantic v2, Typer + Rich (CLI).
- Errors: raise only within `SmartbrokerApiError` hierarchy from public APIs; never leak `httpx.*`.
- New resource: models → `_models/`, resource → `_resources/`, wire into `_client.py`, re-export
  from `__init__.py` + sub-namespace, add sync + async tests, add CLI cmd. See @docs/architecture.md.

## Code standards

- `setup.cfg`: NEVER modify without consulting user.
- No `noqa`, `type: ignore`, `--no-verify` suppressions.
- One class / main component per file.
- Google-style docstrings.
- TDD: tests before or alongside implementation.
- Bug fixes: diagnose why existing tests missed it; improve them.
- No comments unless WHY non-obvious.
- Conventional commit messages, human-written style.
- Skills when relevant: **tdd** (features + fixes), **clean-code**
  (production code).
- Never touch `changelog.md` — auto-generated.

## Testing

Mocking: **mockito** (not `unittest.mock`). E2E: **testcontainers** via
`--e2e`/`--all`. Key fixtures: `when`, `unstub` in `tests/conftest.py`.

Architecture invariants live in `tests/architecture/` and walk the syntax
tree rather than matching lines.

Documented commands and snippets are a tested surface: git-tracked markdown
is checked by `tests/architecture/test_documentation_contract.py`. Never
verify one by running it — see @docs/development.md.

## Conversation Style
- be concise

## References

The vendor's own API documentation is not distributed with this repository.
When `docs/api_official/_vendor/` is present (see @docs/development.md for
how to hydrate it), read `_vendor/b2b_api_doc.md` for API questions (!LARGE),
with more detail in `_vendor/swagger` and the bruno collection in
`_vendor/sb_brunocollection`. Bruno wins over swagger. When the directory is
absent, say so rather than guessing at vendor behaviour.
Third API-truth pillar — observed reality: `docs/api_official/captured_responses/`
holds the committed-redacted sandbox response corpus. When it contradicts
swagger/bruno, the corpus wins. See its `README.md`.
