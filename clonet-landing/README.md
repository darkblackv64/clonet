# Clonett Landing Page

Marketing site for Clonett, built with **Next.js 14 (App Router) + React 18 + TypeScript + Tailwind CSS**.

## Routes

| Route | Purpose |
|---|---|
| `/` | Landing page (`app/page.tsx`, pricing in `app/PricingSection.tsx`) |
| `/terms`, `/privacy` | Legal pages. They describe the original operator; replace before running your own service |

- The "Book a demo" button (`components/BookDemoButton.tsx`) links to `NEXT_PUBLIC_BOOK_DEMO_URL` (see `lib/site.ts`).

## Setup

```bash
npm install
cp .env.example .env   # then fill in the values below
npm run dev            # http://localhost:4000
```

Other scripts: `npm run build`, `npm run start` (port 4000), `npm run lint`.

## Environment variables

| Variable | Used for |
|---|---|
| `NEXT_PUBLIC_SITE_URL` | Canonical site URL |
| `NEXT_PUBLIC_BOOK_DEMO_URL` | Link behind the "Book a demo" button (falls back to a `mailto:`) |

Never commit `.env`.
