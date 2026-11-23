# Clonett

A proactive outreach agent for business developers. Clonett sits on top of a sales backlog you already have (a CSV, a CRM export), decides who to contact next, researches them, drafts the email, and **waits for a human to approve every send**. It is not a CRM.

> **Status:** pre-release, built for a first pilot. Expect rough edges. See [ROADMAP.md](ROADMAP.md) for what is known to be missing.

**Legend:** ICP = ideal customer profile. SSE = server-sent events (one-way stream the chat uses). OAuth = the "Log in with X" permission flow. CRM = customer relationship management tool (HubSpot, Salesforce). MX = a domain's mail-server record.

## How it works

```text
import CSV → verify email → enrich → prioritize → draft → HUMAN APPROVES → send → sync replies → follow-up drafts
```

- **Approval is permanent, not a trial phase.** Nothing is sent, and no CRM write happens, without a person clicking approve.
- **Built for thin data.** A lead needs only a name, a company and an email.
- **Safety limits in code:** daily send cap per user, follow-up limits, do-not-contact handling, draft lint that blocks unfinished text.
- **Chat assistant** with Gmail, Calendar, Drive, HubSpot, Salesforce, Slack, Notion and Stripe tools. Writes to external tools go through an approval card with an audit row.

Full design: [docs/02-product-architecture.md](docs/02-product-architecture.md).

## Screenshots

All data shown is invented (`example.com` addresses). You can run this exact view yourself, with no accounts or API keys, using the [local demo](demo/README.md).

**1. Backlog: every lead and where it is in the pipeline.** Import a CSV, verify the emails, rank who to contact next. Each row shows one status: *New, Ready, Pending approval, Sent, Needs your decision, Converted to deal, Invalid email, Do not contact*. This is the "backlog too big to work by hand" problem, made scannable.

![Backlog](docs/screenshots/03-backlog.png)

**2. Lead detail: research, draft, and the approval gate.** Clonett researched the lead and drafted the email. The yellow card is the gate: nothing is sent until a person clicks **Confirm** (or edits, or cancels). This is the core design rule of the product.

![Lead detail with approval card](docs/screenshots/04-lead-draft-approval.png)

**3. Inbox: everything that needs a human decision.** Pending sends sit here, and so do replies that read like a "no". Clonett pauses those leads instead of guessing: *Stop contacting* blocks them for good, *Keep going* turns them into a project.

![Inbox](docs/screenshots/05-inbox.png)

**4. Projects: leads that became real conversations.** A lead that replies positively becomes a project (a deal). Each project has its own chats, a shared team, and "memory" pulled from the connected CRM, Gmail and Slack.

![Projects](docs/screenshots/06-projects.png)
![Project detail](docs/screenshots/06b-project-detail.png)

**5. Chat assistant.** Ask "who should I contact this week?" and it answers from your backlog. In the chat it can read your CRM, email, calendar and Slack. Anything that writes to those tools goes through the same approval card.

![Chat](docs/screenshots/02-chat.png)

**6. Connections and Team.** Each integration is optional and shows *Not connected* until you add it. Teams share projects through invite links; admins see every project and who owns it.

![Connections](docs/screenshots/07-connections.png)
![Team](docs/screenshots/08-team.png)

**7. Sign-in and marketing site.** The app has a password sign-in (no self-serve sign-up yet, see [ROADMAP.md](ROADMAP.md)). The landing page is a separate Next.js site in `clonet-landing/`.

![Sign in](docs/screenshots/01-login.png)
![Landing page](docs/screenshots/09-landing.png)

## Repository layout

| Folder | What it is | Stack |
|---|---|---|
| [`webserver/`](webserver/) | API, agent, integrations, lead pipeline | Python 3.11+, FastAPI, LangChain, Postgres |
| [`sales-frontend/apps/web/`](sales-frontend/apps/web/) | The app UI | Next.js 16, React 19, TypeScript, pnpm |
| [`clonet-landing/`](clonet-landing/) | Marketing site | Next.js 14, Tailwind |
| [`docs/`](docs/) | Product, research and developer docs | Markdown |

This is a single monorepo. Auth and storage use [Supabase](https://supabase.com) (Postgres). Who-can-see-what is enforced in the API code; the database policies are a second layer. LLM calls go through [OpenRouter](https://openrouter.ai).

## Try it without any accounts

```bash
demo/run_demo.sh start      # fake data, local Postgres, no API keys; then open http://localhost:3100
```

Details and limits: [demo/README.md](demo/README.md).

## Quick start (local, with your own accounts)

Prerequisites: [uv](https://docs.astral.sh/uv/), Node 20+, [pnpm](https://pnpm.io), a Supabase project (or any Postgres 15+ with the `auth` schema stand-ins from `webserver/scripts/setup_test_db.sh`), and an OpenRouter API key.

```bash
git clone https://github.com/darkblackv64/clonett.git && cd clonett

# 1. Backend  → http://localhost:8000  (interactive API docs at /docs)
cd webserver
cp .env.example .env          # fill in DATABASE_URL, SUPABASE_URL, OPENROUTER_API_KEY at minimum
# apply webserver/migrations/*.sql in order to your database (see docs/16-self-hosting.md)
uv sync && uv run uvicorn main:app --reload --port 8000

# 2. App      → http://localhost:3000
cd ../sales-frontend/apps/web
cp .env.example .env.local    # API URL + Supabase URL and anon key
pnpm install && pnpm dev

# Sign in: the app has a login page but NO sign-up page. Create your user in the Supabase
# dashboard (Authentication → Users → Add user, email + password, tick "Auto confirm"), then log in.

# 3. Landing page (optional) → http://localhost:4000
cd ../../../clonet-landing
cp .env.example .env && npm install && npm run dev
```

Every third-party integration (Google, HubSpot, Slack, …) is optional. Without keys it shows as "not connected".

## Tests

```bash
cd webserver && uv sync --extra dev && uv run pytest -q        # ~590 unit tests; ~150 DB tests skip without Postgres
cd sales-frontend/apps/web && pnpm test && pnpm lint
```

Database tests need a **throwaway** Postgres. See [CONTRIBUTING.md](CONTRIBUTING.md#running-the-database-tests). CI runs everything on each pull request ([.github/workflows](.github/workflows)).

## Documentation

Start at [docs/00-overview.md](docs/00-overview.md). For working on the code, read [docs/15-developer-usage-knowledge.md](docs/15-developer-usage-knowledge.md) first; for running your own instance, [docs/16-self-hosting.md](docs/16-self-hosting.md).

## Contributing, security, license

- [CONTRIBUTING.md](CONTRIBUTING.md): setup, conventions, PR checklist
- [SECURITY.md](SECURITY.md): how to report a vulnerability (please do not open a public issue)
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- [ROADMAP.md](ROADMAP.md): known gaps and open work
- [LICENSE](LICENSE): MIT
