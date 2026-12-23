# Contributing

Thanks for helping improve langchain-noderings.

## Development

```sh
uv sync
make check   # ruff check, ruff format --check, mypy --strict, the unit tests with coverage, examples compile
make fmt     # apply Ruff's fixes and formatting
```

`make check` is what CI runs. `make hooks` turns on a pre-push hook that runs `make lint`.

The unit tests need no token and no network: a fake API sits behind `httpx.MockTransport`. Coverage must stay at
85 % or more. LangChain's standard tests (`langchain-tests`) and the agent example test need Python 3.11+; on
3.10 they are skipped.

Rules for tools:

- Call the [`noderings`](https://github.com/noderings/noderings-python) SDK, never the HTTP API directly when the
  SDK has the method, and do not offer anything the API cannot do.
- Write the logic once as `async def _invoke(api, args)`; the base class runs it on the sync and async clients.
- Every tool that changes something has a required `confirm` argument, honours `dry_run` and `vm_tag_scope`, and
  makes no write request before its checks pass. Test that with "no request was made" assertions.
- Output is compact JSON with stable keys. Never include tokens, public key bodies or console URLs.
- Do not describe products that are not orderable on NodeRings today.

### Live tests

```sh
NODERINGS_TOKEN=... uv run pytest -m live -s
```

They read every read tool and create and delete a throwaway SSH key and DNS zone. With
`NODERINGS_TEST_BILLED=1`, `NODERINGS_TEST_PLAN_ID` and `NODERINGS_TEST_REGION_ID` they also create, snapshot,
stop and delete a virtual machine, which is billed for the minutes it exists. Without `NODERINGS_TOKEN` they are
skipped. In GitHub Actions, `.github/workflows/live.yml` runs them nightly and on demand (tick *billed* for the VM
test).

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/). release-please reads them to pick the next
version and write `CHANGELOG.md`:

| Prefix | Changelog section | Version bump (before 1.0) |
|---|---|---|
| `feat:` | Features | minor |
| `fix:` | Bug Fixes | patch |
| `perf:` | Performance | patch |
| `docs:` | Documentation | patch |
| `deps:` | Dependencies | patch |
| `ci:`, `build:`, `chore:`, `test:`, `refactor:` | hidden | none |
| `feat!:` or a `BREAKING CHANGE:` footer | Breaking changes | minor before 1.0, major after |

## CI

`.github/workflows/ci.yml` runs on GitHub-hosted runners only. Its jobs are the required checks on `main`:

- `Test (Python 3.10)` … `Test (Python 3.14)`
- `Lint and types`
- `Package`
- `Examples compile`

`codeql.yml` and `scorecard.yml` run once the repository is public. Dependabot updates `uv.lock` and the pinned
actions weekly.

## Releasing

1. Merge pull requests into `main`. release-please (`.github/workflows/release-please.yml`, using the
   organization's release bot GitHub App) keeps a pull request named `chore: release X.Y.Z` up to date. It bumps the
   version in `src/langchain_noderings/_version.py` (hatch reads it from there) and writes `CHANGELOG.md`.
2. Merge that pull request when you want to release. release-please pushes the tag `vX.Y.Z` and creates a draft
   GitHub release.
3. The tag starts `.github/workflows/release.yml`, which:
   - builds the sdist and wheel, runs `twine check --strict`, checks the built version equals the tag, and
     attests their build provenance
   - publishes them to PyPI with trusted publishing (no token) from the `pypi` environment
   - uploads them to the GitHub release and publishes it

Do not create tags or releases by hand. If a release ran before PyPI was ready, open Actions → Release → *Run
workflow*, pick the tag under *Use workflow from*, and run it again. Files already on PyPI are skipped.

### One-time setup

| Where | What |
|---|---|
| GitHub → Settings → Rules → Rulesets | Branch ruleset on `main`: require a pull request, require the CI checks above, block force pushes; admins bypass. Tag ruleset `v*`: restrict creation, update and deletion; admins and the release bot app bypass. |
| GitHub → Settings → Environments | Environment `pypi` with deployment tag rule `v*`. |
| GitHub → Settings → Secrets and variables → Actions | Variable `RELEASE_BOT_APP_ID`, secret `RELEASE_BOT_PRIVATE_KEY` (release bot app). Secret `NODERINGS_TOKEN` (live tests). Optional variables `NODERINGS_TEST_PLAN_ID`, `NODERINGS_TEST_REGION_ID` (billed live test). |
| pypi.org, account `noderings` → *Your account* → *Publishing* → *Add a new pending publisher* (GitHub) | PyPI project name `langchain-noderings`, owner `noderings`, repository `langchain-noderings`, workflow name `release.yml`, environment name `pypi`. |
| GitHub → Settings → Secrets and variables → Actions → Variables | `PYPI_TRUSTED_PUBLISHING` = `true` once the pending publisher exists (until then the PyPI step is skipped with a warning). |
| GitHub → About | Description, homepage `https://noderings.com`, topics `langchain`, `langgraph`, `ai-agents`, `llm-tools`, `noderings`, `vps`, `python`. |

A pending publisher turns into a normal trusted publisher with the first upload, which also creates the project
on PyPI. There is no `PYPI_TOKEN` secret and there should never be one.

## Security

Report security problems privately as described in [SECURITY.md](SECURITY.md).
