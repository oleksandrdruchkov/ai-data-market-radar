"""
metrics/free_models_view.py
Розділ «Нові безкоштовні моделі» (sql/039): чистий розбір відповіді функції free_models_recent().
Показ у app.py; тут лише перетворення даних. Каталоги постачальників - публічні.
"""

from __future__ import annotations

SOURCES = {"openrouter": "OpenRouter", "nvidia": "NVIDIA", "groq": "Groq"}
KIND = {"priced_zero": ("free ($0 per token)", "безкоштовна ($0 за токен)"),
        "free_tier": ("free tier of the service", "безкоштовний рівень сервісу")}


def parse(payload) -> dict | None:
    """None - немає даних (функції немає, таблиця порожня): розділ не показується."""
    if not isinstance(payload, dict) or not payload.get("tracked_since"):
        return None
    items = payload.get("items")
    return {"tracked_since": str(payload["tracked_since"]), "active_total": int(payload.get("active_total") or 0),
            "items": items if isinstance(items, list) else []}


def rows(data: dict, is_en: bool) -> list[dict]:
    out = []
    for it in data["items"]:
        ctx = it.get("context_length")
        out.append({
            ("Model" if is_en else "Модель"): it.get("model_id", ""),
            ("Source" if is_en else "Джерело"): SOURCES.get(it.get("source"), str(it.get("source", ""))),
            ("Appeared" if is_en else "Зʼявилась"): str(it.get("first_seen", ""))[:10],
            ("Kind" if is_en else "Вид"): KIND.get(it.get("free_kind"), ("", ""))[0 if is_en else 1],
            ("Context" if is_en else "Контекст"): f"{int(ctx):,}".replace(",", " ") if isinstance(ctx, (int, float)) and ctx else "",
            ("Tools" if is_en else "Інструменти"): {True: "✓", False: "✗"}.get(it.get("supports_tools"), "?"),
        })
    return out


def caption(data: dict, is_en: bool) -> str:
    if is_en:
        return (f"Free models appeared since tracking started on {data['tracked_since']} ({data['active_total']} free "
                "models known now). Public provider catalogs (OpenRouter, NVIDIA, Groq), refreshed daily. "
                "'Free' means a zero price or a free tier; limits differ and are not shown here "
                "(for example, OpenRouter allows 50 requests a day without credits).")
    return (f"Безкоштовні моделі, що з'явились відтоді, як облік почався {data['tracked_since']} "
            f"(зараз відомо {data['active_total']} безкоштовних). Публічні каталоги постачальників "
            "(OpenRouter, NVIDIA, Groq), оновлюються щодня. «Безкоштовна» означає нульову ціну або безкоштовний рівень "
            "сервісу; ліміти в кожного свої й тут не показані (наприклад, OpenRouter без кредитів дає 50 запитів на день).")
