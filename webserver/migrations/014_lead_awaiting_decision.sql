-- A reply that reads as a polite "no" (but is not an explicit stop request)
-- pauses the lead instead of opting it out for good: the rep decides.
-- 'awaiting_decision' blocks sends and follow-ups like 'do_not_contact' does,
-- but can be undone. `review_decision` records what the rep chose, so the
-- override rate (continued / total decided) shows whether the model's "no" can
-- be trusted enough to go back to automatic.
ALTER TABLE public.leads DROP CONSTRAINT IF EXISTS leads_status_check;
ALTER TABLE public.leads ADD CONSTRAINT leads_status_check CHECK (status IN (
    'new', 'invalid_email', 'ready', 'drafted', 'pending_approval',
    'sent', 'replied', 'bounced', 'do_not_contact', 'closed', 'converted',
    'awaiting_decision'
));

ALTER TABLE public.leads
    ADD COLUMN IF NOT EXISTS review_decision TEXT
    CHECK (review_decision IS NULL OR review_decision IN ('stopped', 'continued'));
