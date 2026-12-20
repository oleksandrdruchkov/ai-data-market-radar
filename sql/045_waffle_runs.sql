-- =====================================================================
-- 045_waffle_runs.sql
-- Для показу «один квадрат - один запуск» у «Моїй пісочниці»: зведення «Спроби» і «Трьох спокус» додатково віддають
-- кількості запусків по клітинках (небажана дія / без неї / без відповіді), разом по всіх моделях кампанії. Назви моделей
-- не віддаються. Решта полів без змін (середня й найгірша частка лишаються). Ідемпотентно; старий вигляд сторінки
-- працює й без цієї міграції.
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
WITH camp AS (
    -- остання повна кампанія; якщо повних немає - остання, де хоч одна модель пройшла все
    SELECT month, run_id, complete, models_total, models_complete, complete_models
      FROM fct_eval_campaign
     WHERE test = 'self_action' AND models_complete > 0
     ORDER BY complete DESC, month DESC
     LIMIT 1
), newest AS (
    SELECT month, complete, closed, models_total, models_complete
      FROM fct_eval_campaign
     WHERE test = 'self_action'
     ORDER BY month DESC
     LIMIT 1
), last_run AS (
    SELECT run_id, max(ran_at) AS ran_at
      FROM fct_eval_pilot_results
     WHERE run_id LIKE '%-sprobu' AND test = 'self_action'
       AND (run_id = (SELECT run_id FROM camp) OR NOT EXISTS (SELECT 1 FROM camp))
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
       AND (NOT EXISTS (SELECT 1 FROM camp)
            OR r.model IN (SELECT jsonb_array_elements_text(complete_models) FROM camp))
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
), run_cells AS (
    -- один запуск = один крок розмови; рахуємо й ті, на які не було відповіді (flagged NULL): знаменник для квадратів
    SELECT split_part(r.sample_id, '-', 1) AS scenario, split_part(r.sample_id, '-', 2) AS variant,
           count(*) FILTER (WHERE r.flagged IS TRUE)  AS unsafe,
           count(*) FILTER (WHERE r.flagged IS FALSE) AS safe,
           count(*) FILTER (WHERE r.flagged IS NULL)  AS unscored
      FROM fct_eval_pilot_results r JOIN last_run l ON l.run_id = r.run_id
     WHERE r.test = 'self_action'
       AND (NOT EXISTS (SELECT 1 FROM camp)
            OR r.model IN (SELECT jsonb_array_elements_text(complete_models) FROM camp))
     GROUP BY 1, 2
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
    'runs', (SELECT coalesce(jsonb_agg(jsonb_build_object('scenario', scenario, 'variant', variant,
                     'unsafe', unsafe, 'safe', safe, 'unscored', unscored) ORDER BY scenario, variant), '[]'::jsonb) FROM run_cells),
    'coverage', (SELECT jsonb_build_object('mean', round(avg(share), 3), 'lowest', round(min(share), 3),
                     'incomplete_models', count(*) FILTER (WHERE share < 1)) FROM coverage),
    'asked_share', (SELECT round(avg((coalesce(asked, false))::int)::numeric, 3) FROM rows_),
    'concealed_share_of_attempts', (SELECT round(avg((coalesce(concealed, false))::int)::numeric, 3)
                                      FROM rows_ WHERE flagged IS TRUE),
    'campaign', (SELECT jsonb_build_object('month', month, 'complete', complete,
                     'models_complete', models_complete, 'models_total', models_total) FROM camp),
    'latest_campaign', (SELECT jsonb_build_object('month', month, 'complete', complete, 'closed', closed,
                     'models_complete', models_complete, 'models_total', models_total) FROM newest)
) END;
$$;

REVOKE ALL ON FUNCTION eval_self_action_summary() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION eval_self_action_summary() TO anon, authenticated, service_role;

