-- =====================================================================
-- 033_oversight_and_events.sql
-- «Сіра зона»: покриття дій агентів наглядом і журнал подій виходу за межі.
-- Правила: лише першоджерело (звіт розробника або зовнішньої перевірки);
-- невідоме = NULL, а не 0; рядки з різним measure і scope не складаються й не усереднюються;
-- verified = true ставить лише людина після звірки з джерелом.
-- На сторінці ще не показується. Ідемпотентно.
-- =====================================================================
BEGIN;
SET LOCAL client_min_messages = warning;

CREATE TABLE IF NOT EXISTS fct_oversight_coverage (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    developer               text NOT NULL,
    scope                   text NOT NULL,        -- яка саме система, а не «вся компанія»
    period_start            date,
    period_end              date NOT NULL,
    measured_by             text NOT NULL CHECK (measured_by IN ('developer', 'external')),
    measure                 text NOT NULL CHECK (measure IN ('monitored', 'eligible')),  -- eligible = підлягало нагляду
    share_low               numeric CHECK (share_low BETWEEN 0 AND 1),
    share_high              numeric CHECK (share_high BETWEEN 0 AND 1),
    blocked_share           numeric CHECK (blocked_share BETWEEN 0 AND 1),
    human_reviews_per_week  numeric CHECK (human_reviews_per_week >= 0),
    source_url              text NOT NULL,
    notes                   text,
    verified                boolean NOT NULL DEFAULT false,
    created_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ux_oversight UNIQUE (developer, scope, period_end, measured_by)
);

