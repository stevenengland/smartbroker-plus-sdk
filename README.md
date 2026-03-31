# smartbroker-plus-api

Python SDK for the Smartbroker+ B2B API.

## Quick Start

### Development (devcontainer)

1. Open in VS Code
2. "Reopen in Container"
3. Ready — pre-commit hooks, linters, and tests are pre-configured

### Bare Metal

```bash
./tools/setup_bare_metal.sh
```

### Docker

```bash
./tools/build_docker_container.sh
docker compose -f docker/compose.yaml up
```

## Development

```bash
python ./tools/checks.py              # Black + Flake8 + MyPy + Pyright
python ./tools/tests.py --short       # unit tests
python ./tools/tests.py --short --e2e # + E2E (requires Docker)
glab                                  # GitLab CLI (or: gh for GitHub)
```

See [docs/development.md](docs/development.md) for the full development guide.

## Post-Clone Checklist

Review and customize these files for your project:

- [ ] `CLAUDE.md` — Fill in Project Intention, Audience, Scope boundary
- [ ] `pyproject.toml` — Add dependencies; uncomment `[project.scripts]` if building a CLI
- [ ] `setup.cfg` — Add per-file-ignores for your modules as needed; uncomment Pydantic mypy plugin if using Pydantic
- [ ] `.env.example` — Define your project's secrets
- [ ] `docker/Dockerfile` — Uncomment your entrypoint pattern (CLI / service / one-shot)
- [ ] `docker/compose.yaml` — Uncomment volume mounts and command as needed
- [ ] `.vscode/launch.json` — Uncomment/add debug configurations
- [ ] `data/config/` — Add config templates if applicable (or remove if unused)
- [ ] `tools/setup_bare_metal.sh` — Uncomment `.env` templating if using secrets
- [ ] `requirements/constraints.txt` — Pin versions for your runtime dependencies

## Python Version

To change the Python version, update the base image tags in:
- `.devcontainer/Dockerfile` — `FROM mcr.microsoft.com/devcontainers/python:X.Y-bookworm`
- `docker/Dockerfile` — `FROM python:X.Y-slim`
- `pyproject.toml` — `requires-python = ">=X.Y"`
