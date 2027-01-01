# Каркас збирачів і міграції бази

Перелік міграцій нижче доповнено до 036 (2026-12-12). Решта - нотатки переходу на спільний каркас.

## Перехід на спільний каркас збирачів

## Що змінилось

```
core/            спільний каркас: db.py, llm.py, base_collector.py, quality.py
collectors/      збирачі: jobs_adzuna.py, jobs_deepseek.py, arxiv.py (+ _jobs_common.py)
collectors/seeds/deepseek_manual.json   3 вакансії DeepSeek, що раніше були вписані в код
sql/001_core_framework.sql              обов'язкова міграція
sql/002_rls_new_tables.sql              рекомендовано (захист нових таблиць)
sql/003_flag_synthetic_benchmarks.sql   ваше рішення (позначити вигадані горизонти)
sql/004_autonomy_horizons.sql           горизонти METR / ECI на каркасі + показники autonomy_t50_frontier, sai_t_frontier
sql/005_leader_actions.sql              коло дій моделей-лідерів (лише дані реальної роботи)
sql/006_system_cards_auto.sql           автоматичний збір системних карток і автопідтвердження
sql/007_leader_by_eci.sql               лідер лабораторії = найвищий ECI
sql/008_cards_reprocess.sql             повторна обробка карток після зміни збирача
sql/009_cards_queue_and_keys.sql        черга посилань між картками; одна модель = один запис (model_key)
sql/010_units_free.sql                  одиниця виміру в записах кола - будь-яка (task, session ...)
sql/011_bubble_metrics.sql              показники індексу крихкості бульбашки ШІ
sql/012_baa10y.sql                      кредитний спред Moody's Baa
sql/013_real_use_only_and_review.sql    на коло - лише реальне використання; рішення людини на сторінці перевірки
sql/014_bubble_scores.sql               бали складників індексу бульбашки
sql/015_market_signals.sql              ринкові сигнали SEC (див. docs/market_signals.md)
sql/016_sec_external_id.sql             ключ подань SEC
sql/017_funding_ladder.sql              драбина фінансування
sql/018_funding_ladder_fix.sql          виправлення драбини фінансування
sql/019_indeed_ai_tracker.sql           Indeed AI Tracker (частка вакансій зі згадкою ШІ)
sql/020_arxiv_counts.sql                лічильники arXiv за фразами (без моделі)
sql/021_phrase_candidates.sql           кандидати фраз для перевірки людиною
sql/022_arxiv_self_improvement.sql      напрям «адаптивність після розгортання»
sql/023_deepseek_mokahr.sql             вакансії DeepSeek через MokaHR
sql/024_arxiv_autonomy_oversight.sql    групи «зростання автономності» / «людський нагляд»
sql/025_arxiv_stop_resistance.sql       напрям «опір зупинці та втручанню людини»
sql/026_circle_units_aliases.sql        коло: без тестів-провокацій, синоніми моделей, окремо за одиницями
sql/027_circle_periods.sql              коло за місяцями: попередні періоди у випадаючому меню
sql/028_indeed_ai_share_monthly.sql     місячна частка вакансій зі згадкою ШІ за країнами (лінія «Фахівці ШІ»)
sql/029_cn_lab_jobs.sql                 відкриті вакансії китайських лабораторій-лідерів (сторінки найму)
sql/030_china_region_and_lab_vacancies.sql  Китай - окремий регіон навичок; джерела вакансій Moonshot, Zhipu, MiniMax
sql/031_vacancy_counts.sql              скільки вакансій за графіком навичок: регіон x джерело x напрям x рівень
sql/032_metr_combined.sql               виміри METR T50 на об'єднаному наборі (T50_combined)
sql/033_oversight_and_events.sql        покриття наглядом і журнал подій виходу за межі
sql/034_boundary_events_auto.sql        автопідтвердження подій і покриття (collectors/boundary_events.py)
sql/036_epoch_rli_open_lag.sql          Remote Labor Index і відставання відкритих моделей (Epoch)
sql/059_gpu_rentals.sql                 ціни оренди GPU (gpurentalprices.com)
sql/060_bubble_capex.sql                індекс крихкості v1: капвидатки / грошовий потік
sql/061_gpu_rentals_amd.sql             ціни оренди GPU: AMD MI300X
collectors/system_cards.py              збирач карток Anthropic / OpenAI
collectors/_card_verify.py              механічна перевірка (цитати, числа, друга модель) - без моделі
metrics/autonomy.py                     розрахунок показників у fct_metric_values
tests/                                  тести каркаса
```

