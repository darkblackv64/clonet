-- ============================================================
-- Proactive "this project has gone quiet" notifications
--
-- services.deal_staleness periodically checks every deal's last real
-- contact (see database.repositories.deals.get_last_contacted_map) and
-- DMs the connected user via Slack when one crosses the staleness
-- threshold with no prior notification for THIS quiet period.
--
-- `stale_notified_at` is compared against the deal's last-contacted
-- timestamp, not just checked for NULL: a fresh interaction after a
-- notification naturally re-arms the check for the next time the deal
-- goes quiet again, with no explicit "reset" step needed anywhere.
-- ============================================================

ALTER TABLE public.deals
    ADD COLUMN IF NOT EXISTS stale_notified_at TIMESTAMPTZ;

COMMENT ON COLUMN public.deals.stale_notified_at IS
    'When the user was last proactively notified that this deal has gone quiet. NULL if never notified (or notified before the most recent contact, re-arming the check).';
