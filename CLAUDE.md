# Instructions for Claude

1. At the start of every session, read `doc.md` before exploring code. Trust its file map; only open files you need. The full design is `ARCHITECTURE.md` in the claude.ai project. Read the relevant section only when a task needs it.
2. Run checks with `make lint`, `make test` and `make smoke`. Don't guess commands. Run `make format` before committing.
3. When I say "wrap up" (or a task is finished), do the wrap-up:
   - `make format`, `make lint`, `make test`, `make smoke`. Fix small failures and log anything unresolved under Known issues.
   - Update `doc.md`: date, status, file map, decisions, known issues, and one session-log line (keep the last 5). Keep it under ~150 lines.
   - Commit with `chore: wrap up — <summary>` (no secrets, no push unless asked).
   - Tell me in 3–4 lines what got done, whether checks pass, and what's next.
4. Don't commit secrets. New env vars go in `.env.example`.
5. Our servers never run repo code. The agent gets only read-only custom tools. Never enable built-in shell or file-write tools for the agent.