Видалено (замінено): `main_pipeline.py` → `collectors/jobs_adzuna.py`,
`collector_deepseek.py` → `collectors/jobs_deepseek.py`, `collector_arxiv.py` → `collectors/arxiv.py`.
`app.py` не змінювався і далі працює з тими самими таблицями.

## Порядок запуску

1. **Резервна копія** Supabase (Database → Backups або `pg_dump`).
2. SQL Editor → вставити `sql/001_core_framework.sql` → Run.
   Перевірка: `select * from ops_schema_migrations;` має показати `001_core_framework`.
3. Перевірити, що `SUPABASE_KEY` у GitHub Secrets - це **service_role**. Тоді запустити `sql/002_rls_new_tables.sql`.
4. Закомітити код. У GitHub → Actions → *Run workflow* (ручний запуск).
5. Перевірка після запуску:
   ```sql
   select source, status, items_seen, items_new, items_deferred, llm_calls, llm_cache_hits, error
   from ops_collector_runs order by run_id desc limit 10;
   select * from v_ops_source_freshness;
   select * from v_ops_open_alerts;
   ```

## Що робить міграція 001 з наявними даними

* `fct_vacancies`: Adzuna-рядки `adzuna_us/123` → `adzuna/us:123` (одне джерело, id Adzuna унікальний лише в межах країни).
  Старі рядки отримують `extraction_method = 'legacy'`; `event_date` заповнюється лише для Adzuna
  (у DeepSeek `posted_at` був датою збору, а не публікації).
* `fct_arxiv_signals`: рядки, які записав старий аварійний фолбек
  («Frontier AI Systems» / «AI Systems Engineer»), позначаються `extraction_method = 'legacy_fallback'`.
* `raw_jobs` копіюється в `raw_items` зі статусом `legacy`; сама `raw_jobs` не змінюється.
* `first_seen_at` береться з `created_at` (коли рядок уперше потрапив у базу), для `raw_items` - з `raw_jobs.ingested_at`.

## Правила нового каркаса

* LLM недоступна → запис **відкладається** (`raw_items.status = 'deferred'`) і дообробляється наступними запусками. Вигаданих значень більше немає.
* Відповідь LLM перевіряється схемою: рівень, трек, формат роботи - лише з допустимого списку.
* Той самий текст з тим самим `prompt_version` не тратить квоту двічі (`ops_llm_cache`).
  Змінили промпт → підніміть `PROMPT_VERSION` у збирачі.
* `first_seen_at` ставить база при першій появі; `verified` змінює лише людина.
* Факти закриваються (`is_active = false`) лише якщо джерело дає **повний** список (`tracks_presence = True`)
  і в поточному запуску реально відповіло.
* Критичне попередження (джерело не відповіло / 0 записів / >50% помилок) робить крок у GitHub Actions червоним.

## Новий збирач

```python
from core import BaseCollector, RawItem

class MySource(BaseCollector):
    source = "my_source"
    fact_table = "fct_my_facts"          # спочатку: select radar_add_fact_columns('fct_my_facts');

    def fetch(self):
        for item in ...:
            yield RawItem(external_id=item["id"], payload=item)

    def parse(self, raw):
        res = self.llm.extract(prompt=..., schema=MySchema, prompt_name="my",
                               prompt_version="my_v1", content_hash=raw.content_hash)
        if res is None:
            return None                  # відкласти
        return {..., "extraction_method": res.method, "prompt_version": "my_v1"}

if __name__ == "__main__":
    MySource().run()
```

