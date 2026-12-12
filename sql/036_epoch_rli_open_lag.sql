-- =====================================================================
-- 036_epoch_rli_open_lag.sql
-- Remote Labor Index і відставання моделей з відкритими вагами з архіву Epoch AI
-- (collectors/epoch_extra.py). Лише реєстрація джерела й показників. Ідемпотентно. Потрібна 001.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('epoch_extra', 'collectors/epoch_extra.py', 'fct_metric_values', 'file', 24,
   'Epoch AI benchmark_data.zip (CC BY 4.0): RLI і ECI за групою доступу')
ON CONFLICT (source) DO NOTHING;

INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def, unit,
                         source, frequency, method_version, description) VALUES
  ('rli_frontier', 'Remote Labor Index: найкраща частка повністю виконаних проєктів',
   'Remote Labor Index, best automation rate', 'ratio',
   'проєкти, результат яких оцінено не гірше за людський (найкраща модель на дату)',
   'усі проєкти набору Remote Labor Index', '%',
   'Remote Labor Index (Scale AI, CAIS) via Epoch AI (CC BY 4.0)', 'irregular', 'v1',
   'Точка - дата випуску моделі, що встановила рекорд. Це частка проєктів набору, а не всієї людської праці.'),
  ('open_weight_lag_days', 'Відставання моделей з відкритими вагами від закритих (ECI)',
   'Open-weight lag behind closed models (ECI)', 'level',
   'днів від першої закритої моделі з не меншим ECI до нового рекорду відкритої', NULL, 'days',
   'Epoch AI, Capabilities & benchmarking (CC BY 4.0)', 'irregular', 'v1',
   'Точкові оцінки ECI без урахування довірчих інтервалів. Загальні здібності, не лише кібер.')
ON CONFLICT (metric_id) DO UPDATE SET
   name_ua = EXCLUDED.name_ua, name_en = EXCLUDED.name_en, kind = EXCLUDED.kind,
   numerator_def = EXCLUDED.numerator_def, denominator_def = EXCLUDED.denominator_def,
   unit = EXCLUDED.unit, source = EXCLUDED.source, frequency = EXCLUDED.frequency,
   description = EXCLUDED.description;

INSERT INTO ops_schema_migrations (version) VALUES ('036_epoch_rli_open_lag') ON CONFLICT DO NOTHING;
COMMIT;
