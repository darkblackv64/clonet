# Clonet — Knowledge Pack

This folder is a snapshot of everything decided, scoped, and researched on Clonet so far, written for another agent (or person) to pick up, analyze, and improve. Read in this order:

1. `01-vision-and-manifest.md` — why Clonet exists, what it is and isn't
2. `02-product-architecture.md` — the actual pipeline, data model, and stack
3. `03-mvp-scope-and-decisions.md` — what's locked in for v1, and why
4. `04-market-research-plan.md` — how market/problem validation is being approached
5. `05-interview-guide.md` — the discovery interview script (Mom Test-based)
6. `06-open-questions-and-risks.md` — unresolved decisions and known risk points
7. `07-market-sizing-tam-sam-som.md` — sourced TAM/SAM/SOM estimate (US-only)
8. `08-competitive-landscape.md` — AI SDR competitors + manual workaround stacks, sourced
9. `09-pricing-and-willingness-to-pay.md` — competitor pricing benchmarks + pricing hypothesis
10. `10-technical-landscape-enrichment-signals.md` — enrichment sourcing, legal risk, and fallback engagement signals
11. `11-landing-page-content-archive.md` — archived landing page copy
12. `12-multiplayer-team-model-plan.md` — shared Projects and team roles plan (built locally, not deployed)
13. `13-pilot-onboarding-checklist.md` — safe-sending setup and weekly metrics for the first pilot
14. `14-draft-quality-blind-test.md` — blind test protocol for "research quality is the product"
15. `15-developer-usage-knowledge.md` — how to run, test and extend Clonet; the "not connected" reconnect contract
16. `16-self-hosting.md` — database, env, OAuth apps and hardening checklist for running your own instance
17. `17-first-outreach-run.md` — first 20–50 real sends: targets set beforehand, domain safety, reading the results

Code-side entry points: the repo `README.md`, `CONTRIBUTING.md` and `ROADMAP.md` (open work).

## One-line context

Clonet (briefly renamed Clowa at one point) is a proactive outreach agent for business developers (solo AEs/BDRs at early-stage B2B startups) sitting on backlogs too large to work through by hand. It is explicitly **not** a CRM — it sits on top of whatever backlog already exists, prioritizes who to contact next, researches and drafts outreach, and routes everything through human approval before sending.

## What's already decided vs. still open

**Decided:** product direction (pre-meeting grind automation), MVP scope, approval-gating for v1, tech stack (LangGraph/Python, React, Supabase), first users (one lined-up company + personally known AEs/BDRs), research methodology for validation (Mom Test-based interviews), enrichment/verification vendor stack (Apollo.io + Hunter.io + Exa/Serper + ZeroBounce — see file 10), fallback engagement signal priority order (link clicks → calendar clicks → reply-intent classification → post-send bounce monitoring — see file 10).

**Still open — and now backed by sourced hypotheses, not guesses (see files 07–10):** TAM/SAM/SOM is now a sourced range ($50–150M US TAM) but the price point it depends on is unvalidated. Pricing has a recommended starting anchor ($39/mo base + $0.25/lead overage) that still needs real willingness-to-pay signal from discovery interviews. Competitive whitespace is only **partially** open — Amplemarket already markets human-approval-gated AI SDR and is the category's top-rated tool, so Clonet's differentiation has to rest on the *permanent* nature of the gate plus the thin/messy-backlog floor plus price, not on being the only approval-gated option. Trust-calibration mechanics for an eventual "easy mode" remain unaddressed (and the research leans toward never building one — see file 08's note on Reply.io treating approval as a stepping stone, which Clonet's docs explicitly reject). See file 06 for the full, updated list.

## How to use this pack

Treat every file as a working document, not a finished spec — the goal is to have an agent stress-test the assumptions here, flag contradictions, and surface what's missing, not just summarize it back.
