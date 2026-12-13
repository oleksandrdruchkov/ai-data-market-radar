-- =====================================================================
-- 038_free_models.sql
-- Каталог безкоштовних моделей для власних тестів (collectors/free_models.py).
-- Лише службова таблиця: сторінка її не показує, читає лише service_role. Дані публічні (каталоги
-- постачальників), але призначення внутрішнє: знати, які моделі зʼявились/зникли для пілоту.
-- Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE TABLE IF NOT EXISTS dim_free_models (
    source         text        NOT NULL,   -- openrouter | nvidia | groq
    model_id       text        NOT NULL,
    name           text,
    free_kind      text        NOT NULL,   -- priced_zero (OpenRouter :free) | free_tier (безкоштовний рівень сервісу)
    context_length integer,
    supports_tools boolean,
    released_on    date,
    first_seen     date        NOT NULL,
    last_seen      date        NOT NULL,
    active         boolean     NOT NULL DEFAULT true,
    PRIMARY KEY (source, model_id)
);
ALTER TABLE dim_free_models ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON dim_free_models FROM %I', r);
        END IF;
    END LOOP;
END $$;

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('free_models', 'collectors/free_models.py', 'dim_free_models', 'api', 24,
   'Каталоги OpenRouter (публічний), NVIDIA і Groq (за ключем): які моделі безкоштовні та коли зʼявились')
ON CONFLICT (source) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('038_free_models') ON CONFLICT DO NOTHING;
COMMIT;
