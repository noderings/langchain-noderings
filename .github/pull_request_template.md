#### What this changes

#### Why

#### How it was tested

- [ ] `uv run pytest tests/unit_tests --disable-socket --allow-unix-socket --cov`, `uv run ruff check .` and `uv run mypy` pass
- [ ] Write tools: confirm, dry run and tag scope still make no write request before their checks
- [ ] Live tests (`pytest -m live`), if the change touches requests
