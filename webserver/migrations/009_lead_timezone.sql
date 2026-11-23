-- ============================================================
-- Recipient timezone for outreach scheduling
--
-- The calendar integration only ever knew the SENDER's own timezone
-- (integrations/calendar/tools.py's _get_calendar_timezone) -- there
-- was no concept of the recipient's timezone anywhere, so a proposed
-- meeting slot like "Tuesday 9:00 AM" had no stated frame of
-- reference for someone on the other side of the world. Nullable and
-- best-effort: populated from an explicit CSV column if the import
-- provides one, otherwise inferred from the lead's phone country code
-- at import time (services.lead_import), and left NULL when neither
-- is available -- the drafting prompt asks for availability instead
-- of guessing in that case.
-- ============================================================

ALTER TABLE public.leads
    ADD COLUMN IF NOT EXISTS timezone TEXT;

COMMENT ON COLUMN public.leads.timezone IS
    'IANA timezone name (e.g. Asia/Tokyo), best-effort from CSV column or phone country code. NULL if unknown.';
