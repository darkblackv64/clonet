-- ============================================================
-- Lead -> Deal conversion
--
-- Resolves the "are we a CRM?" question architecturally: a lead is
-- the pre-meeting stage Clonett owns (backlog, outreach, approval);
-- a deal is the post-meeting stage (CRM-context chat, the pre-pivot
-- product). They are one funnel, not two parallel products — once a
-- lead converts, it's linked to the deal it became.
-- ============================================================

ALTER TABLE public.leads
    ADD COLUMN IF NOT EXISTS deal_id UUID REFERENCES public.deals (id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_leads_deal ON public.leads (deal_id);

-- 'converted' is distinct from 'closed': 'closed' means the rep manually
-- closed the lead out as not-a-fit / lost; 'converted' means it became a
-- deal. Keeping these separate keeps the backlog funnel's win rate legible.
ALTER TABLE public.leads DROP CONSTRAINT IF EXISTS leads_status_check;
ALTER TABLE public.leads ADD CONSTRAINT leads_status_check CHECK (status IN (
    'new', 'invalid_email', 'ready', 'drafted', 'pending_approval',
    'sent', 'replied', 'bounced', 'do_not_contact', 'closed', 'converted'
));
