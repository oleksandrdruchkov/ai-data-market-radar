-- =====================================================================
-- 039_free_models_recent.sql
-- Нові безкоштовні моделі для сторінки (sql/038): функція віддає лише публічні дані каталогів постачальників
-- (назва, джерело, дата появи). Таблиця dim_free_models лишається закритою; функція SECURITY DEFINER.
-- «Нова» = зʼявилась після першого дня обліку (перший запуск збирача записує весь каталог як базу,
-- тож його не видно як «нове»). Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE OR REPLACE FUNCTION free_models_recent(p_days integer DEFAULT 30)
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
WITH base AS (SELECT min(first_seen) AS day FROM dim_free_models),
recent AS (
    SELECT source, model_id, name, free_kind, context_length, supports_tools, first_seen
      FROM dim_free_models, base
     WHERE active AND first_seen > base.day
       AND first_seen >= current_date - GREATEST(COALESCE(p_days, 30), 1)
     ORDER BY first_seen DESC, source, model_id
     LIMIT 40
)
SELECT CASE WHEN (SELECT day FROM base) IS NULL THEN NULL ELSE jsonb_build_object(
    'tracked_since', (SELECT day FROM base),
    'active_total', (SELECT count(*) FROM dim_free_models WHERE active),
    'items', (SELECT coalesce(jsonb_agg(jsonb_build_object('source', source, 'model_id', model_id, 'name', name,
                     'free_kind', free_kind, 'context_length', context_length,
                     'supports_tools', supports_tools, 'first_seen', first_seen)), '[]'::jsonb) FROM recent)
) END;
$$;

REVOKE ALL ON FUNCTION free_models_recent(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION free_models_recent(integer) TO anon, authenticated, service_role;

INSERT INTO ops_schema_migrations (version) VALUES ('039_free_models_recent') ON CONFLICT DO NOTHING;
COMMIT;
