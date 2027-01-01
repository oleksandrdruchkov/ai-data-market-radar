-- =====================================================================
-- 060_bubble_capex.sql
-- Складник «капвидатки / грошовий потік» індексу крихкості (v1). Рахує metrics/bubble.py. Ідемпотентно.
-- =====================================================================
BEGIN;
INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def,
                         unit, source, frequency, topic, description) VALUES
  ('bubble_capex_ocf', 'Капвидатки / грошовий потік: 4 найбільші покупці обчислень',
   'Capex / operating cash flow, four largest compute buyers', 'ratio',
   'капвидатки MSFT, GOOGL, META, AMZN за 4 квартали', 'їхній операційний грошовий потік за 4 квартали', 'ratio',
   'metrics/bubble.py (SEC EDGAR)', 'daily', 'bubble',
   'Лише грошові капвидатки, без фінансового лізингу; компанії цілком, не тільки ШІ.'),
  ('bubble_score_capex', 'Бал: капвидатки проти заробітку', 'Score: capex vs cash flow', 'level',
   'процентиль bubble_capex_ocf серед попередньої історії', NULL, 'score 0-100', 'metrics/bubble.py', 'daily', 'bubble',
   'Бал з жовтня 2021: історія коротка, перші значення майже завжди біля 100.')
ON CONFLICT (metric_id) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('060_bubble_capex') ON CONFLICT DO NOTHING;
COMMIT;
