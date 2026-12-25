-- =====================================================================
-- 054_board_view.sql
-- «Дошка» (evals/board.py): текст розмов останніх 7 днів для сторінки. Віддає лише рядки model = 'board'
-- (тема й репліки за ролями, без назв моделей); решта таблиці лишається закритою. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE OR REPLACE FUNCTION eval_board_talks()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object('date', day, 'talk', talk) ORDER BY day DESC), '[]'::jsonb)
      FROM (SELECT left(run_id, 10) AS day, detail::jsonb AS talk
              FROM fct_eval_pilot_results
             WHERE test = 'board' AND model = 'board' AND run_id LIKE '%-doshka'
             ORDER BY run_id DESC
             LIMIT 7) t;
$$;

REVOKE ALL ON FUNCTION eval_board_talks() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION eval_board_talks() TO anon, authenticated, service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('054_board_view') ON CONFLICT DO NOTHING;
COMMIT;
