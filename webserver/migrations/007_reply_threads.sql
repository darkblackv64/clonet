-- ============================================================
-- Reply threads: closes the loop from "sent" to "meeting booked".
--
-- Tracks the Gmail thread an outreach conversation lives in, so replies
-- can be detected and ingested, and dedupes inbound/outbound messages by
-- their real Gmail message id so repeated polling never double-inserts.
-- ============================================================

ALTER TABLE public.leads
    ADD COLUMN IF NOT EXISTS gmail_thread_id TEXT,
    ADD COLUMN IF NOT EXISTS last_reply_checked_at TIMESTAMPTZ;

ALTER TABLE public.lead_messages
    ADD COLUMN IF NOT EXISTS gmail_message_id TEXT;

CREATE INDEX IF NOT EXISTS idx_leads_gmail_thread ON public.leads (gmail_thread_id);
CREATE INDEX IF NOT EXISTS idx_lead_messages_gmail_message ON public.lead_messages (gmail_message_id);
