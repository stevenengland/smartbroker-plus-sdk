# Development Guide

## Dev Container (Recommended)

1. Open this project in VS Code
2. When prompted, click **"Reopen in Container"**
3. Wait for the container to build and `post-create.sh` to complete
4. You're ready — pre-commit hooks, linters, and tests are pre-configured

## Quality Checks

```bash
python ./tools/checks.py              # Run all: Black + Flake8 + MyPy + Pyright
python ./tools/checks.py black        # Run a single check
python ./tools/checks.py flake8
python ./tools/checks.py mypy
python ./tools/checks.py pyright
```

## Tests

```bash
python ./tools/tests.py --short       # Unit tests (filtered output)
python ./tools/tests.py --short --e2e # E2E tests (requires Docker)
python ./tools/tests.py               # Full pytest output
```

## Pre-commit Hooks

Pre-commit hooks run automatically on `git commit`. They execute:
- **black** — code formatting
- **flake8** — linting (wemake-python-styleguide)
- **mypy** — type checking
- **pyright** — type checking (Pylance engine)

> **Note:** Use a timeout of at least **120 seconds** when committing via
> tooling, as pyright in particular can be slow.

To run hooks manually:

```bash
pre-commit run --all-files
```

## Cutting a Release

The release process is entirely PR-based — no manual tag pushes or version-bump commands needed.

1. **Edit `version.txt`** on a feature branch (e.g. change `0.2.0` → `0.3.0`).
2. **Open a PR** and merge it to `main`.
3. **`release_publishing.yml` takes over automatically:**
   - [salsify/action-detect-and-tag-new-version](https://github.com/salsify/action-detect-and-tag-new-version) reads `version.txt` and creates a matching git tag if the version changed.
   - The package is built with `python tools/build.py` (sdist + wheel, validated by `twine check`).
   - Artifacts are published to **Test PyPI** (always, when a `[test-release]` keyword is in the commit message or a new tag was created).
   - Artifacts are published to **PyPI** only when a new tag was created.
   - Release notes are drafted via release-drafter.

### `.devN` pre-releases (TestPyPI seed)

To push a pre-release to Test PyPI without cutting a real version:

1. Make any commit on your branch and include `[test-release]` in the commit message.
2. Merge to `main`.
3. The workflow reads `version.txt`, appends `.dev1` (or increments an existing `.devN`), and publishes that version to Test PyPI only.

No `.devN` tag is created; the canonical `version.txt` is unchanged.
