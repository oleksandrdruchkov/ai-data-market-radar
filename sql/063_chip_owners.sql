-- =====================================================================
-- 063_chip_owners.sql
-- Власники чипів ШІ наростаючим підсумком (collectors/chip_owners.py). Ідемпотентно.
-- =====================================================================
BEGIN;

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('chip_owners', 'collectors/chip_owners.py', 'fct_metric_values', 'file', 24,
   'Epoch AI ai_chip_owners_cumulative_by_designer.csv (CC BY 4.0): власники чипів ШІ')
ON CONFLICT (source) DO NOTHING;

INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def, unit,
                         source, frequency, method_version, description)
SELECT 'chips_' || k.id || '_own_' || o.id,
       'Чипи ШІ у власності, ' || o.ua || ' (' || k.ua || ')',
       'AI chips owned, ' || o.en || ' (' || k.en || ')',
       'stock', 'медіанна оцінка, наростаючий підсумок з 2022 року', NULL, k.unit,
       'Epoch AI, Data on AI Chip Owners (CC BY 4.0)', 'quarterly', 'v1',
       'Оцінка; дата точки - кінець кварталу. is_estimate = частину значень перенесено з минулого кварталу.'
FROM (VALUES ('google','Google','Google'), ('microsoft','Microsoft','Microsoft'), ('amazon','Amazon','Amazon'),
             ('meta','Meta','Meta'), ('oracle','Oracle','Oracle'), ('coreweave','CoreWeave','CoreWeave'),
             ('xai','xAI','xAI'), ('china','Китай','China'),
             ('china_smuggled','Китай (в обхід експортного контролю)','China (outside export controls)'),
             ('other','інші','other')) AS o(id, ua, en),
     (VALUES ('h100e', 'еквіваленти H100', 'H100 equivalents', 'H100e'),
             ('units', 'штуки', 'units', 'chips')) AS k(id, ua, en, unit)
ON CONFLICT (metric_id) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('063_chip_owners') ON CONFLICT DO NOTHING;
COMMIT;
