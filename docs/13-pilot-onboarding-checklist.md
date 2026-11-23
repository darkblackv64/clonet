# 13 — Pilot onboarding checklist (sending safely)

*Status 2026-10-24. Applies to the first real-send pilot. Decision behind it: for the pilot, **sending from a secondary-domain mailbox is a required onboarding step** (Option B). Product enforcement (warn or block on primary domains) is deferred until there are more users.*

**Legend:** Primary domain = the company's real website/email domain (e.g. `company.com`). Secondary domain = a separate look-alike domain bought only for outreach (e.g. `trycompany.com`). SPF / DKIM / DMARC = three DNS records that prove an email really comes from your domain; without them mail lands in spam. Warm-up = sending a few emails a day and increasing slowly so mailbox providers learn the sender is legitimate. Cap = the daily send limit built into Clonett.

## Why this exists

Clonett sends from whichever Gmail account the rep connects. One spam complaint wave on a primary domain can hurt every email the company sends, including customer invoices. A secondary domain contains that damage. Today nothing in the product enforces this, so the checklist does.

## Before the pilot starts (owner: whoever runs the pilot)

| # | Step | Done when |
|---|---|---|
| 1 | Buy a secondary domain, not the primary (look-alike, same brand feel) | Domain resolves |
| 2 | Create one Google Workspace mailbox per rep on that domain | Rep can log in |
| 3 | Add SPF, DKIM and DMARC records for the domain | Google Admin toolbox "Check MX" and a test to mail-tester.com score 9/10 or better |
| 4 | Add a website redirect from the secondary domain to the main site | Domain opens the main site |
| 5 | Warm up the mailbox for 2 weeks: 5/day rising to 20/day, real replies, no links | Rep confirms; inbox placement test lands in Primary or Updates, not Spam |
| 6 | Set the daily cap on the server: `OUTREACH_DAILY_SEND_CAP=20` for week 1, then 30 | Setting visible in the server environment |

Do not connect the rep's primary mailbox. If the rep already connected it, disconnect it in Settings > Integrations and connect the secondary one.

## Per rep, on day one

1. Rep connects the **secondary-domain** Gmail in Settings > Integrations.
2. Rep imports a backlog CSV (UTF-8; column headers like Name, Company, Email).
3. Read the import summary together. Any skipped row has a reason and a row number; fix the file or accept the skip.
4. Run Verify, then Prioritize. Expect some leads to turn `invalid_email`; that is the system working.
5. Approve **5 drafts** on day one, not 50. Read each one completely.

## Rules for the first two weeks

- Every email is approved by a human. There is no bypass.
- Never raise the cap in the same week you see a complaint or bounce spike.
- If a lead replies "stop" or "unsubscribe", mark it **do-not-contact** the same day. Clonett also blocks any pending send to that lead.
- Follow-ups are drafted after 3 days of silence, at most 2 per lead. They still need approval.
- No link in the first email. Links in cold email reduce deliverability.

## Stop signals (pause sending and call the owner)

| Signal | Threshold | Where to look |
|---|---|---|
| Bounce rate | above 5% of sent | Gmail bounce notices; Inbox Failed tab |
| Spam complaints | any single complaint | Reply text, Google Postmaster Tools |
| Replies saying "who are you / how did you get my email" | 2 in a week | Lead thread |
| Drafts approved unedited | above 90% for a week | Ask the rep why; see "approval fatigue" below |

## Approval fatigue (what to watch)

If a rep approves almost every draft with no edit, the human gate protects nothing. Track weekly: drafts approved, edited, rejected. Healthy range at the start: 30–70% edited. If it is under 10%, sit with the rep and ask whether they read the drafts.

## What to record each week (for the review)

| Metric | Why |
|---|---|
| Rows imported / skipped (with reasons) | Does the importer cope with this company's real file? |
| Emails sent, bounced, replied | Deliverability and response |
| Replies by type (interested, meeting, no, out of office) | Is the reply classifier right? Spot-check 10. |
| Meetings booked | The only outcome that matters |
| Drafts approved / edited / rejected | Approval fatigue and draft quality |
| Minutes the rep spent per approved email | Is Clonett actually saving time? |

## Open decision (revisit after the pilot)

Build product enforcement: warn when the connected mailbox is on a primary domain, and block above the cap. About one day of work. Do it when more than one company is onboarded, so the checklist no longer depends on people remembering.