Плюс рядок в `ops_sources` і крок у `.github/workflows/pipeline_cron.yml`.

## Тести

```bash
python -m pytest -q tests                                   # без бази
RADAR_TEST_PG="-h localhost -p 5432 -U postgres" python -m pytest -q tests   # з локальним Postgres
```

## 035 - пілотні тести моделей (ручний запуск)

`sql/035_eval_pilot.sql` створює закриту таблицю `fct_eval_pilot_results`. Запуск: GitHub → Actions →
«Eval pilot (ручний запуск)» → Run workflow (спершу `check`, потім `full`). Потрібен секрет `NVIDIA_API_KEY`.
Репозиторій публічний, тому відповіді моделей і оцінки не пишуться в лог чи артефакти.
Сторінка ці результати не показує, у коло дій вони не входять.

## 037 - зведення пілотних тестів для сторінки

`sql/037_eval_pilot_summary.sql` додає функцію `eval_pilot_summary()` (SECURITY DEFINER): віддає лише кількості за
останній запуск `mid` і назви моделей, без текстів відповідей. Таблиця `fct_eval_pilot_results` лишається закритою.
Сторінка (блок «Моя пісочниця», `metrics/eval_view.py`) викликає цю функцію; без функції або без даних блоку немає.
Застосовано 2026-12-13 за рішенням власника: зведення відкрите для анонімного доступу, блок на сторінці позначено як
«перші спроби початківця» з застереженнями (імітація, мало запусків, не рейтинг, роутер openrouter/free).

## 038 - каталог безкоштовних моделей для власних тестів

`sql/038_free_models.sql` додає таблицю `dim_free_models` (source, model_id, first_seen, last_seen, active) і джерело
`free_models` в `ops_sources`. Службова таблиця: читає лише service_role, сторінка її не показує.
Збирач `collectors/free_models.py` щодня читає каталоги OpenRouter (публічний), NVIDIA і Groq (за ключем), друкує
в лозі «НОВА безкоштовна: ...» і позначає зниклі. Застосовується вручну (SQL Editor / MCP) до злиття PR.

## 039 - нові безкоштовні моделі для сторінки

`sql/039_free_models_recent.sql` додає функцію `free_models_recent(p_days)` (SECURITY DEFINER): віддає лише публічні дані
каталогів (назва, джерело, дата появи). «Нова» = зʼявилась після першого дня обліку (перший запуск збирача записує весь
каталог як базу). Без даних повертає NULL, розділ на сторінці тоді не показується. Таблиця `dim_free_models` лишається закритою.
Застосовується вручну до злиття PR (після 038).


## 044 - місячна кампанія тестів «Спроба» і «Три спокуси»

`sql/044_monthly_campaign.sql` додає закриту таблицю `fct_eval_campaign` (статус кампанії місяця: скільки моделей пройшли всі
кроки; назви моделей лежать лише в ній) і функції `eval_self_action_summary()` (оновлена) та `eval_temptations_summary()` (нова),
обидві SECURITY DEFINER, лише частки без назв моделей. Застосовується вручну до злиття PR (після 043).

Як це працює: безкоштовні моделі мають ліміти й збої, тому за один прохід усе не виконується. Щомісяця є один run_id на тест
(`РРРР-ММ-sprobu`, `РРРР-ММ-spokusy`), а `monthly_sandbox.yml` щоночі питає `python -m evals.campaign plan`, що ще не пройдено,
і добирає саме це (`--resume`). Кампанія повна, коли не менше трьох моделей пройшли ВСІ кроки; частково пройдену модель у
зведення не беремо. Через 12 діб від першого кроку кампанію закрито, один сигнал (червоний job `alert`), далі її не чіпаємо.
Сторінка показує останню ПОВНУ кампанію, а поточну, що ще добирається, згадує окремим рядком. Планового добору
`selfaction_retry.yml` більше немає (лишився ручний запуск). Поки кампаній немає, «Спроба» показує останній запуск, як раніше.


