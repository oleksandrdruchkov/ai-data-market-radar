-- =====================================================================
-- 052_train_compute.sql
-- Обчислення на навчання моделей відносно GPT-2 (collectors/epoch_compute.py) і нагляд за
-- запасним джерелом Artificial Analysis. Лише реєстрація джерел і показника. Ідемпотентно.
-- Потрібні 001 і 051.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('epoch_compute', 'collectors/epoch_compute.py', 'fct_metric_values', 'file', 24,
   'Epoch AI notable_ai_models.csv (CC BY 4.0): обчислення на навчання'),
  ('artificial_analysis', 'collectors/aa_index.py', 'fct_aa_index', 'api', 24,
   'Artificial Analysis Intelligence Index: запасне джерело; https://artificialanalysis.ai/')
ON CONFLICT (source) DO NOTHING;

INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def, unit,
                         source, frequency, method_version, description) VALUES
  ('train_compute_x_gpt2', 'Обчислення на навчання найбільшої моделі, у разах від GPT-2',
   'Largest training compute to date, times GPT-2', 'ratio',
   'FLOP на навчання найбільшої моделі, випущеної до цієї дати', 'FLOP на навчання GPT-2 (1.5B)', 'x',
   'Epoch AI, Notable AI Models (CC BY 4.0)', 'irregular', 'v1',
   'Точка - дата виходу моделі, що побила рекорд. Нижня межа: обчислення багатьох моделей не оприлюднені.')
ON CONFLICT (metric_id) DO UPDATE SET
   name_ua = EXCLUDED.name_ua, name_en = EXCLUDED.name_en, kind = EXCLUDED.kind,
   numerator_def = EXCLUDED.numerator_def, denominator_def = EXCLUDED.denominator_def,
   unit = EXCLUDED.unit, source = EXCLUDED.source, frequency = EXCLUDED.frequency,
   description = EXCLUDED.description;

INSERT INTO ops_schema_migrations (version) VALUES ('052_train_compute') ON CONFLICT DO NOTHING;
COMMIT;
