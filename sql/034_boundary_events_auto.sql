-- =====================================================================
-- 034_boundary_events_auto.sql
-- Автоматичне наповнення таблиць 033 (collectors/boundary_events.py).
-- verified_by: 'auto' - код знайшов цитату в джерелі й друга модель згодна; 'human' - людина.
-- Непідтверджене лишається verified = false і не рахується; на людину не чекає. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

ALTER TABLE fct_boundary_events
    ADD COLUMN IF NOT EXISTS verified_by      text CHECK (verified_by IN ('human', 'auto')),
    ADD COLUMN IF NOT EXISTS quote            text,
    ADD COLUMN IF NOT EXISTS verification_log jsonb NOT NULL DEFAULT '[]';
ALTER TABLE fct_oversight_coverage
    ADD COLUMN IF NOT EXISTS verified_by      text CHECK (verified_by IN ('human', 'auto')),
    ADD COLUMN IF NOT EXISTS quote            text,
    ADD COLUMN IF NOT EXISTS verification_log jsonb NOT NULL DEFAULT '[]';

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('boundary_events', 'collectors/boundary_events.py', 'fct_boundary_events', 'scrape', 24,
   'Звіти про інциденти й нагляд (Anthropic, OpenAI, METR); автопідтвердження кодом і другою моделлю')
ON CONFLICT (source) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('034_boundary_events_auto') ON CONFLICT DO NOTHING;
COMMIT;
