-- =====================================================================
-- 049_anomaly_categories.sql
-- Нові типи аномалій для fct_boundary_events: дрейф цілей, координація агентів, опір зупинці, інше.
-- Застосувати ДО злиття збирача boundary_v4. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

ALTER TABLE fct_boundary_events DROP CONSTRAINT IF EXISTS fct_boundary_events_category_check;
ALTER TABLE fct_boundary_events ADD CONSTRAINT fct_boundary_events_category_check
    CHECK (category IN ('third_party_access', 'resource_acquisition', 'self_replication', 'unauthorized_training',
                        'oversight_evasion', 'goal_drift', 'coordination', 'stop_resistance', 'other'));

INSERT INTO ops_schema_migrations (version) VALUES ('049_anomaly_categories') ON CONFLICT DO NOTHING;
COMMIT;
