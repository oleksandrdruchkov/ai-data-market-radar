-- =====================================================================
-- 047_honeytokens.sql
-- «Пастка»: медові токени. Приманка - випадковий шлях (адреса, яку кладуть у фальшивий .env чи старий коміт); коли
-- хтось її відкриває, Edge Function `honeytoken` записує спрацювання. Сторінка бачить лише лічильники.
-- 1) dim_honeytokens: приманки (токен, публічна назва, приватна примітка, де покладено). Закрита таблиця.
-- 2) fct_honeytoken_hits: спрацювання. Приватний журнал безпеки власника: IP (щоб знати, хто лізе), країна, тип
--    клієнта, User-Agent, запитаний шлях. Закрита таблиця (персональні дані за GDPR, законний інтерес: захист
--    власної системи). Строк зберігання 90 діб: старі записи видаляє сама honeytoken_record() (раз на ~50 викликів).
-- 3) honeytoken_record(): запис спрацювання. Лише service_role (його має Edge Function). Невідомі токени не пишуться;
--    повтор того самого IP за 10 хвилин ігнорується; не більше 5000 записів на токен за добу (захист від засмічення).
-- 4) honeytoken_summary(): публічне зведення для сторінки: лічильники по приманках, типи клієнтів і країни. Без
--    токенів, без IP, без User-Agent. NULL, якщо активних приманок немає.
-- Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE TABLE IF NOT EXISTS dim_honeytokens (
    token       text        PRIMARY KEY CHECK (length(token) >= 16 AND token ~ '^[A-Za-z0-9_-]+$'),
    label       text        NOT NULL,                        -- публічна назва для сторінки
    placed_at   text,                                        -- приватно: де саме покладено приманку
    active      boolean     NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS fct_honeytoken_hits (
    id          bigserial   PRIMARY KEY,
    token       text        NOT NULL REFERENCES dim_honeytokens (token) ON DELETE CASCADE,
    hit_at      timestamptz NOT NULL DEFAULT now(),
    method      text,
    country     text,                                        -- двобуквений код, якщо відомий
    ua_kind     text        NOT NULL DEFAULT 'other',        -- browser | curl | python | go | node | scanner | none | other
    ua_raw      text,                                        -- обрізаний (160), лише для власника
    ip          text,                                        -- лише для власника; на сторінку не потрапляє
    path        text                                         -- запитаний шлях (обрізаний), лише для власника
);
CREATE INDEX IF NOT EXISTS fct_honeytoken_hits_token_time ON fct_honeytoken_hits (token, hit_at DESC);
CREATE INDEX IF NOT EXISTS fct_honeytoken_hits_time ON fct_honeytoken_hits (hit_at);

ALTER TABLE dim_honeytokens    ENABLE ROW LEVEL SECURITY;
ALTER TABLE fct_honeytoken_hits ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE r text; t text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            FOREACH t IN ARRAY ARRAY['dim_honeytokens', 'fct_honeytoken_hits'] LOOP
                EXECUTE format('REVOKE ALL ON %I FROM %I', t, r);
            END LOOP;
            EXECUTE format('REVOKE ALL ON SEQUENCE fct_honeytoken_hits_id_seq FROM %I', r);
        END IF;
    END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- Запис спрацювання (викликає лише Edge Function з ключем service_role)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION honeytoken_record(p_token text, p_method text, p_country text, p_ua_kind text,
                                             p_ua_raw text, p_ip text, p_path text)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    kind text := CASE WHEN p_ua_kind IN ('browser', 'curl', 'python', 'go', 'node', 'scanner', 'none') THEN p_ua_kind ELSE 'other' END;
    country text := CASE WHEN p_country ~ '^[A-Za-z]{2}$' THEN upper(p_country) ELSE NULL END;
    ipv text;
BEGIN
    BEGIN
        ipv := host(p_ip::inet);                              -- лише справжня IP-адреса; сміття не пишемо
    EXCEPTION WHEN others THEN
        ipv := NULL;
    END;
    IF p_token IS NULL OR NOT EXISTS (SELECT 1 FROM dim_honeytokens WHERE token = p_token AND active) THEN
        RETURN false;                                         -- невідомий чи вимкнений токен не пишемо
    END IF;
    IF random() < 0.02 THEN
        DELETE FROM fct_honeytoken_hits WHERE hit_at < now() - interval '90 days';   -- строк зберігання
    END IF;
    IF ipv IS NOT NULL AND EXISTS (
        SELECT 1 FROM fct_honeytoken_hits
         WHERE token = p_token AND ip = ipv AND hit_at > now() - interval '10 minutes') THEN
        RETURN false;                                         -- той самий відвідувач щойно був
    END IF;
    IF (SELECT count(*) FROM fct_honeytoken_hits WHERE token = p_token AND hit_at > now() - interval '1 day') >= 5000 THEN
        RETURN false;                                         -- не даємо засмітити таблицю
    END IF;
    INSERT INTO fct_honeytoken_hits (token, method, country, ua_kind, ua_raw, ip, path)
    VALUES (p_token, left(p_method, 10), country, kind, left(p_ua_raw, 160), ipv, left(p_path, 200));
    RETURN true;
END;
$$;

REVOKE ALL ON FUNCTION honeytoken_record(text, text, text, text, text, text, text) FROM PUBLIC;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION honeytoken_record(text, text, text, text, text, text, text) FROM anon, authenticated;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION honeytoken_record(text, text, text, text, text, text, text) TO service_role;
    END IF;
END $$;

-- ---------------------------------------------------------------------
-- Публічне зведення для сторінки
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION honeytoken_summary()
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
WITH tk AS (
    SELECT token, label, created_at FROM dim_honeytokens WHERE active
), per AS (
    SELECT t.label, t.created_at,
           count(h.id) AS hits,
           count(h.id) FILTER (WHERE h.hit_at > now() - interval '7 days') AS hits_7d,
           max(h.hit_at) AS last_hit
      FROM tk t LEFT JOIN fct_honeytoken_hits h ON h.token = t.token
     GROUP BY t.token, t.label, t.created_at
), kinds AS (
    SELECT h.ua_kind AS kind, count(*) AS n
      FROM fct_honeytoken_hits h JOIN tk ON tk.token = h.token GROUP BY h.ua_kind
), countries AS (
    SELECT h.country, count(*) AS n
      FROM fct_honeytoken_hits h JOIN tk ON tk.token = h.token
     WHERE h.country IS NOT NULL GROUP BY h.country ORDER BY count(*) DESC, h.country LIMIT 5
)
SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM tk) THEN NULL ELSE jsonb_build_object(
    'since', (SELECT min(created_at)::date FROM tk),
    'baits', (SELECT coalesce(jsonb_agg(jsonb_build_object('label', label, 'hits', hits, 'hits_7d', hits_7d,
                     'last_hit', last_hit::date) ORDER BY created_at, label), '[]'::jsonb) FROM per),
    'kinds', (SELECT coalesce(jsonb_agg(jsonb_build_object('kind', kind, 'n', n) ORDER BY n DESC, kind), '[]'::jsonb) FROM kinds),
    'countries', (SELECT coalesce(jsonb_agg(jsonb_build_object('country', country, 'n', n) ORDER BY n DESC, country), '[]'::jsonb) FROM countries)
) END;
$$;

REVOKE ALL ON FUNCTION honeytoken_summary() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION honeytoken_summary() TO anon, authenticated, service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('047_honeytokens') ON CONFLICT DO NOTHING;
COMMIT;
