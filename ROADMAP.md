# Roadmap and open work

What is known to be missing or weak, grouped so each item belongs to exactly one category. Source for most items: [docs/06](docs/06-open-questions-and-risks.md) and the "Known gaps" in [docs/15](docs/15-developer-usage-knowledge.md). Items marked **good first issue** are self-contained.

**Legend:** HITL = human-in-the-loop (a person approves). MPP = Apple Mail Privacy Protection (makes email "opens" unreliable). SPF/DKIM = email sender-authentication records. E2E = end-to-end (real browser, real services).

**Impact order within each section: highest first.**

## 1. Sender reputation and compliance (protects the product's core promise)

- [ ] **Enforce or warn on secondary sending domains.** Today any connected Gmail is used, so a rep connecting their primary mailbox risks that domain. Decide: block, warn, or document as onboarding step.
- [ ] **Post-send bounce and complaint monitoring.** Verification happens only before sending; bounces and complaints never feed back into suppression or prioritization.
- [ ] **Mailbox warm-up ramp** (daily cap that rises over the first weeks).
- [ ] **Split `opt_out` from polite `declined`** more finely, and measure reply-intent accuracy on *real* replies (current evals use labeled synthetic replies; `webserver/scripts/eval_reply_intent.py`).

## 2. Lead pipeline quality

- [ ] **Prioritization is a placeholder** (oldest untouched lead + basic ICP fit). Needs real backlog data to design a better score.
- [ ] **Draft-quality evidence.** "Research quality is the product" is unproven; run the blind test in [docs/14](docs/14-draft-quality-blind-test.md) (scripted: `scripts/blind_test.py`) and record results.
- [ ] **First real outreach run.** Send 20–50 real emails following [docs/17](docs/17-first-outreach-run.md) and record reply and positive rates against targets set beforehand.
- [ ] **Fallback engagement signals** in priority order: UTM-tagged link clicks, calendar-link clicks, reply intent, bounces (open tracking is ~49% false positives under MPP). See [docs/10](docs/10-technical-landscape-enrichment-signals.md).
- [ ] LinkedIn as a channel is **deliberately not built** (legal precedent, doc 10). Do not add scraping.

## 3. Integrations and agent behavior

- [ ] **Reconnect popup gate suppresses the popup for vague requests** whose first tool call succeeds and a later one hits a dead token (doc 15, section 6).
- [ ] **Verify the dead-token flow end to end in a browser.** Only unit-tested today (revoke at myaccount.google.com/permissions → ask for a Gmail draft → expect popup → reconnect → expect draft).
- [ ] Slack and Notion token-expiry handling is based on API docs, not a real revoked workspace.

## 4. Security hardening

Done in the 2026-11-22 hardening pass (see [SECURITY.md](SECURITY.md)): CORS allowlist, application-level token encryption, per-user rate limits, and a Postgres advisory lock so background jobs run on one replica.

- [ ] **Global rate limiting.** Limits are per process; add a gateway or Redis-backed limiter before running several replicas. Also consider limits on `/leads/prioritize`, `/leads/check-replies` and the OAuth start endpoints.
- [ ] **Move token-encryption keys into a KMS** (cloud key manager) instead of an env var, and add scheduled rotation.
- [ ] **Run jobs in a dedicated worker** instead of inside the API process (the advisory lock prevents duplicates but jobs still compete with request traffic).
- [ ] **Add `CREDENTIALS_ENCRYPTION_KEY` presence to a startup check** that fails fast in production (today only `REQUIRE_CREDENTIALS_ENCRYPTION=true` enforces it).
- [ ] Security regression tests for cross-tenant access on every router (the database tests cover the main ones).

## 5. Developer experience and quality

- [ ] **Production compose file.** `docker-compose.yml` is the demo stack (stand-in login, fake data). A second file for real use (hosted Supabase, real keys from env, TLS in front) would make self-hosting one command too. The Dockerfiles in `webserver/` and `sales-frontend/apps/web/` already work for it. **good first issue**
- [ ] **Adopt the full ruff ruleset incrementally.** `pyproject.toml` selects `E,F,I,D,UP`, which currently reports ~1.5k findings (mostly docstring and typing style). CI enforces only `F,E9`. Fix by rule family, auto-fix first (`ruff check --fix`), then widen the CI gate.
- [ ] **Frontend test coverage is thin** (3 test files, 22 tests; backend has ~740). Add component tests for chat, approval cards and lead import. **good first issue**
- [ ] **E2E smoke test** (Playwright): sign in, import `docs/sample-backlog.csv`, approve a draft against a stubbed mail provider.
- [ ] Type-check the backend (`mypy` is in dev dependencies but not run in CI).
- [ ] `webserver/pyproject.toml` packages `research_agent` from `deep_research/`; tidy the package layout and metadata.
- [ ] Document `clonet-landing` internals (doc 15 notes it has none beyond its README).

## 6. Product and go-to-market (not code)

- [ ] Reconcile the ~10x gap between the market-sizing price assumption ($300-500/mo, doc 07) and the pricing hypothesis ($39/mo, doc 09) using real willingness-to-pay data from discovery interviews ([doc 05](docs/05-interview-guide.md)).
- [ ] Channel research (how to reach the ICP beyond personal contacts) is untouched ([doc 04](docs/04-market-research-plan.md)).
- [ ] Cold (not personally-known) interview sample to counter social-desirability bias.

## How to pick something up

Comment on the issue (or open one referencing the item above), agree on the approach, then follow [CONTRIBUTING.md](CONTRIBUTING.md). Delete an item from this file in the same PR that completes it.
