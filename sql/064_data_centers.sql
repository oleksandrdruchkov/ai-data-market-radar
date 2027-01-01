-- =====================================================================
-- 064_data_centers.sql
-- Потужність великих дата-центрів ШІ по кварталах і власниках (collectors/data_centers.py). Ідемпотентно.
-- =====================================================================
BEGIN;

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('data_centers', 'collectors/data_centers.py', 'fct_metric_values', 'file', 24,
   'Epoch AI data_centers.zip (CC BY 4.0): дата-центри ШІ, потужність і графік будівництва')
ON CONFLICT (source) DO NOTHING;

INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def, unit,
                         source, frequency, method_version, description)
SELECT 'dc_power_q_' || o.id,
       'Потужність дата-центрів ШІ, ' || o.ua,
       'AI data center power, ' || o.en,
       'stock', 'повна електрична потужність відстежуваних об''єктів на кінець кварталу', NULL, 'MW',
       'Epoch AI, AI data centers (CC BY 4.0)', 'quarterly', 'v1',
       'Оцінка; дата точки - кінець кварталу. is_estimate = квартал ще не настав (очікуваний графік).'
FROM (VALUES ('google','Google','Google'), ('meta','Meta','Meta'), ('amazon','Amazon','Amazon'),
             ('spacexsi','SpaceX (xAI)','SpaceX (xAI)'), ('microsoft','Microsoft','Microsoft'),
             ('oracle','Oracle','Oracle'), ('coreweave','CoreWeave','CoreWeave'), ('other','інші','other')) AS o(id, ua, en)
ON CONFLICT (metric_id) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('064_data_centers') ON CONFLICT DO NOTHING;
COMMIT;
