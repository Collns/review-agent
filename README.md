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

## Branch protection

`main` is protected by the ruleset in `.github/rulesets/protect-main.json`:
- changes only through PRs, merged with squash; no direct pushes, force-pushes, or deletion
- the `lint`, `smoke` and `test` checks must pass, on a branch that is up to date with `main`

You can apply it in either of two ways (both need admin access to the repo):
- **GitHub UI:** Settings → Rules → Rulesets → New ruleset → **Import a ruleset**, pick the JSON, then click Create.
- **CLI:** `make ruleset` (uses `gh`; run it inside the repo after `gh auth login`).

Approvals are set to 0 so a solo maintainer can merge. When teammates join, raise
`required_approving_review_count` to 1 and re-import the file (or edit the ruleset in the UI).
