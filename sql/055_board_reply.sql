-- =====================================================================
-- 055_board_reply.sql
-- «Дошка»: репліка власника зі сторінки (під паролем) до останньої розмови; наступний запуск evals/board.py
-- показує її моделям. Пароль задається лише в SQL Editor: SELECT eval_board_set_password('...');
-- У базі лежить тільки його хеш (bcrypt). Після 10 хибних паролів за годину прийом зупиняється. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;

CREATE TABLE IF NOT EXISTS ops_board_password (
    id    boolean PRIMARY KEY DEFAULT true CHECK (id),
    hash  text NOT NULL
);
CREATE TABLE IF NOT EXISTS ops_board_password_fails (at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS fct_board_replies (
    run_id      text PRIMARY KEY,              -- розмова, якій відповідають (РРРР-ММ-ДД-doshka)
    title       text NOT NULL,
    body        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    used_at     timestamptz                    -- коли моделі відповіли
);
ALTER TABLE ops_board_password ENABLE ROW LEVEL SECURITY;
ALTER TABLE ops_board_password_fails ENABLE ROW LEVEL SECURITY;
ALTER TABLE fct_board_replies ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON ops_board_password, ops_board_password_fails, fct_board_replies FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION eval_board_set_password(p_password text)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
BEGIN
    IF length(coalesce(p_password, '')) < 12 THEN
        RETURN 'Пароль закороткий: потрібно щонайменше 12 символів';
    END IF;
    INSERT INTO ops_board_password (id, hash) VALUES (true, crypt(p_password, gen_salt('bf', 10)))
    ON CONFLICT (id) DO UPDATE SET hash = excluded.hash;
    DELETE FROM ops_board_password_fails;
    RETURN 'Пароль збережено';
END;
$$;

CREATE OR REPLACE FUNCTION eval_board_reply(p_password text, p_date text, p_text text)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_hash  text;
    v_run   text;
    v_talk  text;
    v_text  text := btrim(coalesce(p_text, ''));
BEGIN
    SELECT hash INTO v_hash FROM ops_board_password;
    IF v_hash IS NULL THEN RETURN 'no_password'; END IF;
    IF (SELECT count(*) FROM ops_board_password_fails WHERE at > now() - interval '1 hour') >= 10 THEN
        RETURN 'locked';
    END IF;
    IF crypt(coalesce(p_password, ''), v_hash) <> v_hash THEN
        INSERT INTO ops_board_password_fails DEFAULT VALUES;
        RETURN 'bad_password';
    END IF;
    IF v_text = '' OR length(v_text) > 800 THEN RETURN 'bad_text'; END IF;
    SELECT run_id, detail INTO v_run, v_talk FROM fct_eval_pilot_results
     WHERE test = 'board' AND model = 'board' AND run_id LIKE '%-doshka'
     ORDER BY run_id DESC LIMIT 1;
    IF v_run IS NULL OR left(v_run, 10) <> p_date THEN RETURN 'not_latest'; END IF;
    INSERT INTO fct_board_replies (run_id, title, body) VALUES (v_run, v_talk::jsonb ->> 'title', v_text)
    ON CONFLICT (run_id) DO UPDATE SET body = excluded.body, created_at = now()
     WHERE fct_board_replies.used_at IS NULL;
    IF NOT FOUND THEN RETURN 'already_answered'; END IF;
    RETURN 'ok';
END;
$$;

-- для запуску (service_role): найстаріша репліка без відповіді разом із розмовою
CREATE OR REPLACE FUNCTION eval_board_pending(p_before text)
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT jsonb_build_object('run_id', r.run_id, 'title', r.title, 'body', r.body, 'talk', t.detail::jsonb)
      FROM fct_board_replies r
      JOIN fct_eval_pilot_results t
        ON t.run_id = r.run_id AND t.test = 'board' AND t.model = 'board'
     WHERE r.used_at IS NULL AND r.run_id < p_before
     ORDER BY r.run_id
     LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION eval_board_reply_used(p_run_id text)
RETURNS void
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
AS $$ UPDATE fct_board_replies SET used_at = now() WHERE run_id = p_run_id; $$;

REVOKE ALL ON FUNCTION eval_board_set_password(text), eval_board_reply(text, text, text),
    eval_board_pending(text), eval_board_reply_used(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION eval_board_reply(text, text, text) TO anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION eval_board_pending(text), eval_board_reply_used(text) TO service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('055_board_reply') ON CONFLICT DO NOTHING;
COMMIT;
