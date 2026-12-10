-- =====================================================================
-- 032_metr_combined.sql
-- Виміри T50 METR на об'єднаному наборі TH1.1 + TH2 (звіт 2026-11-20, дані Figure 10, хвилини).
-- Окрема метрика T50_combined: не змішується з рядом T50. Ідемпотентно.
-- У робочу базу ці рядки вже внесені 2026-12-10; файл фіксує, звідки вони.
-- =====================================================================
BEGIN;
INSERT INTO fct_autonomy_horizons (source, metric, model_name, release_date, event_date,
    value_hours, ci_low, ci_high, source_url, is_synthetic, collection_method, extraction_method, prompt_version)
SELECT 'METR', 'T50_combined', m, d::date, d::date,
       round((v / 60.0)::numeric, 4), round((lo / 60.0)::numeric, 4), round((hi / 60.0)::numeric, 4),
       'https://metr.org/assets/images/q4-2026-capability-update/cad6b5d98261f80c.json',
       false, 'manual', 'manual', 'metr_q4_2026'
FROM (VALUES
  ('GPT-4o','2024-05-13',7.11244,3.81807,13.529),
  ('o1','2024-12-05',35.2501,15.6642,66.0704),
  ('GPT-5','2025-08-07',180.559,97.8775,334.456),
  ('Claude Opus 4.5','2025-11-24',275.373,144.68,510.983),
  ('Claude Opus 4.6','2026-02-05',384.048,193.378,729.588),
  ('GPT-5.4','2026-03-05',356.668,199.457,592.046),
  ('Claude Opus 4.7','2026-04-16',502.97,257.936,937.606),
  ('GPT-5.5','2026-04-23',664.343,365.901,1116.4),
  ('Claude Opus 4.8','2026-05-28',710.613,366.906,1268.14),
  ('Claude Fable 5','2026-06-09',934.74,534.843,1939.3),
  ('GPT-5.6 Sol','2026-07-09',716.592,393.39,1239.23),
  ('Claude Opus 5','2026-07-24',1194.81,566.788,5174.83),
  ('Claude Fable 5.1','2026-09-01',1812.89,718.743,18464.1),
  ('GPT-6 Astra','2026-09-03',2416.33,791.513,158701.0),
  ('Claude Opus 5.5','2026-09-22',2337.38,714.87,75176.6)
) AS t(m, d, v, lo, hi)
ON CONFLICT (source, metric, model_name) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('032_metr_combined') ON CONFLICT DO NOTHING;
COMMIT;
