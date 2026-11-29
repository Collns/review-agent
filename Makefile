.PHONY: install lint format test smoke run ruleset

install: ; pip install -e ".[dev]"
lint:    ; ruff check . && ruff format --check . && mypy src
format:  ; ruff format . && ruff check --fix .
test:    ; pytest tests/unit -q
smoke:   ; pytest tests/smoke -q
run:     ; python -m review_agent

# Apply the main-branch ruleset to this repo's GitHub remote (needs `gh auth login` and admin).
ruleset: ; gh api --method POST repos/{owner}/{repo}/rulesets --input .github/rulesets/protect-main.json
