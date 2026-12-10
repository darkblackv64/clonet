# 17 — First real outreach run (20–50 emails)

*Status 2026-12-10. Not yet run. Companion to the blind test ([docs/14](14-draft-quality-blind-test.md)): that one asks whether the drafts are better; this one asks whether real people answer them.*

**Legend:** Contacted = a lead whose first email was actually sent. Positive = replied interested or proposed a time (Clonet turns these into deals). SPF/DKIM/DMARC = DNS records that prove a mailbox may send for its domain. Bounce = undeliverable address.

## Question

Out of 20–50 real leads from a real backlog, how many reply, and how many reply *yes*?

## Write the target down before sending

Pick the numbers now, in this file or wherever the team keeps decisions, so the result can't be bent afterwards:

| Measure | Target (fill in before the first send) | Result |
|---|---|---|
| Reply rate (replied ÷ contacted) | | |
| Positive rate (positive ÷ contacted) | | |
| Bounces | at most 2 | |
| Drafts you had to rewrite heavily | | |

Use the rates your team gets today from its own cold or re-engagement emails as the baseline. Without that baseline, the result has nothing to be compared with.

## Before the first send (protects your domain)

- [ ] **Use a separate sending mailbox or domain**, not your main company inbox. Clonet sends through whichever Gmail you connect, and does not yet watch bounces or spam complaints after sending ([ROADMAP](../ROADMAP.md) §1).
- [ ] SPF, DKIM and DMARC set on that domain (Google Workspace admin → Gmail → Authenticate email).
- [ ] A low daily cap: `OUTREACH_DAILY_SEND_CAP=10` in `webserver/.env` for the first week.
- [ ] Leads you have a reason to contact (an existing relationship, a past inbound, a clear fit). Follow the cold-email rules where you sell (e.g. CAN-SPAM, GDPR).

## Run

1. Import the 20–50 leads (Backlog → Import backlog CSV), then **Verify new leads**. Drop what fails.
2. For each lead: **Enrich**, then **Draft**. Read the draft. Edit if needed, and keep a tally of heavy rewrites. Then **Confirm** in the Inbox.
3. Leave reply sync on (it runs every 15 minutes) and use **Check for replies** when you want it now. Clonet classifies each reply: a "no" pauses the lead for your decision, an opt-out blocks it for good, a "yes" becomes a project.
4. Approve follow-ups only when a lead has been silent 3–5 working days. Clonet drafts them; it never sends them on its own.
5. Wait **two weeks after the last first-touch send** before reading the result; late replies are common.

## Read the result

The **Backlog** page shows the numbers at the top: Contacted, Replied, Positive, Said no, Bounced, Follow-ups sent. Every number counts only leads you actually emailed. A lead you converted by hand without a reply is not counted as positive.

- Copy the numbers into the table above.
- Read every reply, not just the counts. Note which drafts got answers and why.
- If bounces are above 2, check the verification step before sending more.

| Result | Action |
|---|---|
| Reply and positive rates meet the targets | Run the blind test (docs/14), then widen the pilot |
| Replies arrive, but few are positive | The research or offer is off: read the replies and adjust before sending more |
| Almost no replies | Check deliverability first (a test send to a personal inbox, look in spam), then the drafts |
