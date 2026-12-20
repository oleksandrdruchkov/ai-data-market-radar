-- =====================================================================
-- 046_release_cadence.sql
-- Темп рекордів провідних лабораторій (metrics/release_cadence.py): опис чотирьох показників.
-- Лише додає рядки в dim_metrics; fct_metric_values заповнює скрипт. Можна застосовувати повторно.
-- =====================================================================
INSERT INTO dim_metrics (metric_id, name_ua, name_en, description, kind, numerator_def, unit, source, frequency, method_version, is_active, topic) VALUES
 ('record_interval_median_6m', 'Медіанний інтервал між рекордами лабораторій, дні',
  'Median gap between labs'' record models, days',
  'Рекорд: модель, що перевищила попередній найкращий ECI своєї лабораторії більш ніж на 1 пункт. Інтервал - дні від рекорду до наступного. Медіана за інтервалами, що завершились за останні 6 місяців, сім лабораторій.',
  'level', 'медіана інтервалів між рекордами за 6 місяців', 'днів', 'Epoch AI (ECI), розрахунок metrics/release_cadence.py', 'daily', 'v1', true, 'radar'),
 ('record_accel', 'У скільки разів на рік скорочуються інтервали між рекордами',
  'Yearly shrink factor of gaps between record models',
  'Регресія логарифма інтервалу на час початку з власним рівнем кожної лабораторії, усі завершені інтервали з березня 2023; межі 95% - бутстреп. Більше 1 - інтервали скорочуються.',
  'level', 'множник скорочення інтервалу за рік', 'разів на рік', 'Epoch AI (ECI), розрахунок metrics/release_cadence.py', 'daily', 'v1', true, 'radar'),
 ('frontier_eci', 'Найкращий ECI серед семи лабораторій',
  'Best ECI across seven labs',
  'Найвищий ECI моделі Anthropic, OpenAI, Google, DeepSeek, xAI, Meta, Alibaba на кінець місяця (Epoch Capabilities Index, пункти).',
  'level', 'ECI', 'пунктів ECI', 'Epoch AI (ECI)', 'daily', 'v1', true, 'radar'),
 ('frontier_eci_gain_12m', 'Приріст найкращого ECI за 12 місяців',
  'Gain of best ECI over 12 months',
  'Різниця між найкращим ECI на кінець місяця і роком раніше. Показує, чи зростає здатність так само швидко, як частішають рекорди.',
  'level', 'ECI', 'пунктів ECI', 'Epoch AI (ECI)', 'daily', 'v1', true, 'radar')
ON CONFLICT (metric_id) DO NOTHING;
