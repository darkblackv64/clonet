-- ============================================================
-- Phase 3: Deal memory
--
-- Adds `data_sources` to `deals` so each deal declares which
-- integrations its memory should pull from (chosen by the user
-- when creating the deal chat). `memory` and `memory_updated_at`
-- already exist from the initial migration.
-- ============================================================

ALTER TABLE public.deals
    ADD COLUMN IF NOT EXISTS data_sources JSONB NOT NULL DEFAULT '[]'::jsonb;

-- Guard against accidental bad writes: must always be a JSON array.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'deals_data_sources_is_array'
    ) THEN
        ALTER TABLE public.deals
            ADD CONSTRAINT deals_data_sources_is_array
            CHECK (jsonb_typeof(data_sources) = 'array');
    END IF;
END $$;
