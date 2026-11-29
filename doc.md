# review-agent — Working Doc
_Last updated: 2026-11-28_

## What this is
AI code review agent (Claude Agent SDK + GitHub API). It reviews PRs and flags bugs with evidence, and later onboards repos with a verified `ci.yml`. The full design is in `ARCHITECTURE.md` (claude.ai project); user-facing output is in §5.3.

## Stack & commands
- Stack: Python 3.12, pydantic / pydantic-settings, httpx (async), PyJWT, pytest + respx + anyio, Ruff, mypy (strict). FastAPI, the Claude Agent SDK and the Azure SDKs come later.
- `make install` · `make lint` · `make format` · `make test` · `make smoke` · `make run`

## File map
- `src/review_agent/main.py`: CLI (`python -m review_agent --pr owner/repo#123`), `parse_pr_ref()`
- `src/review_agent/__main__.py`: `python -m` entry
- `src/review_agent/models.py`: ReviewJob, SetupJob, Finding, RepoProfile, CheckRunOutput (`.fitted()` truncates), CheckRunAction, `RERUN_ACTION`
- `src/review_agent/config.py`: Settings from env / `.env` (§11); no secrets
- `src/review_agent/github_client.py`: `GitHubApp` (JWT → installation token → `client_for()`) and `GitHubClient` (reads: pull, diff, files, file contents, check runs; writes: check run create/update, review, summary comment upsert). Includes retries.
- `tests/conftest.py`: anyio backend fixture
- `tests/unit/`: main, models, github_client (respx) · `tests/smoke/`: import + CLI start-up
- `.github/workflows/`: lint.yml, smoke.yml, tests.yml
- `.github/rulesets/protect-main.json`: main-branch ruleset (import in the UI or run `make ruleset`)

## Current status
- ✅ Done: Step 1 (skeleton, CI, config, models). Step 2 (`github_client.py` with App auth, PR reads, check-run/review/summary-comment writes; 39 unit tests). ARCHITECTURE.md §5.3 now describes the user-facing output.
- 🔄 In progress: —
- ⏭️ Next: Step 3. Write `src/review_agent/formatter.py` to turn `list[Finding]` into the three outputs from §5.3: a `CheckRunOutput` (title + findings table + skipped files + SHA/model/duration), a list of `ReviewComment`, and the summary-comment markdown (with "resolved since last push" and a 👍/👎 footer). Pure functions with snapshot-style unit tests. Then `agent.py` and `review/pipeline.py`.

## Decisions
- 2026-11-28: Three workflows (lint/smoke/tests) instead of one `ci.yml`. mypy runs inside `make lint`.
- 2026-11-28: Workflows use `permissions: contents: read` plus `concurrency`, matching our own §8 lint rules.
- 2026-11-28: Secrets are not in `Settings`. They come from Key Vault in Azure (loader added at step 6).
- 2026-11-28: Users see everything inline on the PR: an "AI Review" check run with live progress and a Re-run button, one review with inline comments, and one summary comment edited in place. The web app is future work (§16).
- 2026-11-28: Reviews always use `event=COMMENT`, never REQUEST_CHANGES. Findings make the check `neutral` unless the repo opts in to blocking.
- 2026-11-28: The client is async (httpx), so it plugs into the async Agent SDK tools. 5xx and network errors are retried only for idempotent methods, so creates are never duplicated. 429 and rate-limit 403s are retried for every method, but waits over 60 s raise instead.
- 2026-11-28: Write methods are for the pipeline only and are never exposed as agent tools (§7).
- 2026-11-28: `main` is protected by a JSON ruleset: PR only, squash merges, linear history, and lint/smoke/test required. Approvals are 0 while the project is solo. The AI Review check is not required, because it's advisory.

## Known issues / gotchas
- With the ruleset active, patches can't be pushed straight to main. Apply them on a branch and open a PR.
- Required check names (`lint`, `smoke`, `test`) are the job IDs in the workflows. Renaming a job breaks merging until the ruleset is updated.
- Actions are pinned to tags (`@v4`/`@v5`), not SHAs. That's fine for our own CI, but generated workflows must use SHAs (§8).
- Failing-job log download (`get_check_failures` tool) isn't implemented yet. It needs the Review app's `Actions: read` permission and a redirect to a blob URL; add it in step 3 with the agent tools.
- `get_pr_diff` raises GitHubError 406 on very large PRs. The pipeline should fall back to `list_pr_files` patches.

## Session log (last 5 only)
- 2026-11-28: Added the main-branch ruleset JSON and `make ruleset`.
- 2026-11-28: Step 2 done: github_client.py and check-run models; ARCHITECTURE.md got the user-facing output design.
- 2026-11-28: Project scaffolded (build step 1).
