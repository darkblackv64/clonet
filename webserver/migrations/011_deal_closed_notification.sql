-- ============================================================
-- Proactive "this project already looks closed in the CRM" notification
--
-- services.deal_closed_alert periodically re-fetches each deal's
-- connected HubSpot/Salesforce sources by company name and DMs the user
-- via Slack when any deal/opportunity under that company comes back
-- already Closed Won/Lost -- the scenario this exists for: the rep still
-- treats a Project as open in Clonett while the real CRM record has
-- already been closed out, possibly by someone else or through a
-- channel Clonett didn't see.
--
-- Tracked by a list of external record ids (HubSpot deal id / Salesforce
-- opportunity id) rather than a single timestamp like stale_notified_at:
-- a company can have several deals/opportunities, closing at different
-- times, and each one should only ever be announced once -- a timestamp
-- comparison can't express "this specific one was already covered" when
-- multiple exist side by side, some open and some closed.
-- ============================================================

ALTER TABLE public.deals
    ADD COLUMN IF NOT EXISTS closed_notified_ids JSONB NOT NULL DEFAULT '[]';

COMMENT ON COLUMN public.deals.closed_notified_ids IS
    'External record ids (HubSpot deal id / Salesforce opportunity id) already announced to the user as closed -- prevents re-notifying about the same closed record on every scan.';
