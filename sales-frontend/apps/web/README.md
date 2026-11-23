# apps/web

Next.js 16 (App Router) + React 19 + TypeScript + Tailwind 4, managed with pnpm. Auth is Supabase; all data comes from the Clonett API in `../../../webserver`.

## Run

```bash
cp .env.example .env.local     # API URL + Supabase URL and anon key
pnpm install
pnpm dev                       # http://localhost:3000
```

| Script | Does |
|---|---|
| `pnpm dev` / `build` / `start` | Develop / production build / serve the build |
| `pnpm lint` | ESLint |
| `pnpm exec tsc --noEmit` | Type check (CI runs it) |
| `pnpm test` | Vitest unit tests |

Needs the backend running at `NEXT_PUBLIC_API_URL`. `NEXT_PUBLIC_*` variables are shipped to the browser; never put a secret in one.

## Layout (`src/`)

| Path | Role |
|---|---|
| `app/(app)/…` | Signed-in pages: chat, settings (connections, team), join |
| `app/(auth)/…` | Login and the post-OAuth landing page |
| `components/chat/` | `ChatView`, `useChatStream` (all streaming state), `IntegrationConnectPopup` |
| `components/leads/`, `inbox/`, `projects/`, `integrations/` | Feature views |
| `lib/api-client.ts` | The single typed client for the backend |
| `lib/chat/stream-parser.ts` | Parses the chat's server-sent events (tested) |

More in [docs/15](../../../docs/15-developer-usage-knowledge.md), section 10.
