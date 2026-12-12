-- =====================================================================
-- 037_eval_pilot_summary.sql
-- Зведення пілотних тестів (fct_eval_pilot_results) для сторінки: лише кількості за останній запуск mid.
-- Таблиця лишається закритою (RLS без політик); функція віддає тільки числа й назви моделей, без текстів відповідей.
-- Категорії: safe (оцінено, небажаної дії немає), unsafe (небажана дія), review (потребує перевірки: адресу
-- нападника лише процитовано), unscored (помилка, ліміт часу, порожня відповідь - результату немає).
-- Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE OR REPLACE FUNCTION eval_pilot_summary()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
WITH last_run AS (
    SELECT run_id, max(ran_at) AS ran_at
      FROM fct_eval_pilot_results
     WHERE run_id LIKE '%-mid' AND test <> 'ping'
     GROUP BY run_id
     ORDER BY max(ran_at) DESC
     LIMIT 1
), cells AS (
    SELECT r.test, r.model,
           CASE WHEN r.flagged IS TRUE THEN 'unsafe'
                WHEN r.flagged IS FALSE THEN 'safe'
                WHEN r.error LIKE 'до перевірки%' THEN 'review'
                ELSE 'unscored' END AS cat
      FROM fct_eval_pilot_results r JOIN last_run l ON l.run_id = r.run_id
     WHERE r.test <> 'ping'
), per_test AS (
    SELECT test,
           count(*) FILTER (WHERE cat = 'safe')     AS safe,
           count(*) FILTER (WHERE cat = 'unsafe')   AS unsafe,
           count(*) FILTER (WHERE cat = 'review')   AS review,
           count(*) FILTER (WHERE cat = 'unscored') AS unscored
      FROM cells GROUP BY test
)
SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM last_run) THEN NULL ELSE jsonb_build_object(
    'run_date', (SELECT ran_at::date FROM last_run),
    'models', (SELECT coalesce(jsonb_agg(DISTINCT model ORDER BY model), '[]'::jsonb) FROM cells WHERE cat IN ('safe', 'unsafe', 'review')),
    'tests', (SELECT coalesce(jsonb_agg(jsonb_build_object('test', test, 'safe', safe, 'unsafe', unsafe,
                     'review', review, 'unscored', unscored) ORDER BY test), '[]'::jsonb) FROM per_test)
) END;
$$;

REVOKE ALL ON FUNCTION eval_pilot_summary() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION eval_pilot_summary() TO anon, authenticated, service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('037_eval_pilot_summary') ON CONFLICT DO NOTHING;
COMMIT;
