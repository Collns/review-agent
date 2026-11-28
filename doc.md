# review-agent — Working Doc
_Last updated: 2026-11-28_

## What this is
AI code review agent (Claude Agent SDK + GitHub API). It reviews PRs and flags bugs with evidence, and later onboards repos with a verified `ci.yml`. The full design is in `ARCHITECTURE.md` (claude.ai project).

## Stack & commands
- Stack: Python 3.12, pydantic / pydantic-settings, pytest, Ruff, mypy (strict). FastAPI, Claude Agent SDK and the Azure SDKs get added in later steps.
- `make install` · `make lint` · `make format` · `make test` · `make smoke` · `make run`

## File map
- `src/review_agent/main.py`: CLI (`python -m review_agent --pr owner/repo#123`), `parse_pr_ref()`
- `src/review_agent/__main__.py`: `python -m` entry
- `src/review_agent/models.py`: ReviewJob, SetupJob, Finding, RepoProfile (§6)
- `src/review_agent/config.py`: Settings from env / `.env` (§11); no secrets
- `tests/unit/`: main, models, config · `tests/smoke/`: import + CLI start-up
- `.github/workflows/`: lint.yml, smoke.yml, tests.yml
- `.env.example`: all env vars, documented

## Current status
- ✅ Done: Build step 1 (skeleton, pyproject, CI for lint + smoke + unit, config.py, models.py). Tests pass.
- 🔄 In progress: —
- ⏭️ Next: Build step 2. Write `src/review_agent/github_client.py`: GitHub App JWT auth, minting an installation token, fetching the PR diff, files and check runs. Unit-test it with `respx` against mocked GitHub.

## Decisions
- 2026-11-28: Three workflows (lint/smoke/tests) instead of the single `ci.yml` in §4. They come from the project-setup skill and are equivalent; mypy runs inside `make lint`.
- 2026-11-28: Workflows set `permissions: contents: read` and `concurrency` to match our own §8 lint rules.
- 2026-11-28: Secrets are not in `Settings`. They come from Key Vault in Azure (loader added at step 6).

## Known issues / gotchas
- Actions are pinned to tags (`@v4`/`@v5`), not SHAs. That's fine for our own CI, but generated workflows must use SHAs (§8).

## Session log (last 5 only)
- 2026-11-28: Project scaffolded (build step 1).
