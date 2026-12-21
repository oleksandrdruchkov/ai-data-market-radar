-- =====================================================================
-- 048_honeytoken_label.sql
-- Нейтральна публічна назва приманки: «Фальшивий .env» прямо казав відвідувачу сторінки, що це пастка,
-- і лишав український текст в англійському інтерфейсі. Токен, спрацювання й примітка не змінюються.
-- Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

UPDATE dim_honeytokens SET label = 'Bait #1' WHERE label = 'Фальшивий .env';

INSERT INTO ops_schema_migrations (version) VALUES ('048_honeytoken_label') ON CONFLICT DO NOTHING;
COMMIT;
