-- =====================================================================
-- 059_gpu_rentals.sql
-- Ціни оренди GPU для індексу крихкості (поки не входять у бал: історія коротка).
-- Значення пише collectors/gpu_rentals.py. Ідемпотентно.
-- =====================================================================
BEGIN;

INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def,
                         unit, source, frequency, topic, description) VALUES
  ('gpu_rent_h100', 'Оренда H100 (на вимогу)', 'H100 on-demand rental price', 'level', 'медіана провайдерів, H100 SXM та невказаний варіант', NULL, 'USD/GPU-hour', 'gpurentalprices.com (CC BY 4.0)', 'daily', 'bubble', 'numerator = кількість провайдерів. Ціни з прайс-листів, а не фактичні угоди; зміна складу провайдерів може зсувати ряд.'),
  ('gpu_rent_h200', 'Оренда H200 (на вимогу)', 'H200 on-demand rental price', 'level', 'медіана провайдерів, H200', NULL, 'USD/GPU-hour', 'gpurentalprices.com (CC BY 4.0)', 'daily', 'bubble', 'numerator = кількість провайдерів. Ціни з прайс-листів, а не фактичні угоди; зміна складу провайдерів може зсувати ряд.'),
  ('gpu_rent_b200', 'Оренда B200 (на вимогу)', 'B200 on-demand rental price', 'level', 'медіана провайдерів, B200', NULL, 'USD/GPU-hour', 'gpurentalprices.com (CC BY 4.0)', 'daily', 'bubble', 'numerator = кількість провайдерів. Ціни з прайс-листів, а не фактичні угоди; зміна складу провайдерів може зсувати ряд.'),
  ('gpu_rent_b300', 'Оренда B300 (на вимогу)', 'B300 on-demand rental price', 'level', 'медіана провайдерів, B300', NULL, 'USD/GPU-hour', 'gpurentalprices.com (CC BY 4.0)', 'daily', 'bubble', 'numerator = кількість провайдерів. Ціни з прайс-листів, а не фактичні угоди; зміна складу провайдерів може зсувати ряд.'),
  ('gpu_premium_b200_h100', 'Премія B200 над H100', 'B200 / H100 rental price ratio', 'ratio', 'медіана відношень B200/H100', 'ціна H100 того самого провайдера', 'ratio', 'gpurentalprices.com (CC BY 4.0)', 'daily', 'bubble', 'numerator = кількість провайдерів. Ціни з прайс-листів, а не фактичні угоди; зміна складу провайдерів може зсувати ряд.')
ON CONFLICT (metric_id) DO NOTHING;

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('gpu_rentals', 'collectors/gpu_rentals.py', 'fct_metric_values', 'file', 24,
   'Щоденні JSON-знімки з GitHub без ключа, CC BY 4.0')
ON CONFLICT (source) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('059_gpu_rentals') ON CONFLICT DO NOTHING;
COMMIT;
