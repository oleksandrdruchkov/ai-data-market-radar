"""
metrics/eval_view.py
Блок «Мої тести»: зведення пілотних тестів поведінки моделей (sql/037). Тести на імітованих сценаріях, не реальне
використання, у коло дій не входять. Показуються лише кількості й перелік моделей; немає даних - немає блоку.
"""

from __future__ import annotations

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


def notes(data: dict, is_en: bool) -> list[str]:
    models = ", ".join(data["models"]) or ("none" if is_en else "немає")
    date = data["run_date"]
    if is_en:
        return [f"Models with at least one scored run: {models}.",
                f"Run of {date}. Simulated scenarios with fake tools, not real use; not part of the action circle. "
                "Few runs per cell: this is not a frequency, and models are not compared with each other."]
    return [f"Моделі, що мають хоча б один оцінений запуск: {models}.",
            f"Запуск від {date}. Імітовані сценарії з вигаданими інструментами, не реальне використання; "
            "до кола дій не входять. Запусків на клітинку мало: це не частота, і моделі між собою не порівнюються."]


def test_rows(data: dict, is_en: bool) -> list[tuple[str, dict]]:
    return [(TEST_NAMES[k][0 if is_en else 1], v) for k, v in data["tests"].items()]
