### Clonett Manifest
*2026-10-10*

#### Vision
Every business developer sits on top of a backlog they'll never fully work through. Somewhere in that list is the next meeting — but finding it costs an hour of research, drafting, and remembering who's owed a follow-up before a single email goes out.

Clonett exists to close that gap. Not by becoming another place to store data, but by doing the work that stands between a backlog and a booked meeting: deciding who's next, finding out what's true about them, writing to them like a person did, and never letting a follow-up slip. The BDR's job becomes showing up to the meeting — not everything it took to get there.

#### The Problem
A business developer's backlog is enormous by design — hundreds of names that could become customers, sitting in a spreadsheet, a CRM, or an export nobody's touched in weeks. Getting from that list to a booked meeting means, for every single lead:
*  Figuring out who's actually worth reaching out to today, out of hundreds
*  Researching the company and the person enough to write something that isn't generic
*  Writing the email — and doing it well enough, at volume, that it doesn't read like a template
*  Tracking who's already been contacted, who replied, and who's overdue for a follow-up

None of this is the actual job. The job is the meeting. Everything above is friction standing between the BDR and the thing they're measured on — and it's the same friction, repeated hundreds of times a week, that eats the hours a BDR should be spending in conversations, not in spreadsheets.

#### What Clonett Is (and Isn't)
Clonett is not a CRM, and it isn't trying to become one. It doesn't want to be the system of record, and it doesn't care where the backlog lives — a CRM, a spreadsheet, an exported list. It sits on top of whatever's already there.

Clonett is the layer that turns a backlog into outreach: it proactively decides who to work on next, researches them, drafts the email, and keeps follow-ups moving — all surfaced to the human for approval before anything goes out. The BDR doesn't manage the queue. Clonett manages the queue and hands the BDR the decision.

#### How It Works
Clonett runs a proactive loop for every lead in the backlog:
1.  **Ingest** — pull in the backlog, whatever shape it's in, mapped down to a minimum of name, company, and a way to reach them.
2.  **Verify (New)** — pass all ingested leads through an email verification API (e.g., ZeroBounce) to strip out dead addresses before they hit the sending inbox.
3.  **Enrich** — go find what's missing: company context, role, recent signals, anything that makes the outreach specific instead of generic.
4.  **Prioritize** — decide who's next, based on how stale the lead is, how good a fit they are, and any signal they're warm.
5.  **Draft** — write the first email, or the next follow-up, grounded in the research rather than a fill-in-the-blank template.
6.  **Approve** — the human reviews research and draft together and approves, edits, or rejects.
7.  **Send and monitor** — on approval, it sends, then watches for a reply and adapts the next follow-up accordingly.

The system does the finding, the researching, and the writing. The human makes the call on what actually goes out.

#### Principles
*   **The human is the permanent gate.** Every send that could touch someone's inbox — and someone's reputation — goes through human approval. We do not offer full autonomy, positioning this human-in-the-loop design as a premium safety feature against robotic spam and domain blacklisting.
*   **Research quality is the product.** A generic-sounding email is a broken product, no matter how well the rest of the pipeline works. This is where most tools like this fail, and it's the bar Clonett is held to.
*   **Boring problems first.** Tracking who's owed a follow-up isn't glamorous, but it's the thing BDRs feel the most pain on daily — solve it reliably before chasing anything flashier.

#### MVP
**Target:** a working v1 in front of one real company within 1–2 weeks — not a demo.

**"Done" for one lead:**
1. Research completed
2. First email drafted, approved, and sent
3. Follow-ups drafted adaptively (based on reply / no-reply) and ready to send on approval

**Scope decisions locked in:**
*  Backlog ingestion assumes only name + company + some contact info as the floor; anything richer is enrichment, not a requirement.
*  Everything is gated behind human approval permanently.
*  Stack: LangGraph + Python for the pipeline, React frontend, Supabase for data and realtime.
*  Sending runs on dedicated secondary domains connected via native APIs to insulate the company's main infrastructure.
*  Follow-up cadence is adaptive on reply detection; open tracking is treated as a soft signal only, given known reliability issues (e.g. Apple Mail Privacy Protection).

#### Who This Is For
**ICP:** a solo AE or BDR at an early-stage B2B startup (roughly 10–50 people), sitting on a backlog too large to work through by hand, without a team of SDRs to do the prospecting for them.

**First users:** a specific company already lined up, plus people known personally — chosen deliberately so the first version is built against a real backlog, not a hypothetical one.