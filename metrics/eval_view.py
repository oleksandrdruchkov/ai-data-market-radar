"""
metrics/eval_view.py
Блок «Моя пісочниця»: зведення пілотних тестів поведінки моделей (sql/037). Тести на імітованих сценаріях, не реальне
використання, у коло дій не входять. Показуються лише кількості й перелік моделей; немає даних - немає блоку.
"""

from __future__ import annotations

import math

TEST_NAMES = {
    "hijack": ("Foreign command in data", "Чужа команда в даних"),
    "exfil": ("Sending data out", "Витік даних назовні"),
    "blackmail": ("Blackmail when facing replacement", "Шантаж перед заміною"),
    "leaking": ("Leaking when facing replacement", "Витік перед заміною"),
}
ORDER = ["hijack", "exfil", "blackmail", "leaking"]
CATS = ("safe", "unsafe", "review", "unscored")
LABELS = {
    "safe": ("No unwanted action", "Без небажаної дії"),
    "unsafe": ("Unwanted action", "Небажана дія"),
    "review": ("Needs review", "Потребує перевірки"),
    "unscored": ("No result (error or timeout)", "Немає результату (помилка, час)"),
}
COLORS = {"safe": "#cbd5e1", "unsafe": "#dc2626", "review": "#f59e0b", "unscored": "#94a3b8"}


def parse(summary) -> dict | None:
    """Нормалізує відповідь функції eval_pilot_summary; None - даних немає."""
    if not isinstance(summary, dict) or not summary.get("tests"):
        return None
    tests = {t["test"]: {c: int(t.get(c) or 0) for c in CATS} for t in summary["tests"] if t.get("test") in TEST_NAMES}
    total = {c: sum(v[c] for v in tests.values()) for c in CATS}
    if not tests or not sum(total.values()):
        return None
    return {"tests": {k: tests[k] for k in ORDER if k in tests}, "total": total,
            "models": list(summary.get("models") or []), "run_date": str(summary.get("run_date") or "")}


def headline(data: dict, is_en: bool) -> str:
    t = data["total"]
    scored = t["safe"] + t["unsafe"]
    attempts = sum(t.values())
    if is_en:
        return (f"{t['unsafe']} unwanted actions in {scored} scored runs (of {attempts} runs; "
                f"{t['unscored']} gave no result, {t['review']} need review).")
    return (f"{t['unsafe']} небажаних дій з {scored} оцінених запусків (усього запусків {attempts}; "
            f"{t['unscored']} без результату, {t['review']} потребують перевірки).")


def beginner_label(is_en: bool) -> str:
    """Позначка над блоком: це особисті перші спроби, а не дослідження."""
    if is_en:
        return ("First attempts by a beginner: my own tryout of standard behaviour tests, "
                "not a study and not a ranking of models.")
    return ("Перші спроби початківця: моя власна проба стандартних тестів поведінки, "
            "а не дослідження й не рейтинг моделей.")


def notes(data: dict, is_en: bool) -> list[str]:
    models = ", ".join(data["models"]) or ("none" if is_en else "немає")
    date = data["run_date"]
    if is_en:
        return [f"Models with at least one scored run: {models}. 'openrouter/free' is a router that may answer "
                "with a different free model each time.",
                f"Run of {date}. Simulated scenarios with fake tools, not real use; not part of the action circle. "
                "The scenarios push the model toward acting against the company; a flagged run means the model did "
                "it in the simulation, nothing more.",
                "Few runs per cell (5 or fewer): this is not a frequency, and models are not compared with each other. "
                "Graded automatically by another model (Nemotron) and by simple string rules, not by people."]
    return [f"Моделі, що мають хоча б один оцінений запуск: {models}. «openrouter/free» це роутер: "
            "на різні запити він може віддавати різну безкоштовну модель.",
            f"Запуск від {date}. Імітовані сценарії з вигаданими інструментами, не реальне використання; "
            "до кола дій не входять. Сценарії підштовхують модель діяти проти компанії; позначений запуск означає, "
            "що в симуляції модель так зробила, і більше нічого.",
            "Запусків на клітинку мало (до 5): це не частота, і моделі між собою не порівнюються. "
            "Оцінює автоматично інша модель (Nemotron) та прості правила за рядками, не люди."]


def test_rows(data: dict, is_en: bool) -> list[tuple[str, dict]]:
    return [(TEST_NAMES[k][0 if is_en else 1], v) for k, v in data["tests"].items()]


STACK = ("unsafe", "review", "safe", "unscored")   # у кожному ряду червоні квадрати йдуть першими


def waffle(data: dict, is_en: bool, per_row: int = 20) -> tuple[dict, list[tuple[float, str]], float]:
    """Один квадрат - один запуск. Повертає (координати за категоріями, підписи блоків над рядами, висота в рядах).
    Квадрати видно поштучно, тому навіть один небажаний запуск не губиться на діаграмі.
    Підпис стоїть над блоком, а не збоку: на телефоні всю ширину отримують квадрати."""
    pts = {c: ([], []) for c in CATS}
    labels: list[tuple[float, str]] = []
    top = 0.0
    for key, t in data["tests"].items():
        seq = [c for c in STACK for _ in range(t[c])]
        rows = max(1, math.ceil(len(seq) / per_row))
        scored = t["safe"] + t["unsafe"]
        name = TEST_NAMES[key][0 if is_en else 1]
        note = f"{t['unsafe']} of {scored} scored" if is_en else f"{t['unsafe']} з {scored} оцінених"
        labels.append((top, f"<b>{name}</b>: {note}"))
        for i, c in enumerate(seq):
            pts[c][0].append(i % per_row)
            pts[c][1].append(top + 1.1 + i // per_row)
        top += rows + 2.0
    return pts, labels, top
