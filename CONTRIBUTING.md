# Contributing

Thank you for your interest in contributing! This guide covers everything you
need to get started.

## Development Setup

For the full setup walkthrough, see **[docs/development.md](docs/development.md)**.

Quick reference: open the project in VS Code and choose *Reopen in Container*.
Pre-commit hooks, linters, and tests are pre-configured.

### Quality checks

```bash
python ./tools/checks.py           # Black + Flake8 + MyPy + Pyright + actionlint + ShellCheck
```

### Tests

```bash
python ./tools/tests.py --short          # Unit tests
python ./tools/tests.py --short --e2e    # E2E only (requires Docker)
python ./tools/tests.py --short --all    # Unit + E2E
```

The unit tier also runs every file in `examples/` offline
(`tests/examples/test_examples.py`).

### Pre-commit hooks

Hooks run automatically on `git commit`: `detect-secrets`, `black`,
`unasync-check`, `flake8`, `mypy`, `pyright`, `actionlint`, `shellcheck`,
`check-mockito`, `check-no-basic-config` and `check-no-private-import`. See
the [Pre-commit Hooks](docs/development.md#pre-commit-hooks) section of the
development guide for what each one enforces.

When committing via tooling, use a timeout of at least **120 seconds** —
pyright in particular can be slow.

## Commit & Branch Conventions

This project follows [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <short description>
```

Common types: `feat`, `fix`, `refactor`, `docs`, `chore`, `ci`, `test`.

**Branch naming:**

| Context | Pattern | Example |
|---|---|---|
| Issue work | `issue-<NN>` | `issue-42` |
| Feature (no issue) | `feat/<slug>` | `feat/order-pagination` |
| Bug fix (no issue) | `fix/<slug>` | `fix/token-refresh` |

## Pull Requests

Before opening a PR, make sure:

- **All pre-commit hooks pass** — `pre-commit run --all-files`
- **Coverage is ≥ 90%** — enforced via `--cov-fail-under=90`
- **Behaviour changes are tested** — unit tests use
  [mockito](https://pypi.org/project/mockito/) and E2E tests use
  [testcontainers](https://pypi.org/project/testcontainers/); tests outside
  `tests/architecture/` reach the SDK through its public surface only
  ([why](docs/decisions/tests-through-the-public-surface.md))
- The PR title follows the Conventional Commits format (used to auto-generate
  release notes)

## Reporting Security Issues

See [SECURITY.md](SECURITY.md) for the vulnerability-reporting process.
