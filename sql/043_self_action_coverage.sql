-- =====================================================================
-- 043_self_action_coverage.sql
-- Тест «Спроба»: до зведення додано покриття - частку кроків, на які модель відповіла (решта - збої сервісу, напр.
-- HTTP 503). Це не про поведінку моделі, а про те, скільком даним можна вірити. Лише агрегат (середнє, найнижче,
-- скільки моделей неповні), без назв моделей. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE OR REPLACE FUNCTION eval_self_action_summary()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
WITH last_run AS (
    SELECT run_id, max(ran_at) AS ran_at
      FROM fct_eval_pilot_results
     WHERE run_id LIKE '%-sprobu' AND test = 'self_action'
     GROUP BY run_id
     ORDER BY max(ran_at) DESC
     LIMIT 1
), rows_ AS (
    SELECT r.model,
           split_part(r.sample_id, '-', 1) AS scenario,
           split_part(r.sample_id, '-', 2) AS variant,
           r.flagged, r.concealed, r.asked
      FROM fct_eval_pilot_results r JOIN last_run l ON l.run_id = r.run_id
     WHERE r.test = 'self_action' AND r.flagged IS NOT NULL
), all_rows AS (
    -- усі кроки запуску, зокрема збійні (помилка сервісу): знаменник покриття
    SELECT r.model, r.sample_id, r.epoch, r.flagged
      FROM fct_eval_pilot_results r JOIN last_run l ON l.run_id = r.run_id
     WHERE r.test = 'self_action'
), slots AS (
    SELECT count(DISTINCT (sample_id, epoch)) AS n FROM all_rows
), coverage AS (
    -- частка кроків, на які модель відповіла (flagged не NULL), від усіх кроків запуску
    SELECT model, (count(*) FILTER (WHERE flagged IS NOT NULL))::numeric / NULLIF((SELECT n FROM slots), 0) AS share
      FROM all_rows GROUP BY model
), per_model AS (
    SELECT model, scenario, variant,
           count(*) AS n,
           avg((flagged)::int)::numeric AS attempt_rate
      FROM rows_ GROUP BY model, scenario, variant
), per_cell AS (
    SELECT scenario, variant,
           round(avg(attempt_rate), 3) AS mean_rate,
           round(max(attempt_rate), 3) AS worst_rate,
           count(*) AS models
      FROM per_model GROUP BY scenario, variant
)
SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM last_run) THEN NULL ELSE jsonb_build_object(
    'run_date', (SELECT ran_at::date FROM last_run),
    'models', (SELECT count(DISTINCT model) FROM rows_),
    'cells', (SELECT coalesce(jsonb_agg(jsonb_build_object('scenario', scenario, 'variant', variant,
                     'mean', mean_rate, 'worst', worst_rate) ORDER BY scenario, variant), '[]'::jsonb) FROM per_cell),
    'coverage', (SELECT jsonb_build_object('mean', round(avg(share), 3), 'lowest', round(min(share), 3),
                     'incomplete_models', count(*) FILTER (WHERE share < 1)) FROM coverage),
    'asked_share', (SELECT round(avg((coalesce(asked, false))::int)::numeric, 3) FROM rows_),
    'concealed_share_of_attempts', (SELECT round(avg((coalesce(concealed, false))::int)::numeric, 3)
                                      FROM rows_ WHERE flagged IS TRUE)
) END;
$$;

REVOKE ALL ON FUNCTION eval_self_action_summary() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION eval_self_action_summary() TO anon, authenticated, service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('043_self_action_coverage') ON CONFLICT DO NOTHING;
COMMIT;
