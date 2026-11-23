### Product Architecture

#### The core loop (proactive, not reactive)
Clonett doesn't wait for a human to pick a lead. It decides on its own, from the backlog, who's next:
1.  **Ingest** — pull in the backlog, whatever shape it's in (CRM, spreadsheet, exported list), mapped down to a minimum viable schema.
2.  **Verify (New)** — pass all ingested leads through an email verification API to strip out dead addresses before they enter the pipeline.
3.  **Enrich** — find what's missing: company context, role, recent signals, anything that makes outreach specific rather than generic.
4.  **Prioritize** — decide who's next, based on staleness, ICP fit, and any warmth signal.
5.  **Draft** — write the first email or next follow-up, grounded in research, not a fill-in-the-blank template.
6.  **Approve** — human reviews research + draft together, approves/edits/rejects.
7.  **Send and monitor** — on approval, send, then watch for reply and adapt the next follow-up accordingly.

*   **Review mode (Permanent):** Everything is strictly gated behind human approval. The system does the research and drafting, but a human must approve, edit, or reject. Fully autonomous "Easy mode" has been abandoned to protect sender domain reputation and prevent AI hallucinations.

#### Data model — designed for the floor, not the ceiling
Every lead must work with the minimum: name, company, contact. **In v1 the contact must be an email address** (outreach is email-only; the CSV importer skips rows with no usable email and says why, e.g. "only a LinkedIn URL, no email"). LinkedIn as a channel is not built. Everything else — industry, company size, past engagement history — is optional enrichment, not a requirement. The backlog's real-world richness is assumed to be on the thinner end (a known reference company's backlog was described as closer to the "bad case" than the "good case").

Because the backlog could come from a CRM, a spreadsheet, or an exported list, the simplest common denominator is a **CSV importer** that maps whatever columns exist onto the minimal schema — rather than building separate CRM-specific integrations for v1.

#### Pipeline (LangGraph shape)
```text
ingest → verify_list → enrich → research_summary → draft_email
  → [INTERRUPT: human approval] → send → monitor
  → [reply/no-reply/open detected] → draft_followup
  → [INTERRUPT: human approval] → send
```

#### Is Clonett a CRM? — Lead vs. Deal

No, and the data model is the reason why: Clonett owns no pipeline stages, no forecasting, no reporting, and doesn't try to be a system of record. The CRM integrations (HubSpot, Salesforce) only *read* context into a chat; they don't make Clonett a CRM any more than a browser extension that reads your calendar makes it a calendar app.

The part that *did* risk looking CRM-ish: the pre-pivot product (deal-context chat + CRM integrations) and the pivoted outreach pipeline (backlog leads) are, architecturally, one funnel with two stages — not two competing products:

- **Lead** — the pre-meeting stage. Clonett owns this end to end: verify, enrich, prioritize, draft, approve, send, monitor. Lives in `leads` / `lead_messages`.
- **Deal** — the post-meeting stage. Once a lead converts (a meeting gets booked, a real conversation starts), it becomes a `Deal` and gets the existing CRM-context chat treatment (memory built from HubSpot/Salesforce/Gmail/Slack).

A lead converts via `POST /api/v1/leads/{id}/convert-to-deal`, which creates the `Deal` row and links `leads.deal_id` back to it (status moves to `'converted'`, distinct from `'closed'`, which means the rep manually closed it out as not-a-fit). This keeps the backlog funnel's win rate legible (how many leads became real deals) without merging two differently-shaped entities into one confusing table.