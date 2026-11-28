.PHONY: install lint format test smoke run

install: ; pip install -e ".[dev]"
lint:    ; ruff check . && ruff format --check . && mypy src
format:  ; ruff format . && ruff check --fix .
test:    ; pytest tests/unit -q
smoke:   ; pytest tests/smoke -q
run:     ; python -m review_agent