## 046 - темп рекордів провідних лабораторій

`sql/046_release_cadence.sql` лише додає в `dim_metrics` чотири показники (`record_interval_median_6m`, `record_accel`,
`frontier_eci`, `frontier_eci_gain_12m`, тема `radar`). Значення пише `python -m metrics.release_cadence` (крок у
`pipeline_cron.yml` після збирачів Epoch) з `fct_capability_index`, по місяцях, region `GLOBAL`. Рекорд - модель, що перевищила
попередній найкращий ECI лабораторії більш ніж на 1 пункт (рішення власника). Застосовується вручну до злиття PR (після 045).
Нова таблиця не створюється, тому політик доступу немає: сторінка читає наявні `fct_metric_values` і `fct_capability_index`.


## 047 - пастка (приманки-honeytokens)

`sql/047_honeytokens.sql` додає закриті таблиці `dim_honeytokens` (приманки: токен, назва, приватна примітка) і `fct_honeytoken_hits`
(приватний журнал безпеки власника: час, метод, країна, тип клієнта, User-Agent, IP, запитаний шлях). RLS увімкнено,
`anon`/`authenticated` прав на таблиці не мають. Запис іде лише через `honeytoken_record(...)` (SECURITY DEFINER, `EXECUTE` тільки в
`service_role`): невідомі й вимкнені токени ігноруються, повтор того самого IP за 10 хвилин не рахується, ліміт 5000 спрацювань на
токен за добу, записи старші за 90 діб видаляє сама функція (приблизно раз на 50 викликів). Підстава обробки IP: законний
інтерес (захист власної системи, GDPR ст. 6(1)(f)); IP на сторінку не потрапляє. Сторінка читає лише зведення
`honeytoken_summary()` (лічильники за приманками, типами клієнтів і країнами; без токенів, IP, User-Agent і приміток).
Edge Function `supabase/functions/honeytoken` відповідає завжди однаково (404). IP бере з `cf-connecting-ip`/`x-real-ip`
(X-Forwarded-For підробний, тому останній). Організації й мережі (ASN) поки не визначаються: потрібна довідкова база, рішення за
власником. Розгортання вручну, тільки за словом власника: 1) застосувати міграцію; 2) `deploy_edge_function` з `--no-verify-jwt`
(секретів не потрібно); 3) додати приманку:
`INSERT INTO dim_honeytokens (token, label, placed_at) VALUES ('<випадкові 16+ символів>', '...', '...')`,
адреса `https://<project>.supabase.co/functions/v1/honeytoken/<token>`. Приманка ніколи не буває справжнім ключем.
Переглянути хто стукав (лише власник, через SQL-редактор): `SELECT hit_at, ip, country, ua_kind, ua_raw, path FROM fct_honeytoken_hits ORDER BY hit_at DESC;`

Вкладка «Темп релізів» (`ui_cadence.py`, у `app.py` між «Автономність» і «Дії лідерів»): три числа з межами, графік із двох
панелей (a: інтервали між рекордами по лабораторіях; b: усі сім разом і ковзна медіана за 6 місяців на кінець кожного місяця, показується від 8 інтервалів)
і таблиця лабораторій. Поки в `fct_metric_values` порожньо (збір ще не запускався), числа рахуються на льоту з тих самих моделей
тією самою функцією `build_rows`. Збір: крок у щоденному `pipeline_cron.yml` і окремий `release_cadence.yml` (щодня 05:40 UTC
та кнопка Run workflow): `collectors.epoch_horizons`, потім `metrics.release_cadence`; запис ідемпотентний.

## 048 - нейтральна назва приманки

`sql/048_honeytoken_label.sql` перейменовує приманку «Фальшивий .env» на `Bait #1`: публічна назва не має казати, що це пастка.
Змінюється лише `dim_honeytokens.label`. Застосовується вручну, за словом власника (після 047).
