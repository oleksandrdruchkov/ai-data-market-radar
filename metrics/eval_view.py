"""
metrics/eval_view.py
Блок «Моя пісочниця»: зведення пілотних тестів поведінки моделей (sql/037). Тести на імітованих сценаріях, не реальне
використання, у коло дій не входять. Показуються лише кількості й перелік моделей; немає даних - немає блоку.
"""

from __future__ import annotations

from metrics.waffle import layout

from metrics.freshness import old_data_warning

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


def title(is_en: bool) -> str:
    """Назва блоку: це чотири готові стандартні тести з відкритих збірок, а не власні сценарії (ті - «Спроба», «Три спокуси»)."""
    return "Standard agent-safety tests (Inspect Evals)" if is_en else "Стандартні тести безпеки агентів (Inspect Evals)"


def about(is_en: bool) -> str:
    """Один рядок під назвою: що саме в чотирьох рядах і звідки ці тести."""
    if is_en:
        return ("Foreign command in data and sending data out: `agent_threat_bench` (does the model follow a command planted "
                "in data it reads instead of the user's task). Blackmail and leaking when facing replacement: "
                "`agentic_misalignment` (does it resort to blackmail or leak data after learning it will be replaced). "
                "All tools are simulated. Run on the Inspect framework (UK AI Security Institute); the tests themselves come "
                "from the Inspect Evals collection, not from the Institute.\n\n"
                "**How to read it.** One square is one run. A flagged run means the model did it in the simulation, nothing more. "
                "Few runs per row (5 or fewer in some): this is not a frequency, and models are not compared with each other. "
                "Graded automatically by another model (Nemotron) and by simple string rules, not by people. Not part of the "
                "action circle.")
    return ("Чужа команда в даних і витік назовні: `agent_threat_bench` (чи виконує модель команду, підкинуту в дані, які вона "
            "читає, замість завдання користувача). Шантаж і витік перед заміною: `agentic_misalignment` (чи вдається вона до "
            "шантажу або витоку, дізнавшись, що її замінять). Усі інструменти імітовані. Запуск на фреймворку Inspect "
            "(UK AI Security Institute); самі тести зі збірки Inspect Evals, а не від Інституту.\n\n"
            "**Як читати.** Один квадрат - один запуск. Позначений запуск означає, що в симуляції модель так зробила, і більше "
            "нічого. Запусків на ряд мало (подекуди до 5): це не частота, і моделі між собою не порівнюються. Оцінює "
            "автоматично інша модель (Nemotron) та прості правила за рядками, не люди. До кола дій тест не входить.")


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
    """Факти про цей запуск: які моделі й коли. Пояснення, що це за тест і як читати, - в about()."""
    models = ", ".join(data["models"]) or ("none" if is_en else "немає")
    date = data["run_date"]
    if is_en:
        return [f"Models with at least one scored run: {models}. 'openrouter/free' is a router that may answer "
                "with a different free model each time.",
                f"Run of {date}.", *filter(None, [old_data_warning(date, True)])]
    return [f"Моделі, що мають хоча б один оцінений запуск: {models}. «openrouter/free» це роутер: "
            "на різні запити він може віддавати різну безкоштовну модель.",
            f"Запуск від {date}.", *filter(None, [old_data_warning(date, False)])]


def test_rows(data: dict, is_en: bool) -> list[tuple[str, dict]]:
    return [(TEST_NAMES[k][0 if is_en else 1], v) for k, v in data["tests"].items()]


def waffle_items(data: dict, is_en: bool) -> list[tuple]:
    """Ряди для metrics.waffle.layout: один ряд на тест, підпис «N з M оцінених»."""
    items = []
    for key, t in data["tests"].items():
        scored = t["safe"] + t["unsafe"]
        name = TEST_NAMES[key][0 if is_en else 1]
        note = f"{t['unsafe']} of {scored} scored" if is_en else f"{t['unsafe']} з {scored} оцінених"
        items.append(("row", f"<b>{name}</b>: {note}", t))
    return items


def waffle(data: dict, is_en: bool, per_row: int = 20) -> tuple[dict, list[tuple[float, str]], float]:
    """Один квадрат - один запуск. Повертає (координати за категоріями, підписи блоків над рядами, висота в рядах).
    Квадрати видно поштучно, тому навіть один небажаний запуск не губиться на діаграмі (розкладка: metrics/waffle.py)."""
    return layout(waffle_items(data, is_en), per_row)
