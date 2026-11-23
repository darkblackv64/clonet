-- ============================================================
-- Multiplayer teams (see docs/12-multiplayer-team-model-plan.md)
--
-- Additive only: nothing is dropped or renamed. Every existing user
-- gets a personal organization (they are its admin) and every existing
-- deal is attached to its creator's org with an `owner` membership, so
-- behaviour is unchanged until people actually join the same org.
--
-- `permission` is the ONLY thing that grants access. `function` is a
-- label (sdr, ae, cs, ...) used for wording and reports, never access.
--
-- NOTE: the backend connects as `postgres` (BYPASSRLS), so the real
-- access boundary is `database/access.py`. The RLS policies below are
-- defense in depth for the Supabase anon/authenticated path.
-- ============================================================

CREATE TABLE IF NOT EXISTS public.organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    created_by UUID REFERENCES auth.users (id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.org_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    permission TEXT NOT NULL DEFAULT 'member',
    function TEXT NOT NULL DEFAULT 'other',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_org_members_org_user UNIQUE (org_id, user_id),
    -- One org per user for v1 (decision 3 in the plan). Dropping this
    -- constraint is the only change needed to allow several later.
    CONSTRAINT uq_org_members_user UNIQUE (user_id),
    CONSTRAINT org_members_permission_check CHECK (permission IN ('admin', 'member')),
    CONSTRAINT org_members_function_check CHECK (
        function IN ('sdr', 'bdr', 'ae', 'cs', 'founder', 'manager', 'other')
    )
);

CREATE INDEX IF NOT EXISTS idx_org_members_org ON public.org_members (org_id);

