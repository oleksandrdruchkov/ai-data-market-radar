-- =====================================================================
-- 057_blocked_review_quote.sql
-- Замість переліку розробників у коді: дослівне речення джерела, що люди переглядають УСІ заблоковані дії.
-- NULL = джерело цього не каже. Далі заповнює collectors/boundary_events.py. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

ALTER TABLE fct_oversight_coverage ADD COLUMN IF NOT EXISTS blocked_review_quote text;

-- Наявний рядок (звірено зі сторінкою 30.12.2026)
UPDATE fct_oversight_coverage
   SET blocked_review_quote = 'Automated review happens before an agent takes action; humans review any blocked actions within one week.'
 WHERE developer = 'Anthropic' AND blocked_share IS NOT NULL AND blocked_review_quote IS NULL
   AND source_url = 'https://www.anthropic.com/institute/measuring-pace-of-ai-development';
COMMIT;
