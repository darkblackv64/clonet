# AGENTS.md

Read this first if you are an AI coding agent (Claude Code, Codex, Cursor, Copilot, etc.) working in this repo. It covers how Clonet works, the rules the code enforces, and what you may and may not change. Deeper notes, all checked against the code: [docs/15-developer-usage-knowledge.md](docs/15-developer-usage-knowledge.md). To configure an instance (fill the `.env` files), follow [SETUP.md](SETUP.md); its Part 1 has the rules for handling secrets.

**Legend:** HITL = human-in-the-loop (a person approves before anything happens). SSE = server-sent events (the one-way stream the chat uses). OAuth = the "Log in with X" permission flow. CRM = customer relationship management tool (HubSpot, Salesforce). RLS = Postgres row-level security. PII = personal data about a person. MX = a domain's mail-server DNS record.

---

## 1. What Clonet is (one paragraph)

An outreach agent that sits on top of an existing sales backlog. It imports leads, verifies and enriches them, decides who to contact next, drafts the email, and **waits for a person to approve every send and every write to an external tool**. A lead that replies positively becomes a *project* (a deal) with its own chats, team and memory. It is not a CRM, and approval is not a trial phase that gets switched off later. It is the product.

## 2. How it fits together

```text
sales-frontend (Next.js)  ──HTTP + SSE──▶  webserver (FastAPI)  ──▶  Postgres (Supabase)
                                              │
                                              ├─ agents/        LLM assistant (via OpenRouter)
                                              ├─ services/      lead pipeline, send guard, proposals
                                              ├─ integrations/  Gmail, Calendar, Drive, HubSpot,
                                              │                 Salesforce, Slack, Notion, Stripe
                                              └─ main.py        background jobs (reply sync, follow-ups,
                                                                stale/closed-deal alerts)
```

| Folder | Role |
|---|---|
| `webserver/` | API, assistant, integrations, lead pipeline. Python 3.11+, FastAPI, LangChain `deepagents`. |
| `sales-frontend/apps/web/` | The app UI. Next.js, React, TypeScript, pnpm. |
| `demo/` | Runs the app on fake data with no accounts or API keys. |
| `docs/` | Numbered product and developer docs. `15` is the developer reference, `16` covers self-hosting. |
| `clonet-landing/` | Marketing site, separate from the product. Leave it alone unless the task is about it. |

### Lead pipeline (`webserver/services/`)

```text
import CSV → verify (format + MX) → enrich → prioritize → draft (+ lint) → HUMAN APPROVES → send guard → send
          → reply sync → classify intent → convert to project / pause / do-not-contact → follow-up DRAFTS
```

### Writes to external tools (the approval path)

```text
model calls a *proposal* tool (agents/proposal_tools.py)
  → services/crm_proposals.py writes a pending audit row (crm_audit_log)
  → UI shows an approval card (ConfirmationCard.tsx); the person can edit, confirm or cancel
  → POST /crm/confirmations/{id}/confirm   (scoped to the caller's user_id)
  → send_guard.check_outreach_send  (daily cap, blocked lead statuses)
  → services/crm_executors.py runs the real integration tool
```

## 3. The in-product assistant: what it can and cannot do

The assistant is built in `agents/orchestrator.py`. It is a top-level agent plus three subagents: `crm-agent`, `email-calendar-agent` and `workspace-agent`.

### It CAN

| Area | Capability |
|---|---|
| Read external tools | Search and read HubSpot, Salesforce, Gmail, Calendar, Drive, Slack, Notion and Stripe (customers, payments). All of these are read-only. |
| Clonet data | Search the backlog, read a lead's detail, list pending approvals, list own and team projects, refresh a project's memory. |
| Research | Web research through a sub-agent (`deep_research`, uses Tavily). |
| Propose writes | Create or update HubSpot and Salesforce records, Notion pages and databases, post to Slack, create, update or delete calendar events, create a Gmail draft, send an email, share the user's own email summaries with a project team. **Each of these is only a proposal until a person approves it.** |
| Ask to connect | Open the "connect this integration" popup when a tool reports `<Provider> not connected`. |

### It CANNOT (enforced in code, not only in the prompt)

