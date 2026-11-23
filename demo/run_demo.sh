#!/usr/bin/env bash
# Run Clonett locally with FAKE data and NO accounts or API keys.
#
#   demo/run_demo.sh start    # Postgres (Docker) + stand-in login + API + UI
#   demo/run_demo.sh landing  # optional: marketing site on :4100
#   demo/run_demo.sh stop
#
# Then open http://localhost:3100 and sign in with  demo@example.com / demo-password
#
# Safety: nothing here talks to Supabase, OpenRouter, Google or any other real service.
# The API runs from a COPY of webserver/ that excludes `.env`, so keys on your machine are
# never read. The UI also runs from a copy without `.env.local`, with throwaway localhost URLs
# passed as environment variables. The AI chat and "Draft/Enrich" buttons need a real
# LLM key and will show an error in demo mode; everything else works on the seeded data.
# Requires: docker, uv, node, pnpm.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="${DEMO_STATE_DIR:-${TMPDIR:-/tmp}/clonet-demo}"
PG=clonet-demo-pg
PG_PORT=54330
API_PORT=8100   # not 8000/3000: your own dev servers may already use those
UI_PORT=3100
AUTH_PORT=54321
DB_URL="postgresql://postgres:demo@127.0.0.1:${PG_PORT}/clonet_demo"

stop() {
  for f in api auth ui landing; do
    [ -f "$STATE/$f.pid" ] && kill "$(cat "$STATE/$f.pid")" 2>/dev/null || true
    rm -f "$STATE/$f.pid"
  done
  pkill -f "$STATE/webserver" 2>/dev/null || true
  pkill -f "$STATE/web/" 2>/dev/null || true
  pkill -f "$STATE/landing/" 2>/dev/null || true
  docker rm -f "$PG" >/dev/null 2>&1 || true
  echo "demo stopped"
}

start() {
  mkdir -p "$STATE"
  stop >/dev/null

  echo "1/5 throwaway Postgres on :$PG_PORT"
  docker run -d --name "$PG" -e POSTGRES_PASSWORD=demo -e POSTGRES_DB=clonet_demo \
    -p "127.0.0.1:${PG_PORT}:5432" postgres:16-alpine >/dev/null
  until docker exec "$PG" pg_isready -U postgres -q 2>/dev/null; do sleep 1; done
  sleep 2
  # setup_test_db.sh refuses non-local URLs; it runs psql inside the container, hence port 5432.
  PSQL_CMD="docker exec -i $PG psql" "$ROOT/webserver/scripts/setup_test_db.sh" \
    "postgresql://postgres:demo@localhost:5432/clonet_demo" >/dev/null
  docker exec -i "$PG" psql -U postgres -d clonet_demo -v ON_ERROR_STOP=1 -q < "$ROOT/demo/seed.sql"

  echo "2/5 clean copy of the API (no .env, no virtualenv)"
  rm -rf "$STATE/webserver" && mkdir -p "$STATE/webserver"
  (cd "$ROOT/webserver" && tar --exclude=.env --exclude='.env.*' --exclude=.venv --exclude=__pycache__ \
      --exclude=.pytest_cache --exclude=.ruff_cache --exclude='*.egg-info' -cf - .) | tar -xf - -C "$STATE/webserver"
  test ! -e "$STATE/webserver/.env"

  echo "3/5 installing Python dependencies (first run downloads packages)"
  (cd "$STATE/webserver" && UV_LINK_MODE=copy uv sync --frozen >/dev/null)

  echo "4/5 stand-in login server on :$AUTH_PORT and API on :$API_PORT"
  (cd "$STATE/webserver" && AUTH_PORT="$AUTH_PORT" nohup uv run --no-sync python "$ROOT/demo/mock_auth_server.py" >"$STATE/auth.log" 2>&1 & echo $! >"$STATE/auth.pid")
  # OPENROUTER_API_KEY is a placeholder: the app refuses to start without one, but it is not a
  # real key, so AI features (chat, Draft, Enrich) will fail with an auth error if clicked.
  (cd "$STATE/webserver" && env -i HOME="$HOME" PATH="$PATH" \
      DATABASE_URL="postgresql+asyncpg://postgres:demo@127.0.0.1:${PG_PORT}/clonet_demo" \
      SUPABASE_URL="http://127.0.0.1:${AUTH_PORT}" FRONTEND_URL="http://localhost:${UI_PORT}" \
      OPENROUTER_API_KEY="demo-placeholder-not-a-real-key" \
      nohup uv run --no-sync uvicorn main:app --port "$API_PORT" >"$STATE/api.log" 2>&1 & echo $! >"$STATE/api.pid")

  echo "5/5 UI on :$UI_PORT (isolated copy: no .env.local, own .next folder)"
  rm -rf "$STATE/web" && mkdir -p "$STATE/web"
  (cd "$ROOT/sales-frontend/apps/web" && tar --exclude=node_modules --exclude=.next --exclude='.env*' \
      --exclude='*.tsbuildinfo' -cf - .) | tar -xf - -C "$STATE/web"
  (cd "$STATE/web" && pnpm install --frozen-lockfile >/dev/null 2>&1)
  (cd "$STATE/web" && NEXT_PUBLIC_API_URL="http://127.0.0.1:${API_PORT}" \
      NEXT_PUBLIC_SUPABASE_URL="http://127.0.0.1:${AUTH_PORT}" NEXT_PUBLIC_SUPABASE_ANON_KEY="demo-anon-key" \
      nohup pnpm dev -p "$UI_PORT" >"$STATE/ui.log" 2>&1 & echo $! >"$STATE/ui.pid")

  until curl -sf "http://127.0.0.1:${API_PORT}/api/v1/health" >/dev/null 2>&1; do sleep 1; done
  until curl -s -o /dev/null "http://localhost:${UI_PORT}/login"; do sleep 1; done
  echo "ready: http://localhost:${UI_PORT}   login: demo@example.com / demo-password   (stop: demo/run_demo.sh stop)"
}

# Optional: the marketing site on :4100 (isolated copy, no .env). Needs `npm`.
landing() {
  mkdir -p "$STATE"
  echo "landing page on :4100"
  rm -rf "$STATE/landing" && mkdir -p "$STATE/landing"
  (cd "$ROOT/clonet-landing" && tar --exclude=node_modules --exclude=.next --exclude='.env' --exclude='.env.*' \
      --exclude='*.tsbuildinfo' -cf - .) | tar -xf - -C "$STATE/landing"
  (cd "$STATE/landing" && npm ci --no-audit --no-fund >/dev/null 2>&1)
  (cd "$STATE/landing" && NEXT_PUBLIC_SITE_URL="http://localhost:4100" nohup npx next dev -p 4100 >"$STATE/landing.log" 2>&1 & echo $! >"$STATE/landing.pid")
  until curl -s -o /dev/null "http://localhost:4100/"; do sleep 1; done
  echo "ready: http://localhost:4100"
}

case "${1:-}" in
  start) start ;;
  landing) landing ;;
  stop) stop ;;
  *) echo "usage: $0 start|landing|stop" >&2; exit 1 ;;
esac
