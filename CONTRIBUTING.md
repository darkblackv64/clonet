# Contributing to Clonett

Thanks for helping. This file is the short path from clone to merged pull request (PR). Deeper backend and frontend notes live in [docs/15-developer-usage-knowledge.md](docs/15-developer-usage-knowledge.md).

## Ground rules

1. **Never weaken the approval gate.** No code path may send an email or write to an external tool without human approval. New writes go through `webserver/services/crm_proposals.py` (audit row, approval card, executor). PRs that bypass this will not be merged.
2. **No secrets, no real personal data.** Use `example.com` / `acme.com` addresses in tests, docs and fixtures. Never commit `.env` files. CI scans the full history for leaked secrets.
3. **Agent tools return strings, never raise.** The chat relies on the exact phrase `<Provider> not connected` to open the reconnect popup. See section 6 of doc 15.
4. **Fix at the layer that owns the behavior** (for example token refresh in `auth.py`), not in every caller.
5. **A bug fix ships with a regression test.** Most test files open with a docstring explaining the bug they pin; follow that.

## Setup

Follow the [Quick start in the README](README.md#quick-start-local). Config templates: `webserver/.env.example`, `sales-frontend/apps/web/.env.example`, `clonet-landing/.env.example`.

## Checks to run before opening a PR

```bash
# backend (from webserver/)
uv run ruff check . --isolated --select F,E9 --exclude .venv   # what CI enforces
uv run pytest -q

# app (from sales-frontend/apps/web/)
pnpm lint && pnpm exec tsc --noEmit && pnpm test

# landing (from clonet-landing/)
npm run lint && npx tsc --noEmit
```

### Running the database tests

About a third of the backend tests need Postgres. They check who can see whose data, so do not skip them for changes touching `database/`, `migrations/`, `routers/` or `services/`. Use a disposable container, never a real database (`setup_test_db.sh` drops the `public` schema and refuses non-local URLs):

```bash
docker run -d --name clonet-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=clonet_test \
    -p 54329:5432 postgres:16-alpine
# no local psql? wrap it:  PSQL_CMD="docker exec -i clonet-test-pg psql"
scripts/setup_test_db.sh postgresql://postgres:test@localhost:54329/clonet_test
TEST_DATABASE_URL=postgresql+asyncpg://postgres:test@localhost:54329/clonet_test uv run pytest -q
```

## Conventions

- **Python:** single quotes, type hints, short docstrings that explain *why*. Comments record past bugs; say what broke.
- **TypeScript:** match neighboring components (Tailwind with CSS variables, `lucide-react` icons) before introducing new patterns.
- **Migrations:** add the next numbered file in `webserver/migrations/`. Never edit an applied migration. New tables need row-level-security policies as a second layer (see `008_row_level_security_policies.sql`), **and** every query must filter by the caller's user/org in code: the API connects as `postgres`, which bypasses those policies.
- **Commits:** imperative mood, say what and why (`Block send when draft has placeholders`, not `fixes`).
- **Personal data:** keep it out of logs, tests and docs.

## Opening a PR

- One concern per PR. Describe the user-visible effect and how you tested it.
- Fill in the PR template checklist.
- Pick something from [ROADMAP.md](ROADMAP.md) or an issue labeled `good first issue`. For anything larger than a bug fix, open an issue first so we can agree on the approach.

By contributing you agree your work is released under the [MIT license](LICENSE).
