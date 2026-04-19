# Contributing

Thank you for your interest in contributing! This guide covers everything you
need to get started.

## Development Setup

For the full setup walkthrough, see **[docs/development.md](docs/development.md)**.

Quick reference: open the project in VS Code and choose *Reopen in Container*.
Pre-commit hooks, linters, and tests are pre-configured.

### Quality checks

```bash
python ./tools/checks.py           # Black + Flake8 + MyPy + Pyright
```

### Tests

```bash
python ./tools/tests.py --short          # Unit tests
python ./tools/tests.py --short --e2e   # Unit + E2E (requires Docker)
```

### Pre-commit hooks

Hooks run automatically on `git commit` (black, flake8, mypy, pyright).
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
  [testcontainers](https://pypi.org/project/testcontainers/)
- The PR title follows the Conventional Commits format (used to auto-generate
  release notes)

## Reporting Security Issues

See [SECURITY.md](SECURITY.md) for the vulnerability-reporting process.