CREATE TABLE IF NOT EXISTS public.org_invites (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL REFERENCES public.organizations (id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    invited_email TEXT,
    permission TEXT NOT NULL DEFAULT 'member',
    function TEXT NOT NULL DEFAULT 'other',
    created_by UUID REFERENCES auth.users (id) ON DELETE SET NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    accepted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT org_invites_permission_check CHECK (permission IN ('admin', 'member')),
    CONSTRAINT org_invites_function_check CHECK (
        function IN ('sdr', 'bdr', 'ae', 'cs', 'founder', 'manager', 'other')
    )
);

-- Deals gain an org. Nullable so the column can be added safely; the
-- backfill below fills it for every existing row.
ALTER TABLE public.deals
    ADD COLUMN IF NOT EXISTS org_id UUID REFERENCES public.organizations (id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_deals_org ON public.deals (org_id);

CREATE TABLE IF NOT EXISTS public.deal_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_id UUID NOT NULL REFERENCES public.deals (id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'collaborator',
    added_by UUID REFERENCES auth.users (id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_deal_members_deal_user UNIQUE (deal_id, user_id),
    CONSTRAINT deal_members_role_check CHECK (role IN ('owner', 'collaborator'))
);

CREATE INDEX IF NOT EXISTS idx_deal_members_user ON public.deal_members (user_id);

-- At most one owner per deal.
CREATE UNIQUE INDEX IF NOT EXISTS uq_deal_members_one_owner
    ON public.deal_members (deal_id) WHERE role = 'owner';

CREATE TABLE IF NOT EXISTS public.deal_handoffs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_id UUID NOT NULL REFERENCES public.deals (id) ON DELETE CASCADE,
    from_user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    to_user_id UUID NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    packet JSONB NOT NULL DEFAULT '{}'::jsonb,
    note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_deal_handoffs_deal ON public.deal_handoffs (deal_id);

-- Who said it in a shared chat (NULL = the assistant).
ALTER TABLE public.chat_messages
    ADD COLUMN IF NOT EXISTS author_user_id UUID REFERENCES auth.users (id) ON DELETE SET NULL;

-- Audit rows record the org so an admin can read the whole team's log.
ALTER TABLE public.crm_audit_log
    ADD COLUMN IF NOT EXISTS org_id UUID REFERENCES public.organizations (id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_crm_audit_org ON public.crm_audit_log (org_id);

-- ------------------------------------------------------------
-- Backfill (idempotent): personal org + admin membership per user that
-- owns anything, then attach deals, owner rows and audit rows.
-- ------------------------------------------------------------
DO $$
DECLARE
    u RECORD;
    new_org UUID;
BEGIN
    FOR u IN
        SELECT DISTINCT user_id FROM (
            SELECT user_id FROM public.deals
            UNION SELECT user_id FROM public.leads
            UNION SELECT user_id FROM public.chat_sessions
            UNION SELECT user_id FROM public.integration_credentials
            UNION SELECT user_id FROM public.crm_audit_log
        ) owners
        WHERE NOT EXISTS (
            SELECT 1 FROM public.org_members m WHERE m.user_id = owners.user_id
        )
    LOOP
        INSERT INTO public.organizations (name, created_by)
        VALUES ('Personal workspace', u.user_id)
        RETURNING id INTO new_org;

        INSERT INTO public.org_members (org_id, user_id, permission)
        VALUES (new_org, u.user_id, 'admin');
    END LOOP;
END $$;

UPDATE public.deals d
SET org_id = m.org_id
FROM public.org_members m
WHERE d.org_id IS NULL AND m.user_id = d.user_id;

INSERT INTO public.deal_members (deal_id, user_id, role, added_by)
SELECT d.id, d.user_id, 'owner', d.user_id
FROM public.deals d
WHERE NOT EXISTS (
    SELECT 1 FROM public.deal_members dm WHERE dm.deal_id = d.id AND dm.role = 'owner'
);

UPDATE public.crm_audit_log a
SET org_id = m.org_id
FROM public.org_members m
WHERE a.org_id IS NULL AND m.user_id = a.user_id;

-- ------------------------------------------------------------
-- RLS (defense in depth; the backend bypasses it)
-- ------------------------------------------------------------
ALTER TABLE public.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.org_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.org_invites ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.deal_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.deal_handoffs ENABLE ROW LEVEL SECURITY;

-- SECURITY DEFINER helpers avoid recursive policy evaluation on org_members.
CREATE OR REPLACE FUNCTION public.is_org_member(p_org UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.org_members WHERE org_id = p_org AND user_id = auth.uid()
    );
$$;

CREATE OR REPLACE FUNCTION public.is_deal_member(p_deal UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.deal_members WHERE deal_id = p_deal AND user_id = auth.uid()
    );
$$;

DROP POLICY IF EXISTS "Members read their org" ON public.organizations;
CREATE POLICY "Members read their org"
    ON public.organizations FOR SELECT
    USING (public.is_org_member(id));

DROP POLICY IF EXISTS "Members read their org roster" ON public.org_members;
CREATE POLICY "Members read their org roster"
    ON public.org_members FOR SELECT
    USING (public.is_org_member(org_id));

DROP POLICY IF EXISTS "Deal members read deal membership" ON public.deal_members;
CREATE POLICY "Deal members read deal membership"
    ON public.deal_members FOR SELECT
    USING (public.is_deal_member(deal_id));

DROP POLICY IF EXISTS "Deal members read handoffs" ON public.deal_handoffs;
CREATE POLICY "Deal members read handoffs"
    ON public.deal_handoffs FOR SELECT
    USING (public.is_deal_member(deal_id));

-- Invites have no policy on purpose: deny-all to anon/authenticated.
-- Writes to all of these tables go through the backend only.

-- Deals: replace "own rows only" with "deals I am a member of".
DROP POLICY IF EXISTS "Users manage their own deals" ON public.deals;
DROP POLICY IF EXISTS "Members read their deals" ON public.deals;
CREATE POLICY "Members read their deals"
    ON public.deals FOR SELECT
    USING (public.is_deal_member(id));

DROP POLICY IF EXISTS "Creators insert their own deals" ON public.deals;
CREATE POLICY "Creators insert their own deals"
    ON public.deals FOR INSERT
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "Members update their deals" ON public.deals;
CREATE POLICY "Members update their deals"
    ON public.deals FOR UPDATE
    USING (public.is_deal_member(id))
    WITH CHECK (public.is_deal_member(id));

DROP POLICY IF EXISTS "Creators delete their own deals" ON public.deals;
CREATE POLICY "Creators delete their own deals"
    ON public.deals FOR DELETE
    USING (auth.uid() = user_id);
