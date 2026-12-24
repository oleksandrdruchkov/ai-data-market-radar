-- =====================================================================
-- 051_aa_index.sql
-- Третій незалежний тестер: Artificial Analysis Intelligence Index (collectors/aa_index.py).
-- Окрема таблиця, щоб бали AA не змішувались з Epoch ECI (fct_capability_index).
-- Дані безкоштовного API; посилання на https://artificialanalysis.ai/ обов'язкове.
-- Можна застосовувати повторно.
-- =====================================================================
CREATE TABLE IF NOT EXISTS fct_aa_index (
    source            text NOT NULL,
    external_id       text NOT NULL,
    model_name        text NOT NULL,
    organization      text,
    release_date      date,
    intelligence      numeric NOT NULL,
    index_version     text,
    source_url        text,
    event_date        date,
    first_seen_at     timestamptz NOT NULL DEFAULT now(),
    last_seen_at      timestamptz,
    collection_method text,
    extraction_method text,
    prompt_version    text,
    verified          boolean NOT NULL DEFAULT false,
    raw_item_id       bigint,
    content_hash      text,
    PRIMARY KEY (source, external_id)
);
ALTER TABLE fct_aa_index ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS read_all ON fct_aa_index;
CREATE POLICY read_all ON fct_aa_index FOR SELECT TO anon, authenticated USING (true);
