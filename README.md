# review-agent

An AI code review agent built on the Claude Agent SDK. It reviews GitHub pull requests,
inspects related code, and flags bugs with evidence. Later it will also onboard repos by
opening a PR with a verified `ci.yml`.

The full design is in the project's `ARCHITECTURE.md`: Azure Container Apps runs the app,
and GitHub Actions runs all untrusted code.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
make install
cp .env.example .env        # fill local values
make run                    # python -m review_agent
python -m review_agent --pr owner/repo#123
```

## Commands

| Command | What it does |
|---|---|
| `make install` | Install the package plus dev tools (pytest, ruff, mypy) |
| `make lint` | Ruff lint, Ruff format check, and mypy |
| `make format` | Auto-format and auto-fix |
| `make test` | Unit tests |
| `make smoke` | Start-up check |
| `make run` | Run the CLI |

CI runs lint, smoke, and unit tests on every push and PR.