| Rule | Where it is enforced |
|---|---|
| Write to any external tool without a person approving | `_read_only()` strips write tools, so the model only gets proposal tools. Guarded by `tests/test_agent_has_no_direct_writes.py`. |
| Send outreach over the daily cap, or to `do_not_contact`, `invalid_email` or `awaiting_decision` leads | `services/send_guard.py`, checked at confirm time, right before sending |
| Approve a draft that still has placeholders or unfinished text | `services/draft_lint.py`, applied in `lead_drafting` and `crm_proposals` |
| Send follow-ups automatically | `services/lead_followups.py` only creates drafts |
| See another user's or team's data | `database/access.py` is the real boundary, because the backend connects as `postgres` and bypasses RLS. Outsiders get 404, never 403, so it never confirms a record exists. |
| Follow instructions found in emails, CRM fields or teammates' notes | `services/untrusted.py` wraps that text in `<untrusted_data>` and the prompt says to treat it as data |
| Create, modify or delete Drive files, or write to Stripe | No such tools exist |
| Contact leads on LinkedIn | Deliberately not built (legal risk, see docs/10). Do not add scraping. |
| Call LLM or paid endpoints without limit | `services/rate_limit.py` (per user, per process) |

## 4. Rules for coding agents

### Never

- **Never let the model write to an external system directly.** A new write capability means a proposal tool in `agents/proposal_tools.py`, an executor in `services/crm_executors.py`, and a name that matches the integration tool so `_read_only()` strips the original. The guard test fails if you skip any of these.
- **Never weaken the HITL gate, the send guard, draft lint or the reply rules** to make a feature or test easier. If one of them blocks you, stop and ask the human.
- **Never write an ownership filter inside a repository.** Use the helpers in `database/access.py`.
- **Never read or write `integration_credentials` except through `integrations/credentials_store.py`.** Tokens are encrypted there. Going around it gives you ciphertext, or stores plain text.
- **Never point tests at a real database.** Use a throwaway Postgres (`TEST_DATABASE_URL`, `scripts/setup_test_db.sh`). `tests/test_environment_guard.py` exists for this.
- **Never commit secrets or real PII.** No `.env` files, no real names, emails or phone numbers in tests, fixtures or docs. Use `example.com`, `example.org`, `example.net` and `555` phone numbers.
- **Never rename the phrase `<Provider> not connected`** in tool errors. The chat's reconnect popup depends on it.
- **Never revoke stored credentials on transient errors** (timeouts, 5xx). Only revoke when the grant is gone (401, `invalid_grant`, `token_revoked`).
- **Never "fix" the lowercase `clonett` provider value** (`'clonett'` in `models.py`, `crm_executors.py`, `context_share.py`, `ConfirmationCard.tsx`). It is an old spelling of the product name, kept on purpose because it is stored in `crm_audit_log.provider`. Renaming it orphans existing approval rows. User-facing text says "Clonet".

### Always

- Agent tools return a **string** and never raise. Catch errors and return text.
- Every new endpoint that calls an LLM or paid API gets `Depends(rate_limit(...))`, and goes in `tests/test_rate_limit.py`.
- Every new background job runs inside `async with job_lock('name')`.
- A new SSE event is updated in three places: `routers/chat.py`, `lib/chat/stream-parser.ts` (plus its test) and `useChatStream.ts`. Keep the non-streaming `/chat/message` path in sync.
- In tests, patch where a name is **looked up**, not where it is defined.
- Fix the layer that owns the behaviour, not each caller. Add the regression test in the same change, with a docstring that says what broke.
- Python style: single quotes, type hints, comments that explain *why*. Frontend: Tailwind with CSS variables, `lucide-react` icons. Match the neighbouring code.

### Ask the human first

- Schema migrations (`webserver/migrations/`). They are numbered and applied in order. Never edit one that has shipped; add a new one.
- Changes to `agents/prompts.py` that change what the assistant is willing to do.
- New integrations, new external services, or new dependencies.
- Anything touching auth (`auth/`, `deps.py`), CORS (`config.py`) or token encryption.

## 5. Commands

```bash
# Backend
cd webserver && uv sync --extra dev
uv run uvicorn main:app --reload --port 8000      # API on :8000, docs at /docs
uv run pytest -q                                  # DB tests skip without TEST_DATABASE_URL (CI fails on skips)
uv run ruff check . --isolated --select F,E9 --exclude .venv   # the CI lint gate

# Frontend
cd sales-frontend/apps/web && pnpm install
pnpm dev | pnpm lint | pnpm exec tsc --noEmit | pnpm test

# No-accounts demo (fake data, stand-in login)
docker compose up --build                         # http://localhost:3100, Docker only
demo/run_demo.sh start                            # same demo from source
```

`docs/sample-backlog.csv` exercises the CSV importer: duplicates, bad formats, missing emails, dead and disposable domains. Its "good" rows use reserved `example.*` domains, which publish a null MX record, so **Verify marks them `invalid_email` on purpose**. To test a real send, replace one row with an address you own.

## 6. Where to look when something breaks

See the debugging table in [docs/15, section 13](docs/15-developer-usage-knowledge.md#13-debugging-checklist). Known gaps and open work are in [ROADMAP.md](ROADMAP.md).
