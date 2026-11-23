-- ============================================================
-- Row-Level Security policies.
--
-- Every table already has RLS *enabled* (Supabase's default), but no
-- policies were ever written for any of them -- enabled-with-no-policy
-- means deny-all to any role subject to RLS. The backend connects as
-- `postgres`, which has BYPASSRLS, so none of this affects it; these
-- policies exist purely as defense-in-depth for the Supabase anon/
-- authenticated PostgREST path (e.g. a future direct supabase-js data
-- call from the frontend), so that path is scoped to the caller's own
-- rows by default instead of silently empty or, worse, "fixed" later
-- with an overly broad policy.
--
-- `CREATE POLICY` has no `IF NOT EXISTS` in Postgres, so this uses the
-- same drop-then-create idempotency pattern as the triggers in 001/004.
-- ============================================================

DROP POLICY IF EXISTS "Users manage their own deals" ON public.deals;
CREATE POLICY "Users manage their own deals"
    ON public.deals FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users manage their own chat sessions" ON public.chat_sessions;
CREATE POLICY "Users manage their own chat sessions"
    ON public.chat_sessions FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

-- chat_messages has no user_id column of its own -- ownership is derived
-- through its session, same as the application code already does.
DROP POLICY IF EXISTS "Users manage messages in their own chat sessions" ON public.chat_messages;
CREATE POLICY "Users manage messages in their own chat sessions"
    ON public.chat_messages FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM public.chat_sessions
            WHERE chat_sessions.id = chat_messages.session_id
              AND chat_sessions.user_id = auth.uid()
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.chat_sessions
            WHERE chat_sessions.id = chat_messages.session_id
              AND chat_sessions.user_id = auth.uid()
        )
    );

DROP POLICY IF EXISTS "Users manage their own integration credentials" ON public.integration_credentials;
CREATE POLICY "Users manage their own integration credentials"
    ON public.integration_credentials FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users manage their own CRM audit log" ON public.crm_audit_log;
CREATE POLICY "Users manage their own CRM audit log"
    ON public.crm_audit_log FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users manage their own leads" ON public.leads;
CREATE POLICY "Users manage their own leads"
    ON public.leads FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users manage their own lead messages" ON public.lead_messages;
CREATE POLICY "Users manage their own lead messages"
    ON public.lead_messages FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);
