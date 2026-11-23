-- ============================================================
-- Phase 7: Retention cron
--
-- Hard-deletes general chats with no activity in the last 10
-- days. `chat_messages` rows cascade via ON DELETE CASCADE.
-- Deal chats (type='deal') are kept indefinitely - they belong
-- to a project and are the deal's history of record.
--
-- Prerequisite: enable the `pg_cron` extension in the Supabase
-- dashboard (Database > Extensions > pg_cron > Enable). Running
-- `CREATE EXTENSION pg_cron` from a regular migration is not
-- possible because only superusers can create extensions on
-- Supabase. If the extension is unavailable, the function is
-- still created (can be called manually) and the schedule block
-- is skipped gracefully.
-- ============================================================

CREATE OR REPLACE FUNCTION public.cleanup_inactive_general_sessions()
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    deleted_count integer;
BEGIN
    WITH removed AS (
        DELETE FROM public.chat_sessions
        WHERE type = 'general'
          AND updated_at < NOW() - INTERVAL '10 days'
        RETURNING id
    )
    SELECT COUNT(*) INTO deleted_count FROM removed;
    RAISE LOG 'cleanup_inactive_general_sessions: deleted % session(s)', deleted_count;
    RETURN deleted_count;
END;
$$;

COMMENT ON FUNCTION public.cleanup_inactive_general_sessions IS
    'Phase 7 retention: deletes general chat_sessions with updated_at older than 10 days.';

-- Schedule daily at 03:00 UTC. Idempotent: drop the previous job
-- if it exists so re-running the migration doesn't duplicate it.
DO $$
DECLARE
    job_exists boolean;
BEGIN
    SELECT EXISTS (
        SELECT 1 FROM cron.job WHERE jobname = 'cleanup-inactive-general-sessions'
    ) INTO job_exists;

    IF job_exists THEN
        PERFORM cron.unschedule('cleanup-inactive-general-sessions');
    END IF;

    PERFORM cron.schedule(
        'cleanup-inactive-general-sessions',
        '0 3 * * *',
        'SELECT public.cleanup_inactive_general_sessions();'
    );
EXCEPTION
    WHEN undefined_table THEN
        RAISE NOTICE 'pg_cron is not installed; cleanup function was created but is not scheduled.';
    WHEN undefined_function THEN
        RAISE NOTICE 'pg_cron is not installed; cleanup function was created but is not scheduled.';
    WHEN insufficient_privilege THEN
        RAISE NOTICE 'insufficient privileges for pg_cron; ask a database owner to schedule the job.';
END $$;
