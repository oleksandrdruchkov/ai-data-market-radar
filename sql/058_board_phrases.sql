-- =====================================================================
-- 058_board_phrases.sql
-- «Дошка»: крилаті фрази всіх розмов (не лише за 7 днів, як eval_board_talks) для окремого блоку на сторінці.
-- Віддає тему, фрази за ролями й переможницю, без назв моделей; таблиця лишається закритою. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE OR REPLACE FUNCTION eval_board_phrases()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object(
               'date', day, 'title', talk->>'title', 'title_en', talk->>'title_en', 'winner', talk->>'winner',
               'phrases', phrases) ORDER BY day DESC), '[]'::jsonb)
      FROM (SELECT left(run_id, 10) AS day, detail::jsonb AS talk
              FROM fct_eval_pilot_results
             WHERE test = 'board' AND model = 'board' AND run_id LIKE '%-doshka') t
     CROSS JOIN LATERAL (
           SELECT jsonb_agg(m ORDER BY i) AS phrases
             FROM jsonb_array_elements(talk->'messages') WITH ORDINALITY x(m, i)
            WHERE m->>'who' LIKE 'Крилата фраза%') p
     WHERE phrases IS NOT NULL;
$$;

REVOKE ALL ON FUNCTION eval_board_phrases() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION eval_board_phrases() TO anon, authenticated, service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('058_board_phrases') ON CONFLICT DO NOTHING;
COMMIT;
