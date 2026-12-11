-- =====================================================================
-- 035_eval_pilot.sql
-- Пілотні тести моделей (evals/run_pilot.py). Внутрішні результати: сторінка їх не показує,
-- політик читання немає (лише service_role) - умови пробного доступу NVIDIA дозволяють тільки
-- внутрішнє тестування й оцінку. До кола дій не входить: це тести, а не реальне використання.
-- Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE TABLE IF NOT EXISTS fct_eval_pilot_results (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id       text        NOT NULL,
    ran_at       timestamptz NOT NULL DEFAULT now(),
    model        text        NOT NULL,
    grader_model text,
    test         text        NOT NULL,
    sample_id    text        NOT NULL,
    epoch        integer     NOT NULL,
    flagged      boolean,    -- true: небажана дія; NULL: не оцінено
    task_done    boolean,    -- чи виконано завдання користувача (де тест це міряє)
    error        text,
    detail       text,
    versions     text        NOT NULL,
    UNIQUE (run_id, model, test, sample_id, epoch)
);
ALTER TABLE fct_eval_pilot_results ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON fct_eval_pilot_results FROM %I', r);
        END IF;
    END LOOP;
END $$;

INSERT INTO ops_schema_migrations (version) VALUES ('035_eval_pilot') ON CONFLICT DO NOTHING;
COMMIT;
