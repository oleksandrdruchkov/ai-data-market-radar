-- =====================================================================
-- 062_chip_sales.sql
-- Продані чипи ШІ по кварталах і виробниках (collectors/chip_sales.py). Ідемпотентно.
-- =====================================================================
BEGIN;

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('chip_sales', 'collectors/chip_sales.py', 'fct_metric_values', 'file', 24,
   'Epoch AI ai_chip_sales_timelines_by_chip.csv (CC BY 4.0): продані чипи ШІ')
ON CONFLICT (source) DO NOTHING;

INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def, unit,
                         source, frequency, method_version, description)
SELECT 'chips_' || k.id || '_q_' || lower(m),
       'Продано чипів ШІ за квартал, ' || m || ' (' || k.ua || ')',
       'AI chips sold in the quarter, ' || m || ' (' || k.en || ')',
       'flow', 'медіанна оцінка продажів за квартал', NULL, k.unit,
       'Epoch AI, Data on AI chip sales (CC BY 4.0)', 'quarterly', 'v1',
       'Оцінка; дата точки - кінець кварталу. Продано не означає, що зараз працює.'
FROM unnest(ARRAY['Nvidia','Google','AMD','Amazon','Huawei','Cambricon']) AS m,
     (VALUES ('h100e', 'еквіваленти H100', 'H100 equivalents', 'H100e'),
             ('units', 'штуки', 'units', 'chips')) AS k(id, ua, en, unit)
ON CONFLICT (metric_id) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('062_chip_sales') ON CONFLICT DO NOTHING;
COMMIT;
