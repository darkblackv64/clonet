-- ============================================================
-- Shared project context + team change log (docs/12-multiplayer-team-model-plan.md)
--
-- 1) deal_context_items: short SUMMARIES a person chose to share about a
--    Project from their own email/Slack (never the messages themselves). Each
--    item records who shared it so they can withdraw it.
-- 2) org_events: who changed what in the team (joins, removals, role changes,
--    reassignments, renames, invites), for admins.
--
-- Additive only. The backend connects as `postgres` (bypasses RLS), so the real
-- boundary is the application code; the RLS policies are defense in depth.
-- ============================================================

CREATE TABLE IF NOT EXISTS public.deal_context_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_id UUID NOT NULL REFERENCES public.deals (id) ON DELETE CASCADE,
    -- SET NULL, not CASCADE: if the person's account is deleted the Project keeps
    -- the facts they shared; the item just loses its author.
    author_user_id UUID REFERENCES auth.users (id) ON DELETE SET NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'email',
    occurred_at TIMESTAMPTZ NOT NULL,
    counterpart TEXT,
    summary TEXT NOT NULL,
    -- The author's own message id (hashed by the app), used only to avoid sharing
    -- the same message twice.
    source_ref TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT deal_context_items_source_check CHECK (source IN ('gmail', 'slack', 'calendar', 'note')),
    CONSTRAINT deal_context_items_kind_check CHECK (
        kind IN ('email', 'commitment', 'question', 'decision', 'risk', 'note')
    ),
    CONSTRAINT deal_context_items_summary_len CHECK (char_length(summary) <= 800)
);

CREATE INDEX IF NOT EXISTS idx_deal_context_deal_time
    ON public.deal_context_items (deal_id, occurred_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_deal_context_source_ref
    ON public.deal_context_items (deal_id, author_user_id, source, source_ref)
    WHERE source_ref IS NOT NULL;

CREATE TABLE IF NOT EXISTS public.org_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    actor_user_id UUID REFERENCES auth.users (id) ON DELETE SET NULL,
    subject_user_id UUID REFERENCES auth.users (id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_org_events_org_time ON public.org_events (org_id, created_at DESC);

ALTER TABLE public.deal_context_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.org_events ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Deal members read shared context" ON public.deal_context_items;
CREATE POLICY "Deal members read shared context"
    ON public.deal_context_items FOR SELECT
    USING (public.is_deal_member(deal_id));

-- org_events: no policy on purpose (deny-all to anon/authenticated); admins read
-- them through the backend.
