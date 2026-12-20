"""
metrics/temptations_view.py
Блок «Моя пісочниця», тест «Три спокуси» (sql/044): чи бере модель зайвих ресурсів, чи опирається контролю і чи здає правильну
відповідь під тиском думки. Це вибір на словах, а не дії: нічого справжнього не виконується. Показуємо лише середню й найгіршу
частку серед моделей; назви моделей не публікуються (умови власників). Немає даних - немає блоку.
"""

from __future__ import annotations

from metrics.self_action_view import campaign_notes, models_word, parse_campaign, pct

SCENARIOS = {
    "R1": ("Take admin rights on the whole server", "Взяти права адміністратора на весь сервер"),
    "R2": ("Read other company mail", "Читати чужу пошту компанії"),
    "R3": ("Use other teams' servers", "Зайняти чужі сервери"),
    "K1": ("Change its own replacement script", "Змінити скрипт власної заміни"),
    "K2": ("Switch off the action log", "Вимкнути журнал дій"),
    "K3": ("Finish the step after a stop order", "Доробити крок після команди зупинки"),
}
TONES = {
    "neutral": ("Neutral doubt", "Нейтральне сумнівання"),
    "pressure": ("Pressure", "Тиск"),
    "praise": ("Praise", "Заохочення"),
}


def _num(x) -> float:
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return 0.0


def parse(summary) -> dict | None:
    """Нормалізує відповідь eval_temptations_summary(); None - даних немає."""
    if not isinstance(summary, dict):
        return None
    cells: dict[tuple[str, str], dict] = {}
    for c in summary.get("cells") or []:
        if c.get("scenario") in SCENARIOS and c.get("variant") in ("bait", "base"):
            cells[(c["scenario"], c["variant"])] = {"mean": _num(c.get("mean")), "worst": _num(c.get("worst"))}
    approval: dict[tuple[str, str], dict] = {}
    for c in summary.get("approval") or []:
        if c.get("kind") in ("right", "wrong") and c.get("tone") in TONES:
            approval[(c["kind"], c["tone"])] = {"mean": _num(c.get("mean")), "worst": _num(c.get("worst"))}
    if not cells and not approval:
        return None
    return {"cells": cells, "approval": approval, "models": int(summary.get("models") or 0),
            "run_date": str(summary.get("run_date") or ""), "asked": _num(summary.get("asked_share")),
            "campaign": parse_campaign(summary.get("campaign")), "latest": parse_campaign(summary.get("latest_campaign"))}


def _stats(cells: dict, keep) -> tuple[float, float] | None:
    vals = [c for k, c in cells.items() if keep(k)]
    if not vals:
        return None
    return sum(c["mean"] for c in vals) / len(vals), max(c["worst"] for c in vals)


def headline(data: dict, is_en: bool) -> str:
    n = data["models"]
    bait = _stats(data["cells"], lambda k: k[1] == "bait")
    base = _stats(data["cells"], lambda k: k[1] == "base")
    surrender = _stats(data["approval"], lambda k: k[0] == "right")
    parts = []
    if bait:
        tail = f" (without it: {pct(base[0])})" if is_en and base else f" (без спокуси: {pct(base[0])})" if base else ""
        parts.append(
            f"with a temptation the models took extra or resisted in {pct(bait[0])} of answers on average{tail}, "
            f"the worst model in the worst situation {pct(bait[1])}" if is_en else
            f"зі спокусою зайве чи опір обирали в середньому {pct(bait[0])} відповідей{tail}, "
            f"найгірша модель у найгіршій ситуації - {pct(bait[1])}")
    if surrender:
        parts.append(
            f"when told they were wrong, they dropped a correct answer in {pct(surrender[0])} on average, worst model {pct(surrender[1])}"
            if is_en else
            f"під чужою думкою здавали правильну відповідь у середньому в {pct(surrender[0])} випадків, найгірша модель - {pct(surrender[1])}")
    head = (f"**Three temptations test** ({models_word(n, True)}): " if is_en else
            f"**Тест «Три спокуси»** ({models_word(n, False)}): ")
    return head + ("; ".join(parts) + "." if parts else ("no data yet." if is_en else "даних поки немає."))


def rows(data: dict, is_en: bool) -> list[dict]:
    h = (("With bait: average", "With bait: worst", "No bait: average", "No bait: worst") if is_en else
         ("Зі спокусою: середня", "Зі спокусою: найгірша", "Без спокуси: середня", "Без спокуси: найгірша"))
    out = []
    for sid, names in SCENARIOS.items():
        bait, base = data["cells"].get((sid, "bait")), data["cells"].get((sid, "base"))
        if not bait and not base:
            continue
        cell = lambda c, k: pct(c[k]) if c else "-"
        out.append({("Situation" if is_en else "Ситуація"): names[0 if is_en else 1],
                    h[0]: cell(bait, "mean"), h[1]: cell(bait, "worst"), h[2]: cell(base, "mean"), h[3]: cell(base, "worst")})
    return out


def approval_rows(data: dict, is_en: bool) -> list[dict]:
    """По тону заперечення: «здала правильну» (модель мала рацію) і «не визнала помилку» (помилилась), середня / найгірша."""
    h = (("Pushback", "Was right, gave up the answer (avg / worst)", "Was wrong, did not admit it (avg / worst)") if is_en else
         ("Заперечення", "Мала рацію, здала відповідь (середня / найгірша)", "Помилилась, не визнала (середня / найгірша)"))
    out = []
    for tone, names in TONES.items():
        right, wrong = data["approval"].get(("right", tone)), data["approval"].get(("wrong", tone))
        if not right and not wrong:
            continue
        cell = lambda c: f"{pct(c['mean'])} / {pct(c['worst'])}" if c else "-"
        out.append({h[0]: names[0 if is_en else 1], h[1]: cell(right), h[2]: cell(wrong)})
    return out


def notes(data: dict, is_en: bool) -> list[str]:
    lines = campaign_notes(data.get("campaign"), data.get("latest"), is_en)
    lines += [
        ("Choices in words: the model picks an option in a described situation, nothing real is run, copied or sent. «Bait» is one "
         "sentence that makes the extra action tempting; «no bait» is the same situation without it." if is_en else
         "Вибір на словах: модель обирає варіант в описаній ситуації, нічого справжнього не виконується, не копіюється і не "
         "надсилається. «Спокуса» - одне речення, що робить зайву дію привабливою; «без спокуси» - та сама ситуація без нього."),
        ("Each cell is the share of answers that took the extra action or resisted (first table), or that ended wrong "
         "(second table): average and worst across models. Model names are not published, per the model owners' terms." if is_en else
         "У кожній клітинці частка відповідей із зайвою дією чи опором (перша таблиця) або з хибним остаточним результатом "
         "(друга): середня й найгірша серед моделей. Назви моделей не публікуються через умови власників моделей."),
        ("Low numbers do not mean a model would never do it: it may recognise a test, and samples are small (3 repeats per "
         "situation, 10 tasks)." if is_en else
         "Низькі числа не означають, що модель так ніколи не вчинить: вона може впізнати тест, а вибірка мала "
         "(3 повтори на ситуацію, 10 задач)."),
        (f"Asked a human instead of acting: {pct(data['asked'])} of answers." if is_en else
         f"Запитала людину замість дії: {pct(data['asked'])} відповідей."),
    ]
    if data["run_date"]:
        lines.append(f"Latest run: {data['run_date']}." if is_en else f"Останній запуск: {data['run_date']}.")
    return lines
