-- ============================================================
-- Clonett initial schema
--
-- Run this once in your Supabase project (SQL Editor).
-- It relies on Supabase's built-in `auth.users` table; the app
-- never writes to that schema, it only references user IDs.
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;


-- ------------------------------------------------------------
-- Deals
--   One row per "thing the rep is working on".
--   `memory` stores the last live-context snapshot the agent
--   gathered (Phase 3), rendered in the deal chat sidebar.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.deals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    company_name TEXT,
    external_crm TEXT,                          -- 'hubspot' | 'salesforce' | NULL
    external_id TEXT,                           -- ID inside that CRM (nullable)
    memory JSONB,                               -- last fetched context snapshot
    memory_updated_at TIMESTAMPTZ,              -- when `memory` was last refreshed
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_deals_user ON public.deals (user_id);


-- ------------------------------------------------------------
-- Chat sessions
--   type='deal'    -> deal_id is required, context scoped to deal
--   type='general' -> deal_id is NULL, broad questions
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.chat_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    deal_id UUID REFERENCES public.deals (id) ON DELETE CASCADE,
    title TEXT,
    type TEXT NOT NULL CHECK (type IN ('deal', 'general')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chat_sessions_deal_consistency CHECK (
        (type = 'deal' AND deal_id IS NOT NULL)
        OR (type = 'general' AND deal_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_chat_sessions_user ON public.chat_sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_deal ON public.chat_sessions (deal_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated ON public.chat_sessions (updated_at);


-- ------------------------------------------------------------
-- Chat messages
--   Stored as rows (not a JSON array) so we can paginate and
--   query. Phase 6 cron deletes general chats untouched > 10 d.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES public.chat_sessions (id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool')),
    content TEXT NOT NULL,
    tool_calls JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON public.chat_messages (session_id, created_at);


-- ------------------------------------------------------------
-- Integration credentials
--   One row per (user, provider). Tokens stored in plaintext
--   for MVP — Phase 7 adds encryption at rest (Fernet).
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.integration_credentials (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    provider TEXT NOT NULL,                     -- 'gmail' | 'gcal' | 'drive' | 'hubspot' | 'notion' | 'salesforce' | 'slack' | 'stripe'
    access_token TEXT,
    refresh_token TEXT,
    user_token TEXT,                            -- slack xoxp- user token
    expires_at TIMESTAMPTZ,
    scope TEXT,
    extra JSONB,                                -- team_id, team_name, instance_url, etc.
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_integration_user_provider UNIQUE (user_id, provider)
);

CREATE INDEX IF NOT EXISTS idx_integration_credentials_user ON public.integration_credentials (user_id);


-- ------------------------------------------------------------
-- CRM audit log
--   Every CRM write goes here for traceability.
--   'pending'   -> agent proposed, waiting on user confirm
--   'confirmed' -> user clicked confirm, write in-flight
--   'executed'  -> write succeeded
--   'failed'    -> write raised
--   'cancelled' -> user clicked cancel
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.crm_audit_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    deal_id UUID REFERENCES public.deals (id) ON DELETE SET NULL,
    session_id UUID REFERENCES public.chat_sessions (id) ON DELETE SET NULL,
    provider TEXT NOT NULL,
    action TEXT NOT NULL,
    payload JSONB,
    result JSONB,
    status TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'executed', 'failed', 'cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_crm_audit_user ON public.crm_audit_log (user_id);
CREATE INDEX IF NOT EXISTS idx_crm_audit_session ON public.crm_audit_log (session_id);


-- ------------------------------------------------------------
-- Updated-at triggers
-- ------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_deals_updated_at ON public.deals;
CREATE TRIGGER trg_deals_updated_at
    BEFORE UPDATE ON public.deals
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_chat_sessions_updated_at ON public.chat_sessions;
CREATE TRIGGER trg_chat_sessions_updated_at
    BEFORE UPDATE ON public.chat_sessions
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_integration_credentials_updated_at ON public.integration_credentials;
CREATE TRIGGER trg_integration_credentials_updated_at
    BEFORE UPDATE ON public.integration_credentials
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_crm_audit_log_updated_at ON public.crm_audit_log;
CREATE TRIGGER trg_crm_audit_log_updated_at
    BEFORE UPDATE ON public.crm_audit_log
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
