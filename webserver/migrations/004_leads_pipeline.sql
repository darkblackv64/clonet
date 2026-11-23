-- ============================================================
-- Leads pipeline (backlog -> verify -> enrich -> prioritize ->
-- draft -> approve -> send -> monitor -> follow-up)
--
-- This is the pivot described in docs/01-03: Clonett stops being
-- only a deal-context chat assistant and gains the proactive
-- outreach loop. It deliberately reuses the existing CRM write
-- approval machinery (`crm_audit_log` + the confirm/cancel
-- endpoints) as the human-approval gate for outreach sends,
-- instead of inventing a parallel approval system.
-- ============================================================

-- ------------------------------------------------------------
-- Leads
--   One row per backlog contact. The floor is name + company +
--   email (docs/03: "Backlog floor = name + company + some
--   contact info"); anything else lives in `raw_data` until a
--   real enrichment field earns its own column.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.leads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    company_name TEXT,
    email TEXT NOT NULL,
    phone TEXT,
    source TEXT NOT NULL DEFAULT 'csv' CHECK (source IN ('csv', 'manual')),
    raw_data JSONB NOT NULL DEFAULT '{}'::jsonb,       -- original imported row
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN (
        'new',              -- imported, not yet verified
        'invalid_email',    -- failed verification, excluded from sending
        'ready',            -- verified (+ enriched if research succeeded)
        'drafted',          -- a draft exists, not yet sent
        'pending_approval', -- draft awaiting human approval (crm_audit_log pending)
        'sent',             -- most recent message was sent, awaiting reply
        'replied',          -- lead replied; stop automated follow-up
        'bounced',          -- send bounced post-send (different from invalid_email, which is pre-send)
        'do_not_contact',   -- unsubscribed / explicitly opted out
        'closed'            -- manually closed out (won, lost, not a fit, etc.)
    )),
    verification JSONB,                                -- {valid, reason, checked_at}
    research JSONB,                                    -- enrichment snapshot (research agent output)
    research_updated_at TIMESTAMPTZ,
    priority_score NUMERIC,                             -- set by the prioritization heuristic
    last_contacted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_leads_user_email UNIQUE (user_id, email)
);

CREATE INDEX IF NOT EXISTS idx_leads_user ON public.leads (user_id);
CREATE INDEX IF NOT EXISTS idx_leads_user_status ON public.leads (user_id, status);


-- ------------------------------------------------------------
-- Lead messages
--   Full thread per lead: drafts, sent outbound messages, and
--   inbound replies. `crm_audit_id` links an outbound row to the
--   approval record in `crm_audit_log` that gates its send.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.lead_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    lead_id UUID NOT NULL REFERENCES public.leads (id) ON DELETE CASCADE,
    direction TEXT NOT NULL CHECK (direction IN ('outbound', 'inbound')),
    kind TEXT NOT NULL CHECK (kind IN ('initial', 'followup', 'reply')),
    subject TEXT,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN (
        'draft', 'pending_approval', 'sent', 'cancelled', 'received'
    )),
    crm_audit_id UUID REFERENCES public.crm_audit_log (id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_lead_messages_lead ON public.lead_messages (lead_id, created_at);
CREATE INDEX IF NOT EXISTS idx_lead_messages_user ON public.lead_messages (user_id);


-- ------------------------------------------------------------
-- Link CRM write proposals back to the lead they're sending to,
-- so the existing confirm/cancel flow can update lead + message
-- state once a send is approved and executed.
-- ------------------------------------------------------------
ALTER TABLE public.crm_audit_log
    ADD COLUMN IF NOT EXISTS lead_id UUID REFERENCES public.leads (id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_crm_audit_lead ON public.crm_audit_log (lead_id);


-- ------------------------------------------------------------
-- updated_at triggers (reuses public.set_updated_at() from 001)
-- ------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_leads_updated_at ON public.leads;
CREATE TRIGGER trg_leads_updated_at
    BEFORE UPDATE ON public.leads
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_lead_messages_updated_at ON public.lead_messages;
CREATE TRIGGER trg_lead_messages_updated_at
    BEFORE UPDATE ON public.lead_messages
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
