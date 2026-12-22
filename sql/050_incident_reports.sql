-- =====================================================================
-- 050_incident_reports.sql
-- Повідомлення медіа про аномалії моделей ШІ (collectors/news_reports.py).
-- Статуси: unconfirmed -> confirmed (є підтверджений запис fct_boundary_events про той самий випадок)
--                      -> refuted   (аргументоване спростування).  Записи не видаляються.
-- Тексти статей не зберігаються: лише наше одне речення, видання, заголовок і посилання.
-- Ідемпотентно. Потрібні 001, 033, 049.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE TABLE IF NOT EXISTS fct_incident_reports (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    report_key          text NOT NULL UNIQUE,
    developer           text NOT NULL,
    model_name          text NOT NULL,
    category            text NOT NULL CHECK (category IN ('third_party_access', 'resource_acquisition',
                            'self_replication', 'unauthorized_training', 'oversight_evasion', 'goal_drift',
                            'coordination', 'stop_resistance', 'other')),
    summary_ua          text NOT NULL,
    first_reported      date NOT NULL,
    status              text NOT NULL DEFAULT 'unconfirmed'
                        CHECK (status IN ('unconfirmed', 'confirmed', 'refuted')),
    developer_denies    boolean NOT NULL DEFAULT false,
    links               jsonb NOT NULL DEFAULT '[]',
    status_log          jsonb NOT NULL DEFAULT '[]',
    confirmed_event_id  bigint REFERENCES fct_boundary_events(id) ON DELETE SET NULL,
    created_at          timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE fct_incident_reports ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS read_all ON fct_incident_reports;
CREATE POLICY read_all ON fct_incident_reports FOR SELECT TO anon, authenticated USING (true);

INSERT INTO ops_sources (source, collector, fact_table, collection_method, expected_every_hours, notes) VALUES
  ('news_reports', 'collectors/news_reports.py', 'fct_incident_reports', 'scrape', 24,
   'Повідомлення медіа про аномалії моделей (The Next Web, TechCrunch); статус «непідтверджено» до першоджерела')
ON CONFLICT (source) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('050_incident_reports') ON CONFLICT DO NOTHING;
COMMIT;
