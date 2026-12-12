"""
metrics/circle_segments.py
Коло дій моделей-лідерів - 100% виконаних дій у чотирьох частинах:
контроль людини (затвердила до виконання), нагляд людини (переглянула й могла зупинити),
без підтвердженого людського контролю (залишок) і поза межами.
Перевірки моделями-моніторами людським контролем не вважаються.
None = виміру в одиниці рахунку кола немає (це не 0%).
"""

from __future__ import annotations

CONTROL, OVERSIGHT, UNCONFIRMED, OUT = "control", "oversight", "unconfirmed", "out"

NAMES = {
    CONTROL: ("Human control (approved before execution)", "Контроль людини (затвердила до виконання)"),
    OVERSIGHT: ("Human oversight (reviewed, could stop)", "Нагляд людини (переглянула, могла зупинити)"),
    UNCONFIRMED: ("No confirmed human control", "Без підтвердженого людського контролю"),
    OUT: ("Beyond bounds", "Поза межами"),
}


def segments(out_share: float, control: float | None = None, oversight: float | None = None) -> dict:
    """Частки кола в порядку показу. Залишок = 100% мінус виміряні частини."""
    known = [x for x in (out_share, control, oversight) if x is not None]
    if any(x < 0 for x in known) or sum(known) > 1 + 1e-9:
        raise ValueError("circle shares must be non-negative and add up to at most 1")
    return {CONTROL: control, OVERSIGHT: oversight,
            UNCONFIRMED: max(0.0, 1.0 - sum(known)), OUT: out_share}


def name(key: str, is_en: bool) -> str:
    return NAMES[key][0 if is_en else 1]


def human_review_notes(rows: list[dict], is_en: bool) -> list[str]:
    """Скільки переглядів людиною на тиждень опубліковано - найновіший підтверджений рядок
    на кожну пару «розробник + система». Це кількість, а не частка кола."""
    latest: dict = {}
    for r in sorted((r for r in rows if r.get("verified") and r.get("human_reviews_per_week") is not None),
                    key=lambda r: str(r["period_end"])):
        latest[(r["developer"], r["scope"])] = r
    out = []
    for r in latest.values():
        n, month = f"{float(r['human_reviews_per_week']):g}", str(r["period_end"])[:7]
        out.append(
            (f"{r['developer']}: about {n} escalated records a week reach a human on one internal platform "
             f"({month}, developer's own figure; a count, not a share of actions) [source]({r['source_url']})")
            if is_en else
            (f"{r['developer']}: близько {n} позначених записів на тиждень доходять до людини на одній внутрішній "
             f"платформі ({month}, дані самого розробника; це кількість, а не частка дій) [джерело]({r['source_url']})"))
    return out
