# Local gate. `make check` runs what CI enforces: Ruff, mypy --strict, the unit tests with
# the coverage floor, and a compile of the examples. Tools come from uv.lock
# (`uv sync --locked` runs on first use).
RUN ?= uv run --locked

.PHONY: check lint fmt test examples hooks

check: lint test examples ## everything CI checks; changes no tracked files

lint: ## Ruff rules, Ruff formatting and mypy --strict on src and examples
	$(RUN) ruff check .
	$(RUN) ruff format --check .
	$(RUN) mypy --strict

fmt: ## apply Ruff's safe fixes and reformat
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

test: ## unit tests, no network and no token; coverage must stay at 85 % or more
	$(RUN) pytest tests/unit_tests --disable-socket --allow-unix-socket --cov --cov-report=term -q

examples: ## the examples must compile
	$(RUN) python -m py_compile examples/*.py

hooks: ## run the lint before every git push
	git config core.hooksPath .githooks
