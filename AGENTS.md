# langchain-noderings

LangChain tools and a toolkit for the NodeRings API, built on the `noderings` Python SDK.

## Commands

- Full check (Ruff, mypy --strict, unit tests with coverage, examples compile): `make check`
- Lint and types only: `make lint` (`ruff check .`, `ruff format --check .`, `mypy --strict`)
- Lint one file: `uv run ruff check src/langchain_noderings/toolkit.py`
- Fix and format: `make fmt`
- Unit tests: `make test`; one test: `uv run pytest tests/unit_tests/test_safety.py -k dry_run`
- `make hooks` turns on the pre-push hook that runs `make lint`.

CI (`.github/workflows/ci.yml`) runs the same targets. Tool versions come from `uv.lock`
(Ruff is pinned to 0.17.6 in `pyproject.toml`). Nothing here is generated code.
`tests/integration_tests` call the real API (`pytest -m live`, needs `NODERINGS_TOKEN`, can
create billed resources): never run them unasked.

## Conventions

- Ruff: line length 120, rules E, F, W, I, B, UP, SIM, RUF. mypy runs in strict mode on
  `src/langchain_noderings` and `examples`; every function is fully annotated.
- Python 3.10 is the oldest supported version; LangChain's standard tests need 3.11+.
- The unit tests use a fake API behind `httpx.MockTransport` and run with sockets disabled.
  Coverage must stay at 85 % or more.
- Call the `noderings` SDK, never the HTTP API directly when the SDK has the method.
- Write tool logic once as `async def _invoke(api, args)`; the base class runs it sync and async.
- Every tool that changes something has a required `confirm` argument, honours `dry_run` and
  `vm_tag_scope`, and makes no write request before its checks pass; test that.
- Tool output is compact JSON with stable keys: never tokens, public key bodies or console URLs.
- Conventional Commits; `CHANGELOG.md` is written by release-please, do not edit it.

## Rules

- Never silence a check (nolint, eslint-disable, noqa, type: ignore, `as any`, rubocop:disable)
  to get green. Fix the cause. A suppression needs the specific rule name and a reason.
- Unused `# noqa` comments fail the lint (RUF100); unused `# type: ignore` comments fail mypy.
