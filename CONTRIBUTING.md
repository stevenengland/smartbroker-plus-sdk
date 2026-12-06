# Contributing

Thank you for your interest in contributing. This guide covers everything you
need to get started.

## Development setup

The full setup walkthrough is in **[docs/development.md](docs/development.md)**.

In short: open the project in VS Code and choose *Reopen in Container*. The
pre-commit hooks, linters and tests come configured.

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
`check-mockito`, `check-no-basic-config` and `check-no-private-import`. The
[pre-commit hooks](docs/development.md#pre-commit-hooks) section of the
development guide says what each one enforces.

When you commit through tooling, use a timeout of at least **120 seconds**.
Pyright in particular can be slow.

## Commit and branch conventions

This project follows [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <short description>
```

Common types: `feat`, `fix`, `refactor`, `docs`, `chore`, `ci`, `test`.

Name branches like this:

| Context | Pattern | Example |
|---|---|---|
| Issue work | `issue-<NN>` | `issue-42` |
| Feature (no issue) | `feat/<slug>` | `feat/order-pagination` |
| Bug fix (no issue) | `fix/<slug>` | `fix/token-refresh` |

## Pull requests

Before you open a PR, make sure of these points:

- All pre-commit hooks pass. Check with `pre-commit run --all-files`.
- Coverage is 90% or more. `--cov-fail-under=90` enforces it.
- Behaviour changes are tested. Unit tests use
  [mockito](https://pypi.org/project/mockito/) and E2E tests use
  [testcontainers](https://pypi.org/project/testcontainers/). Tests outside
  `tests/architecture/` reach the SDK through its public surface only
  ([why](docs/decisions/tests-through-the-public-surface.md)).
- The PR title follows the Conventional Commits format. It is used to generate
  the release notes.
- Documentation follows the [writing style](docs/writing_style.md).

## Reporting security issues

See [SECURITY.md](SECURITY.md) for how to report a vulnerability.
