"""
metrics/people_hour.py
Горизонт T50 (METR) простими словами: «людей за одну годину».

T50 - довжина задачі в людських годинах, яку модель виконує у 50% спроб. Якщо одна людина дає одну людино-годину за
годину, то задачу на T50 людино-годин за ОДНУ годину виконає T50 людей, що працюють паралельно. Отже «еквівалент у людях»
чисельно дорівнює T50 в годинах, за умови, що модель виконує задачу за одну годину. Це лише інша одиниця того самого числа,
а не вимір швидкості моделі: час, який модель справді витрачає, ми не міряємо.

Припущення, які завжди називаються в підписі: роботу можна ділити між людьми без втрат (на практиці потрібно більше людей,
а послідовні задачі не діляться взагалі); модель справляється з такою задачею лише в половині спроб; вище межі надійного
вимірювання METR (16 год) значення це екстраполяція.
"""

from __future__ import annotations

import math

CEILING_H = 16.0           # METR: вище за це набір задач ненадійний (core.scales.INSTRUMENT_CEILING_H)


def _ok(x) -> bool:
    try:
        return x is not None and math.isfinite(float(x)) and float(x) > 0
    except (TypeError, ValueError):
        return False


def fmt_people(hours: float, is_en: bool) -> str:
    """Кількість людей словами: менше однієї людини, один знак до 10, далі ціле число з пробілом між тисячами."""
    h = float(hours)
    if h < 1:
        return "under one person" if is_en else "менше однієї людини"
    if h < 10:
        n = f"{h:.1f}"
        return n.replace(".", ",") if not is_en else n
    return f"{round(h):,}".replace(",", "\u00a0") if not is_en else f"{round(h):,}"


def num(x: float, is_en: bool) -> str:
    """Число годин: до 10 один знак, далі ціле."""
    x = float(x)
    t = f"{x:.1f}" if x < 10 else f"{round(x):,}".replace(",", "\u00a0")
    return t if is_en else t.replace(".", ",")


def unit_word(n: float, is_en: bool) -> str:
    if is_en:
        return "person" if round(n) == 1 and n < 1.5 else "people"
    k = round(n)
    if n < 10 and n != k:                       # дробове: «2,5 людини»
        return "людини"
    if k % 10 == 1 and k % 100 != 11:
        return "людина"
    if 2 <= k % 10 <= 4 and not 12 <= k % 100 <= 14:
        return "людини"
    return "людей"


def line(hours, lo, hi, model: str, when: str, estimate: bool, is_en: bool) -> str:
    """Рядок для сторінки. hours - T50 у годинах; lo/hi - межі довірчого інтервалу (можуть бути порожні);
    estimate - значення з оцінки за ECI, а не виміряне METR."""
    if not _ok(hours):
        return ""
    h = float(hours)
    n = fmt_people(h, is_en)
    who = n if h < 1 else f"{n} {unit_word(h, is_en)}"          # «менше однієї людини» вже містить слово
    rng = ""
    if _ok(lo) and _ok(hi) and float(hi) > float(lo):
        a, b = num(lo, is_en), num(hi, is_en)
        rng = (f" ({'band of the estimate' if estimate else 'METR interval'} {a}–{b})" if is_en
               else f" ({'смуга оцінки' if estimate else 'межі METR'} {a}–{b})")
    src_en = f"estimate from Epoch ECI, {when}" if estimate else f"measured by METR, {when}" + (f", {model}" if model else "")
    src_ua = f"оцінка за Epoch ECI, {when}" if estimate else f"виміряно METR, {when}" + (f", {model}" if model else "")
    beyond_en = (f" That is above {CEILING_H:.0f} h, where METR's task set is unreliable: an extrapolation."
                 if h > CEILING_H else "")
    beyond_ua = (f" Це вище за {CEILING_H:.0f} год, де набір задач METR ненадійний: екстраполяція."
                 if h > CEILING_H else "")
    if is_en:
        return (f"**In people per hour.** Latest T50 ({src_en}): a task of {num(h, True)} h of one person's work{rng}. "
                f"If the model does it in one hour, that equals {who} working at the same time "
                f"(one person = one hour of work).{beyond_en} Assumes the work splits between people without loss; "
                f"in practice more people are needed, and strictly sequential tasks do not split at all. "
                f"The model succeeds on such a task about half of the time. It is the same number in other units, "
                f"not a measurement of how fast the model works.")
    return (f"**У людях за годину.** Останній T50 ({src_ua}): задача на {num(h, False)} год роботи однієї людини{rng}. "
            f"Якщо модель виконує її за одну годину, це дорівнює {who}, що працюють одночасно "
            f"(одна людина = одна година роботи).{beyond_ua} Припущення: роботу можна ділити між людьми без втрат; "
            f"насправді людей потрібно більше, а суворо послідовні задачі не діляться взагалі. "
            f"Модель справляється з такою задачею приблизно в половині спроб. Це те саме число в інших одиницях, "
            f"а не вимір швидкості, з якою працює модель.")
