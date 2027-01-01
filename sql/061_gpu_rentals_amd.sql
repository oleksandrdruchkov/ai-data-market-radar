-- =====================================================================
-- 061_gpu_rentals_amd.sql
-- Ціни оренди GPU AMD (MI300X; MI355X поки має менше 5 провайдерів) поруч із NVIDIA. Пише collectors/gpu_rentals.py. Ідемпотентно.
-- =====================================================================
BEGIN;

INSERT INTO dim_metrics (metric_id, name_ua, name_en, kind, numerator_def, denominator_def,
                         unit, source, frequency, topic, description) VALUES
  ('gpu_rent_mi300x', 'Оренда AMD MI300X (на вимогу)', 'AMD MI300X on-demand rental price', 'level', 'медіана провайдерів, MI300X', NULL, 'USD/GPU-hour', 'gpurentalprices.com (CC BY 4.0)', 'daily', 'bubble', 'numerator = кількість провайдерів. Ціни з прайс-листів, а не фактичні угоди; зміна складу провайдерів може зсувати ряд.')
ON CONFLICT (metric_id) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('061_gpu_rentals_amd') ON CONFLICT DO NOTHING;
COMMIT;
