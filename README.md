# Clonet

**An open-source outreach agent for business developers, where a person approves every send.**

![Import a backlog, review the drafted email, approve it](docs/screenshots/walkthrough.gif)

<sub>Recorded from the local demo (`docker compose up`); every name and address is invented.</sub>

Clonet works on top of a sales backlog you already have (a CSV, a CRM export). It verifies and researches each lead, decides who to contact next, drafts the email, and then **waits for a person to approve it**. When a lead replies, Clonet reads the reply, pauses or stops the lead when the answer is "no", and turns real conversations into projects your team can work together.

It is **not a CRM**, and the approval step is not a trial phase that gets switched off later. It is the core design rule of the product.

> **Status:** pre-release, built for a first pilot. Expect rough edges. [ROADMAP.md](ROADMAP.md) lists what is known to be missing.

**Legend:** HITL = human-in-the-loop (a person approves before anything happens). ICP = ideal customer profile. CRM = customer relationship management tool (HubSpot, Salesforce). OAuth = the "Log in with X" permission flow. SSE = server-sent events (the one-way stream the chat uses). MX = a domain's mail-server DNS record. LLM = large language model. RLS = Postgres row-level security.

---

## Contents

1. [What it does](#what-it-does)
2. [How it works](#how-it-works)
3. [Screenshots](#screenshots)
4. [Try it in one command (no accounts)](#try-it-in-one-command-no-accounts)
5. [Run it with your own accounts](#run-it-with-your-own-accounts)
6. [Configuration](#configuration)
7. [Repository layout](#repository-layout)
8. [Tests and CI](#tests-and-ci)
9. [Documentation, contributing, license](#documentation-contributing-license)

---

## What it does

| You have | Clonet does | You decide |
|---|---|---|
| A backlog too big to work by hand | Imports it, checks every email, removes duplicates and dead domains | Which list to import |
| Leads with thin data (name, company, email) | Researches each one on the web and ranks who to contact next | Nothing; this runs on its own |
| No time to write cold emails | Drafts a personal email and blocks unfinished text (leftover placeholders) | **Approve, edit or cancel every email** |
| Replies scattered in your inbox | Reads replies, classifies them, drafts answers, pauses leads that said "no" | Whether a "no" means stop or keep going |
| Deals spread across Gmail, Slack and the CRM | Gathers each project's context into one shared memory for the team | **Approve every write to Gmail, Calendar, the CRM, Slack or Notion** |

## How it works

### Architecture

```text
┌──────────────────────┐   HTTPS + SSE    ┌─────────────────────────────────────────────┐
│ sales-frontend       │ ───────────────▶ │ webserver (FastAPI, Python)                 │
│ Next.js app (UI)     │                  │                                             │
│ backlog, inbox,      │ ◀─────────────── │  routers/       HTTP endpoints              │
│ projects, chat       │  approval cards, │  agents/        the LLM assistant           │
└──────────┬───────────┘  live progress   │  services/      lead pipeline + safety gates│
           │ login                        │  integrations/  Gmail, Calendar, Drive,     │
           ▼                              │                 HubSpot, Salesforce, Slack, │
┌──────────────────────┐   JWT check      │                 Notion, Stripe              │
│ Supabase Auth        │ ◀─────────────── │  main.py        background jobs (timers)    │
└──────────────────────┘                  └──────┬──────────────────┬───────────────────┘
                                                 │                  │
                                                 ▼                  ▼
                                  ┌──────────────────────┐  ┌──────────────────────────┐
                                  │ Postgres (Supabase)  │  │ OpenRouter (LLM), Tavily │
                                  │ leads, projects,     │  │ (web research), optional │
                                  │ audit log, encrypted │  │ ZeroBounce, ElevenLabs   │
                                  │ OAuth tokens         │  └──────────────────────────┘
                                  └──────────────────────┘
```

- **One backend, one app.** The browser talks only to the API. The API talks to the database, the LLM and the tools you connect.
- **Login** is Supabase Auth. The API checks every request's token against Supabase's public keys.
- **Access control lives in the API code** (`webserver/database/access.py`). The API connects to Postgres as an admin user that bypasses RLS, so the database policies are only a second layer.
- **OAuth tokens are encrypted** before they are stored (`CREDENTIALS_ENCRYPTION_KEY`).

### The lead lifecycle

```text
 import CSV ──▶ verify ──▶ enrich ──▶ prioritize ──▶ draft ──▶ ✋ PERSON APPROVES ──▶ send
                  │                                     │                              │
                  ▼                                     ▼                              ▼
            invalid_email                       draft lint blocks                reply sync (every 15 min)
         (bad format, dead or               unfinished text before                     │
          disposable domain)                  it can be approved                       ▼
                                                                         classify the reply's intent
                                                                                       │
     ┌──────────────────┬───────────────────────┬──────────────────────┬──────────────┴──────┐
     ▼                  ▼                       ▼                      ▼                     ▼
 interested /       unclear              declined ("no")      opt-out ("remove me")    out of office
 meeting time       → becomes a          → paused: "Needs     → do not contact,        → back to previous
 → reply drafted,   project              your decision"       immediately and          status; follow-ups
 becomes a project                       in the Inbox         permanently              resume
```

| Step | What happens | Code (`webserver/services/`) |
|---|---|---|
| Import | Reads a CSV. A lead needs only a name, a company and an email. Duplicates are counted and skipped. | `lead_import.py` |
| Verify | Checks the email format, then the domain's mail server (MX). Optional paid check with ZeroBounce. | `lead_verification.py` |
| Enrich | Web research on the person and company (Tavily). | `lead_enrichment.py` |
| Prioritize | Ranks who to contact next. **Today a placeholder:** oldest untouched lead plus basic ICP fit. | `lead_prioritization.py` |
| Draft | Writes a personal email; `draft_lint` blocks unfinished text. | `lead_drafting.py`, `draft_lint.py` |
| Approve | The draft waits as an approval card. Nothing goes out until a person clicks **Confirm**. | `crm_proposals.py` |
| Send | Last checks right before sending: daily cap per user, blocked statuses. | `send_guard.py` |
| Reply sync | Reads replies in the Gmail thread and classifies them (rules in the diagram above). | `lead_reply_sync.py`, `lead_reply_intent.py` |
| Follow-up | Drafts follow-ups after a quiet period. **Only drafts:** they wait for approval like any email. | `lead_followups.py` |

Lead statuses: `new`, `ready`, `drafted`, `pending_approval`, `sent`, `replied`, `bounced`, `awaiting_decision` (needs your decision), `converted` (became a project), `closed`, `invalid_email`, `do_not_contact`.

### The approval gate

Every action that changes something outside Clonet goes through the same path. That covers sending an email, creating a calendar event, updating a CRM record, posting to Slack, editing Notion, and sharing email summaries with your team.

```text
assistant or pipeline   ──▶  proposal saved            ──▶  approval card in the UI  ──▶  person confirms
wants to act                 (crm_audit_log, "pending")      (edit / confirm / cancel)          │
                                                                                                ▼
                                                            send guard + executor run the real action,
                                                            result saved to the audit row
```

This is enforced in code, not only in the assistant's instructions:

- The assistant never receives an integration's write tools; it only gets *proposal* tools. `webserver/tests/test_agent_has_no_direct_writes.py` fails the build if a write tool ever reaches it.
- Confirming is scoped to the person who owns the proposal.
- The send guard re-checks the daily cap and the lead's status at confirm time.

### The assistant

A chat assistant (`webserver/agents/orchestrator.py`) built with LangChain `deepagents`, using any model on OpenRouter (default `anthropic/claude-haiku-4.5`).

| It can | It cannot |
|---|---|
| Read HubSpot, Salesforce, Gmail, Calendar, Drive, Slack, Notion and Stripe | Write to any of them without an approval card |
| Search your backlog, open a lead, list pending approvals, list your projects and your team's | See another user's or team's data |
| Research a company or person on the web | Follow instructions hidden in emails, CRM fields or notes (they are wrapped as untrusted data) |
| Propose emails, meetings, CRM updates, Slack posts and Notion edits | Create or modify Drive files, or write to Stripe (no such tools exist) |
| Ask you to connect a tool when it finds one disconnected | Contact anyone on LinkedIn (deliberately not built) |

Simple reads run directly. Writes and multi-step tasks go to three sub-agents: `crm-agent`, `email-calendar-agent` and `workspace-agent`. The chat streams progress live over SSE.

### Background jobs

They run inside the API process on timers. Each job takes a Postgres advisory lock, so with several API copies only one runs at a time.

| Job | Every | Does |
|---|---|---|
| Reply sync | 15 min | Reads replies to sent emails and applies the reply rules |
| Follow-ups | 60 min | Drafts follow-ups for quiet leads (drafts only) |
| Stale projects | 60 min | Sends you a Slack message about projects nobody has touched |
| Closed deals | 60 min | Sends you a Slack message when the CRM marks a project's deal won or lost |

### Teams and projects

A lead that replies with real interest becomes a **project** (a deal). Projects have an owner and collaborators, their own chats, and a shared memory pulled from the connected CRM, Gmail and Slack. Teams share projects through invite links. Org admins can **read** every project in their org but cannot change other people's.

## Screenshots

All data shown is invented (`example.com` addresses). You can run this exact view yourself with the [local demo](demo/README.md).

**Backlog:** every lead and where it is in the pipeline.
![Backlog](docs/screenshots/03-backlog.png)

**Lead detail:** research, draft, and the approval gate (the yellow card). Nothing is sent until a person clicks **Confirm**.
![Lead detail with approval card](docs/screenshots/04-lead-draft-approval.png)

**Inbox:** everything that needs a decision, including replies that read like a "no".
![Inbox](docs/screenshots/05-inbox.png)

**Projects:** leads that became real conversations, with shared chats and memory.
![Projects](docs/screenshots/06-projects.png)
![Project detail](docs/screenshots/06b-project-detail.png)

**Chat assistant:** answers from your backlog and connected tools; writes go through the same approval card.
![Chat](docs/screenshots/02-chat.png)

**Connections and Team**
![Connections](docs/screenshots/07-connections.png)
![Team](docs/screenshots/08-team.png)

**Sign-in**
![Sign in](docs/screenshots/01-login.png)

## Try it in one command (no accounts)

```bash
git clone https://github.com/darkblackv64/clonet.git && cd clonet
docker compose up --build    # first run builds the images: a few minutes
# open http://localhost:3100 and sign in with demo@example.com / demo-password
docker compose down -v       # stop and delete the demo data
```

Only needs Docker. It runs the real API and app on **fake data**, with a stand-in for the login service, all bound to localhost. Chat, Enrich and Draft call an LLM: put `OPENROUTER_API_KEY=...` in a `.env` file next to `docker-compose.yml` to try them, or they show an auth error. Details: [demo/README.md](demo/README.md).

Prefer no Docker images? `demo/run_demo.sh start` runs the same demo from source (needs Docker for Postgres, uv, Node 22+ and pnpm).

## Run it with your own accounts

**Prerequisites:** [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you), Node 22+, [pnpm](https://pnpm.io), a free [Supabase](https://supabase.com) project, and an [OpenRouter](https://openrouter.ai) API key.

```bash
git clone https://github.com/darkblackv64/clonet.git && cd clonet

# 1. Configure: fill webserver/.env and sales-frontend/apps/web/.env.local (see "Configuration" below)

# 2. Database: apply every file in webserver/migrations/ in numeric order (Supabase SQL editor or psql)

# 3. Backend → http://localhost:8000 (API docs at /docs, health check at /api/v1/health; it does not test the database)
cd webserver && uv sync && uv run uvicorn main:app --reload --port 8000

# 4. App → http://localhost:3000
cd ../sales-frontend/apps/web && pnpm install && pnpm dev

# 5. First user: open http://localhost:3000/signup and create an account
#    (Supabase emails a confirmation link unless "Confirm email" is off).
```

Anyone who can reach your Supabase project can create an account, with or without the sign-up page. To make an instance private, turn sign-ups off in Supabase; see [SETUP.md](SETUP.md#sign-up-and-password-reset).

To run it in production, see [docs/16-self-hosting.md](docs/16-self-hosting.md).

## Configuration

**[SETUP.md](SETUP.md) is the complete guide to every variable:** what it does, whether it's required, where to get it, and how to check it works. It's written so an AI coding agent can walk you through it. In Claude Code, say *"Read SETUP.md and help me configure Clonet"*.

The minimum to boot:

| File | Variable | Where it comes from |
|---|---|---|
| `webserver/.env` | `DATABASE_URL` | Supabase → Connect → Session pooler (port 5432), with the `postgresql+asyncpg://` prefix |
| `webserver/.env` | `SUPABASE_URL` | Supabase → Project Settings → API → Project URL |
| `webserver/.env` | `OPENROUTER_API_KEY` | openrouter.ai → Keys |
| `webserver/.env` | `CREDENTIALS_ENCRYPTION_KEY` | Generate locally (command in SETUP.md). Not needed to boot, but set it before anyone connects an account. |
| `sales-frontend/apps/web/.env.local` | `NEXT_PUBLIC_API_URL` | `http://localhost:8000` locally |
| `sales-frontend/apps/web/.env.local` | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase → Project Settings → API |

Every integration (Google, HubSpot, Salesforce, Slack, Notion, Stripe) is optional and shows as "Not connected" until configured.

## Repository layout

| Folder | What it is | Stack |
|---|---|---|
| [`webserver/`](webserver/) | API, assistant, integrations, lead pipeline, background jobs | Python 3.12, FastAPI, LangChain, Postgres |
| [`sales-frontend/apps/web/`](sales-frontend/apps/web/) | The app UI | Next.js 16, React 19, TypeScript, pnpm |
| [`demo/`](demo/) | No-accounts local demo with fake data | Docker, shell |
| [`docs/`](docs/) | Product, research and developer docs | Markdown |
| [`clonet-landing/`](clonet-landing/) | Marketing site (separate from the product) | Next.js 14, Tailwind |

## Tests and CI

```bash
cd webserver && uv sync --extra dev && uv run pytest -q           # database tests skip without TEST_DATABASE_URL
cd sales-frontend/apps/web && pnpm test && pnpm lint && pnpm exec tsc --noEmit
```

CI runs on every pull request ([.github/workflows](.github/workflows)). It runs the backend suite against a real Postgres and fails if any database test is skipped. It also runs the frontend and landing-page checks and a gitleaks secret scan. Database tests need a **throwaway** Postgres: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation, contributing, license

| Read | For |
|---|---|
| [SETUP.md](SETUP.md) | Every configuration variable, step by step |
| [AGENTS.md](AGENTS.md) | AI coding agents: how it fits together and what must never change |
| [docs/15-developer-usage-knowledge.md](docs/15-developer-usage-knowledge.md) | Working on the code: integrations, chat protocol, debugging |
| [docs/16-self-hosting.md](docs/16-self-hosting.md) | Running your own instance in production |
| [docs/14](docs/14-draft-quality-blind-test.md) and [docs/17](docs/17-first-outreach-run.md) | Proving it works: the draft-quality blind test, and a first real outreach run |
| [docs/00-overview.md](docs/00-overview.md) | Product and research docs index |
| [ROADMAP.md](ROADMAP.md) | Known gaps and open work (good first issues marked) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Setup, conventions, PR checklist |
| [SECURITY.md](SECURITY.md) | Reporting a vulnerability (please don't open a public issue) |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Community rules |
| [LICENSE](LICENSE) | MIT |
