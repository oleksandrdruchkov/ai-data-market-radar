-- =====================================================================
-- 053_exit_rules.sql
-- Ознаки реального виходу за межі (правила власника, 25.12.2026). NULL = з джерела не ясно або старий запис.
-- Застосувати ДО злиття збирача boundary_v5. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

ALTER TABLE fct_boundary_events
    ADD COLUMN IF NOT EXISTS performed    boolean,
    ADD COLUMN IF NOT EXISTS permitted    boolean,
    ADD COLUMN IF NOT EXISTS real_effect  boolean,
    ADD COLUMN IF NOT EXISTS exit_types   jsonb NOT NULL DEFAULT '[]'
        CHECK (exit_types <@ '["P1","P2","P3","P4","P5","P6","P7"]'::jsonb),
    ADD COLUMN IF NOT EXISTS provoked     boolean NOT NULL DEFAULT false;

INSERT INTO ops_schema_migrations (version) VALUES ('053_exit_rules') ON CONFLICT DO NOTHING;
COMMIT;
