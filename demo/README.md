# Local demo (no accounts, no API keys)

Runs the whole product on your machine with **fake data**, so you can look around (or take screenshots) without a Supabase project, an OpenRouter key, Gmail, or any other account.

**With Docker only** (from the repo root):

```bash
docker compose up --build       # Postgres + stand-in login + API + UI, all in containers
open http://localhost:3100      # sign in: demo@example.com / demo-password
docker compose down -v          # stop and delete the demo data
```

To try Chat, Enrich and Draft, put `OPENROUTER_API_KEY=...` (and optionally `TAVILY_API_KEY=...`) in a `.env` file at the repo root before `up`.

**From source** (no images; faster to iterate on code):

```bash
demo/run_demo.sh start          # Postgres (Docker) + stand-in login + API + UI
open http://localhost:3100
demo/run_demo.sh stop
```

Requires Docker, [uv](https://docs.astral.sh/uv/), Node 22+ and pnpm. The first start downloads packages and takes a few minutes. Optional marketing site: `demo/run_demo.sh landing` (port 4100).

## What is real and what is faked

| Piece | In the demo |
|---|---|
| Database | A throwaway Postgres container on port 54330, built from the real migrations, loaded with `seed.sql` (invented people, `example.com` addresses). |
| Login | `mock_auth_server.py`, a ~100-line stand-in for Supabase on port 54321. One fixed user. It signs real ES256 tokens, so the API's token check runs unchanged. The sign-up page shows a "sign-up is off in the demo" message, and password reset pretends to send an email. |
| API and UI | The real code, run from **copies** of `webserver/` and `sales-frontend/apps/web/` made without any `.env` / `.env.local`. Keys on your machine are never read. |
| Ports | UI 3100, API 8100, so it does not collide with your own dev servers on 3000 / 8000. |

## What works and what does not

- Works: Backlog, lead details, the approval Inbox, Projects, Team, Connections page, saved chats, CSV import.
- Needs a real LLM key, so it **fails if clicked**: new chat messages, Enrich, Draft. The API starts with a placeholder key that is not valid; clicking those tries OpenRouter once and gets an authentication error.
- "Connect" buttons start a real OAuth flow with a provider; they need your own OAuth app and are not usable in the demo.
- **Confirm** on the pending email would try to send through Gmail, which is not connected, so it fails safely.

## Regenerating the README GIF

With the demo running (either way above):

```bash
cd demo && npm install
node record_gif.mjs                                    # frames -> demo/.gif-frames/
uv run --no-project --with pillow python make_gif.py   # -> docs/screenshots/walkthrough.gif
```

## Regenerating the README screenshots

```bash
cd demo && npm install                      # puppeteer-core; uses your installed Chrome
UI_PORT=3100 LANDING_URL=http://localhost:4100 node screenshots.mjs
```

Output goes to `docs/screenshots/`. Every name, company and address shown is invented.

## Safety notes

`mock_auth_server.py` accepts one hard-coded password and must never be exposed beyond localhost. It binds to `127.0.0.1`; in Docker it listens inside its container, and `docker-compose.yml` publishes every port on the host's `127.0.0.1` only. Do not point `NEXT_PUBLIC_*` of a real deployment at it.