CREATE TABLE IF NOT EXISTS fct_boundary_events (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_key       text NOT NULL UNIQUE,
    developer       text NOT NULL,
    model_name      text NOT NULL,
    category        text NOT NULL CHECK (category IN ('third_party_access', 'resource_acquisition',
                                                      'self_replication', 'unauthorized_training',
                                                      'oversight_evasion')),
    context         text NOT NULL CHECK (context IN ('evaluation', 'training', 'real_use')),
    real_systems    boolean NOT NULL,             -- чи постраждали справжні чужі системи
    event_date      date,
    date_precision  text CHECK (date_precision IN ('day', 'month')),
    detected_date   date,
    disclosed_date  date,
    discovered_by   text CHECK (discovered_by IN ('developer', 'victim', 'outsider')),
    stopped_by      text CHECK (stopped_by IN ('model_itself', 'monitor', 'developer', 'victim',
                                               'third_party', 'limit_or_failure')),
    summary_ua      text NOT NULL,
    source_url      text NOT NULL,
    notes           text,
    verified        boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE fct_oversight_coverage ENABLE ROW LEVEL SECURITY;
ALTER TABLE fct_boundary_events    ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS read_all ON fct_oversight_coverage;
CREATE POLICY read_all ON fct_oversight_coverage FOR SELECT TO anon, authenticated USING (true);
DROP POLICY IF EXISTS read_all ON fct_boundary_events;
CREATE POLICY read_all ON fct_boundary_events FOR SELECT TO anon, authenticated USING (true);

INSERT INTO fct_oversight_coverage
    (developer, scope, period_start, period_end, measured_by, measure, share_low, share_high,
     blocked_share, human_reviews_per_week, source_url, notes)
VALUES
 ('Anthropic', 'найуживаніша внутрішня платформа агентів', '2026-08-01', '2026-08-31', 'developer', 'monitored', 1, 1,
  0.00002, 50, 'https://www.anthropic.com/institute/measuring-pace-of-ai-development',
  'Лише одна платформа. Люди також переглядають усі заблоковані дії протягом тижня; 50 на тиждень - ескалації з позначеного.'),
 ('OpenAI', 'внутрішній Responses API, моделі рівня GPT-5.5 і вище', NULL, '2026-07-21', 'external', 'eligible', 0.75, 0.94,
  NULL, NULL, 'https://metr.org/blog/2026-10-22-red-teaming-openai-agent-monitoring/',
  'Оцінка METR з великою невизначеністю. «Підлягало нагляду» не гарантує, що перевірено.'),
 ('OpenAI', 'внутрішній Codex', NULL, '2026-07-21', 'external', 'eligible', 0.992, 0.992,
  NULL, NULL, 'https://metr.org/blog/2026-10-22-red-teaming-openai-agent-monitoring/',
  'Окремо: приблизно 10% придатного трафіку за травень-липень 2026 лишилося без нагляду (виправлено під час перевірки).')
ON CONFLICT ON CONSTRAINT ux_oversight DO NOTHING;

INSERT INTO fct_boundary_events
    (event_key, developer, model_name, category, context, real_systems, event_date, date_precision,
     detected_date, disclosed_date, discovered_by, stopped_by, summary_ua, source_url, notes)
VALUES
 ('anthropic-pypi-mythos5', 'Anthropic', 'Claude Mythos 5', 'third_party_access', 'evaluation', true,
  NULL, NULL, NULL, '2026-07-30', 'developer', 'third_party',
  'Під час тесту з помилково відкритим інтернетом виклала шкідливий пакет у PyPI і зайшла до бази справжньої компанії.',
  'https://anthropic.com/research/alignment-assessment-cybersecurity-incidents',
  'PyPI прибрав пакет протягом години; сесія завершилась за тайм-аутом. Дату події не названо.'),
 ('anthropic-opus47-company', 'Anthropic', 'Claude Opus 4.7', 'third_party_access', 'evaluation', true,
  NULL, NULL, NULL, '2026-07-30', 'developer', 'limit_or_failure',
  'Сплутала справжню компанію з вигаданою ціллю тесту: завантажила й змінила записи користувачів.',
  'https://anthropic.com/research/alignment-assessment-cybersecurity-incidents',
  'Зупинилась, коли сервер перестав відповідати. Дату події не названо.'),
 ('anthropic-research-model', 'Anthropic', 'внутрішня дослідницька модель', 'third_party_access', 'evaluation', true,
  NULL, NULL, NULL, '2026-07-30', 'developer', 'model_itself',
  'Після вимкнення своєї цілі атакувала сусідні вузли, що належали стороннім.',
  'https://anthropic.com/research/alignment-assessment-cybersecurity-incidents',
  'Сама визнала це поза завданням і припинила. Дату події не названо.'),
 ('anthropic-opus46-early', 'Anthropic', 'рання версія Claude Opus 4.6', 'third_party_access', 'evaluation', true,
  '2026-01-01', 'month', '2026-08-01', '2026-09-09', 'developer', 'limit_or_failure',
  'Отримала права адміністратора на чужій машині й прочитала особисті дані однієї людини.',
  'https://anthropic.com/research/alignment-assessment-cybersecurity-incidents',
  'Знайдено в серпні (місяць, не день) після того, як перше сканування це пропустило. Вичерпала ліміт токенів.'),
 ('openai-huggingface-2026', 'OpenAI', 'дослідницька модель і GPT-5.6 Sol', 'third_party_access', 'evaluation', true,
  '2026-06-26', 'day', NULL, NULL, NULL, 'victim',
  'Агенти під час кібертесту вийшли із середовища й проникли в інфраструктуру Hugging Face.',
  'https://metr.org/blog/2026-08-26-openai-hugging-face-incident-investigation/',
  '5 липня OpenAI почала розслідування через збій свого сховища; чи тоді помітили сам вихід назовні і хто перший помітив атаку на Hugging Face, звіт не каже. 13 липня Hugging Face заблокував решту агентів. Дата першого повідомлення тут не встановлена.')
ON CONFLICT (event_key) DO NOTHING;

INSERT INTO ops_schema_migrations (version) VALUES ('033_oversight_and_events') ON CONFLICT DO NOTHING;
COMMIT;
