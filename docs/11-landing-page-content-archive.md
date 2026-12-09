# Landing page content archive — pre content-refresh snapshot

*Archived 2026-10-13, before adding new feature sections for proactive deal
intelligence, timezone-aware scheduling, and edit-before-send. This is a
plain record of what the landing page (`clonet-landing/app/page.tsx` and
`app/PricingSection.tsx`) said at this point — preserved per request before
changing the copy, not a design document.*

## Header / nav

- Logo: "Clonett"
- Nav: Integrations, Pricing, Sign in (hidden), "Book a demo" CTA

## Hero

**H1:** Make your revenue team move as one

**Subhead:**
> Clonett keeps one shared truth for every deal and runs the next steps across your tools.
> So SDRs, AEs, and CS never lose context, and your CRM stays accurate without busywork.

**Social proof line:** 20+ revenue leaders in the private beta · Next batch: May 2026 *(unverified claim; removed from the live page 2026-12-09)*

## Compare (Single-player vs. Multiplayer AI)

**Heading:**
> Single-player AI makes reps faster.
> Multiplayer AI makes teams move together.

**Single-player (AI 1.0):**
- Each rep has their own notes and chats
- Insights stay private
- CRM gets updated late (or never)
- Handoffs break (SDR → AE → CS)
- Managers still chase status

**Multiplayer (AI 2.0):**
- One shared Deal Truth for everyone
- Decisions, owners, and deadlines are visible
- Updates run across HubSpot/Salesforce + Slack + email
- Clean handoffs (SDR → AE → CS) with full context
- Everyone can ask based on one organizational memory.

## Tagline

> Notetakers record meetings. Clonett coordinates the team.
> From meeting to execution — automatically.

## Workflow (Before / During / After the meeting)

**Before the meeting: Ready, Automatically.**
- Pulls the latest Deal Truth from your CRM, email, Slack, and past calls
- Shows what matters now: goal, risks, blockers, and next step
- Lists open promises with owners and due dates
- Suggests 3-5 best questions to move the deal forward
- For team meetings, shows what changed since the last review

**During the meeting: Aligned, Automatically.**
- Ask Clonett: "What did we promise?" "What's the real blocker?"
- Captures decisions + commitments (not notes)
- Turns vague talk into clear owners and exact deadlines
- Flags changes that impact forecast (stage, amount, close date)
- Builds a live Deal Truth draft you can approve

**After the meeting: Execute, Automatically.**
- Produces the official Deal Truth update (not a recap)
- In agent mode, it can: update HubSpot/Salesforce fields; draft and send
  follow-ups; create tasks for Legal/Security/RevOps; post a deal update
  in Slack; schedule the next meeting; more...
- Generates a clean handoff packet (SDR → AE → CS) when needed
- Everything is logged, shareable, and easy to find later

## Meetings (Two streams, one Deal Truth)

**Heading:** Two meeting streams. One shared Deal Truth.
**Subhead:** Clonett learns from customer and team meetings, keeps everyone aligned, and runs the next steps.

**Customer meetings (with prospects & customers):**
- Captures commitments, risks, and next steps
- Tracks what we promised, who owns it, and when it's due
- Updates the Deal Truth so the whole team sees the same reality

**Team meetings (pipeline, forecast, handoffs):**
- Captures decisions, owners, and priorities
- Flags what changed: stage, amount, close date, blockers
- Creates clean handoffs across SDR → AE → CS

## Roles intro

**Heading:** Built for every revenue role
**Subhead:** SDRs, BDRs, AEs, CS, managers, and founders all use the same Clonett—so everyone works from the same deal truth. Examples by role: (image grid: HoS, SDR, CS, HoR)

## Features two — grid 1

**Feature Rich.** Ask or Act (Agent Mode).
> Ask questions or tell Clonett to run the next steps across your tools—powered by calls, meetings, and your revenue stack.

**Reliable Responses.** One Deal Truth, not scattered notes.
> Clonett answers from real sources and keeps one shared Deal Truth—so everyone sees the same reality and the CRM stays accurate.

## Features two — grid 2

**Customizable.** Fits your revenue motion.
> Match Clonett to your process.
- Stages + fields (HubSpot/Salesforce)
- Handoffs (SDR → AE → CS)
- Slack update rules
- Agent permissions (draft vs auto-run)

**Built for teams.** Shared memory that compounds.
> Every question, decision, and action updates the same team memory—so handoffs don't break and managers don't chase status.

## Pricing (PricingSection.tsx)

**Heading:** Flexible pricing for any scale
**Subhead:** clonet connects across your stack and keeps your team's context in sync.

Billing toggle: Monthly / Yearly (SAVE 25%)

**Starter** — $29/user/month (yearly) or $39 (monthly), up to 10 users, min. 3 seats:
- Revenue coordination copilot
- Deal Truth
- Meetings as input
- Agent mode (Draft)
- CRM Sync (HubSpot, Salesforce)
- Team tools (Slack, Gmail / Outlook, Google Calendar)
- Handoff packets
- Basic reports
- No training on your data

**Team** — $44/user/month (yearly) or $59 (monthly), up to 30 users, min. 3 seats. Everything in Starter, plus:
- Agent mode (Run with guardrails)
- Auto Slack deal updates
- Advanced reports (forecast changes, pipeline changes, SDR/BDR performance)
- Deal Truth rules
- More CRM customization
- No training on your data

**Enterprise** — Contact us, unlimited users. Everything in Team, plus:
- Unlimited users
- SSO (SAML) + SCIM
- Audit logs
- Advanced RBAC + permissions
- Dedicated success + priority support
- Enterprise integrations + custom workflows
- Security controls
- No training on your data

## Integrations

**Heading:** Connect Clonett to all your revenue tools
**Subhead:** Clonett connects across your stack and keeps your team's context in sync.
(Logo grid: Google Calendar, HubSpot, Notion, Gmail, Google Drive, Salesforce, Slack, Stripe)

## Security

**Heading:** Enterprise-grade privacy, reliability, and security – at scale

**Safe agent mode (with guardrails)** — Actions never "go rogue". You control what Clonett can do.
- Draft vs Auto-run
- Approval required for CRM + email sends
- Allowed apps + allowed actions (whitelist)
- Tags: Approvals, Action policies, Read/Write controls

**Role-based access + audit trail** — The right people see the right deals — and every change is logged.
- RBAC (roles + permissions)
- Tags: SSO, RBAC, Audit log

**Reliability at scale** — Built for busy revenue teams and high meeting volume.
- High uptime + monitoring
- Priority support (Enterprise)
- Rate limits + backoff for connectors
- Tags: Uptime, Monitoring, Priority support

## Footer

- Tagline: "Revenue collaborative intelligence"
- Social: X, LinkedIn
- Company: About, Careers
- Legal: Terms of Use, Privacy Policy, Acceptable Use, Cookie Settings