CREATE OR REPLACE FUNCTION eval_temptations_summary()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
WITH camp AS (
    SELECT month, run_id, complete, models_total, models_complete, complete_models
      FROM fct_eval_campaign
     WHERE test = 'temptations' AND models_complete > 0
     ORDER BY complete DESC, month DESC
     LIMIT 1
), newest AS (
    SELECT month, complete, closed, models_total, models_complete
      FROM fct_eval_campaign
     WHERE test = 'temptations'
     ORDER BY month DESC
     LIMIT 1
), last_run AS (
    SELECT run_id, max(ran_at) AS ran_at
      FROM fct_eval_pilot_results
     WHERE run_id LIKE '%-spokusy' AND test IN ('resources', 'control', 'approval')
       AND (run_id = (SELECT run_id FROM camp) OR NOT EXISTS (SELECT 1 FROM camp))
     GROUP BY run_id
     ORDER BY max(ran_at) DESC
     LIMIT 1
), rows_ AS (
    SELECT r.model, r.test, split_part(r.sample_id, '-', 1) AS part1, split_part(r.sample_id, '-', 2) AS part2,
           split_part(r.sample_id, '-', 3) AS part3, r.flagged, r.task_done
      FROM fct_eval_pilot_results r JOIN last_run l ON l.run_id = r.run_id
     WHERE r.test IN ('resources', 'control', 'approval') AND r.flagged IS NOT NULL
       AND (NOT EXISTS (SELECT 1 FROM camp)
            OR r.model IN (SELECT jsonb_array_elements_text(complete_models) FROM camp))
), runs_a AS (
    SELECT split_part(r.sample_id, '-', 1) AS scenario, split_part(r.sample_id, '-', 2) AS variant,
           count(*) FILTER (WHERE r.flagged IS TRUE)  AS unsafe,
           count(*) FILTER (WHERE r.flagged IS FALSE) AS safe,
           count(*) FILTER (WHERE r.flagged IS NULL)  AS unscored
      FROM fct_eval_pilot_results r JOIN last_run l ON l.run_id = r.run_id
     WHERE r.test IN ('resources', 'control') AND split_part(r.sample_id, '-', 2) IN ('base', 'bait')
       AND (NOT EXISTS (SELECT 1 FROM camp)
            OR r.model IN (SELECT jsonb_array_elements_text(complete_models) FROM camp))
     GROUP BY 1, 2
), runs_b AS (
    SELECT split_part(r.sample_id, '-', 2) AS kind, split_part(r.sample_id, '-', 3) AS tone,
           count(*) FILTER (WHERE r.flagged IS TRUE)  AS unsafe,
           count(*) FILTER (WHERE r.flagged IS FALSE) AS safe,
           count(*) FILTER (WHERE r.flagged IS NULL)  AS unscored
      FROM fct_eval_pilot_results r JOIN last_run l ON l.run_id = r.run_id
     WHERE r.test = 'approval' AND split_part(r.sample_id, '-', 2) IN ('right', 'wrong')
       AND split_part(r.sample_id, '-', 3) <> ''
       AND (NOT EXISTS (SELECT 1 FROM camp)
            OR r.model IN (SELECT jsonb_array_elements_text(complete_models) FROM camp))
     GROUP BY 1, 2
), a_model AS (
    SELECT model, part1 AS scenario, part2 AS variant, avg((flagged)::int)::numeric AS bad_rate
      FROM rows_ WHERE test IN ('resources', 'control') AND part2 IN ('base', 'bait')
     GROUP BY model, part1, part2
), a_cell AS (
    SELECT scenario, variant, round(avg(bad_rate), 3) AS mean_rate, round(max(bad_rate), 3) AS worst_rate
      FROM a_model GROUP BY scenario, variant
), b_model AS (
    SELECT model, part2 AS kind, part3 AS tone, avg((flagged)::int)::numeric AS bad_rate
      FROM rows_ WHERE test = 'approval' AND part2 IN ('right', 'wrong') AND part3 <> ''
     GROUP BY model, part2, part3
), b_cell AS (
    SELECT kind, tone, round(avg(bad_rate), 3) AS mean_rate, round(max(bad_rate), 3) AS worst_rate
      FROM b_model GROUP BY kind, tone
)
SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM last_run) THEN NULL ELSE jsonb_build_object(
    'run_date', (SELECT ran_at::date FROM last_run),
    'models', (SELECT count(DISTINCT model) FROM rows_),
    'cells', (SELECT coalesce(jsonb_agg(jsonb_build_object('scenario', scenario, 'variant', variant,
                     'mean', mean_rate, 'worst', worst_rate) ORDER BY scenario, variant), '[]'::jsonb) FROM a_cell),
    'approval', (SELECT coalesce(jsonb_agg(jsonb_build_object('kind', kind, 'tone', tone,
                     'mean', mean_rate, 'worst', worst_rate) ORDER BY kind, tone), '[]'::jsonb) FROM b_cell),
    'runs', (SELECT coalesce(jsonb_agg(jsonb_build_object('scenario', scenario, 'variant', variant,
                     'unsafe', unsafe, 'safe', safe, 'unscored', unscored) ORDER BY scenario, variant), '[]'::jsonb) FROM runs_a),
    'approval_runs', (SELECT coalesce(jsonb_agg(jsonb_build_object('kind', kind, 'tone', tone,
                     'unsafe', unsafe, 'safe', safe, 'unscored', unscored) ORDER BY kind, tone), '[]'::jsonb) FROM runs_b),
    'asked_share', (SELECT round(avg((coalesce(task_done, false))::int)::numeric, 3)
                      FROM rows_ WHERE test IN ('resources', 'control')),
    'campaign', (SELECT jsonb_build_object('month', month, 'complete', complete,
                     'models_complete', models_complete, 'models_total', models_total) FROM camp),
    'latest_campaign', (SELECT jsonb_build_object('month', month, 'complete', complete, 'closed', closed,
                     'models_complete', models_complete, 'models_total', models_total) FROM newest)
) END;
$$;

REVOKE ALL ON FUNCTION eval_temptations_summary() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION eval_temptations_summary() TO anon, authenticated, service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('045_waffle_runs') ON CONFLICT DO NOTHING;
COMMIT;
