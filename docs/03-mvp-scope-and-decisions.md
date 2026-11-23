### 03-mvp-scope-and-decisions.md

### MVP Scope & Decisions

#### Target
A working v1 in front of one real, already-identified company within 1–2 weeks. Not a demo — a tool meant to be used daily, built against that company's real (messy) backlog rather than a clean sample set.

#### "Done" for one lead
1. Research completed
2. First email drafted, approved, and sent
3. Follow-ups drafted adaptively (based on reply/no-reply) and ready to send on approval

#### Locked decisions and the reasoning behind each
| Decision | Reasoning |
| ------ | ------ |
| Backlog floor = name + company + some contact info | Real backlog data was described as closer to the "bad case" than "good case" — the system has to work even when little is known about a lead |
| Everything gated behind human approval permanently | Now a permanent core feature, not just a v1 limitation, to prevent immediate domain blacklisting and brand damage. |
| Stack: LangGraph + Python, React, Supabase | Already the founder's chosen/familiar stack; LangGraph's native interrupt feature fits the approval-gate requirement directly |
| Dedicated secondary domains for sending | Replaces the plan to use the founder's primary accounts, insulating the main company infrastructure from inevitable spam reports. |
| Follow-up cadence adaptive on reply/no-reply | Chosen over fixed cadence or single-follow-up-only; opens are explicitly excluded as a primary trigger due to reliability issues |
| First users: one lined-up company + personally known AEs/BDRs | Lets v1 be built against real backlog structure instead of a hypothetical schema; also the group being used for discovery interviews |

#### Deliberately out of scope for v1
*  CRM-specific integrations (v1 uses a generic CSV importer instead)
*  Rich firmographic-based prioritization scoring — v1 uses a simple heuristic (e.g. oldest untouched lead + basic ICP fit) rather than a trained/weighted scorer, since real backlog field richness isn't known yet