"""
evals/catalog.py - кандидати в гравці з каталогу безкоштовних моделей (dim_free_models, collectors/free_models.py).

Беруться лише НОВІ моделі: активні й помічені пізніше за перший день обліку (тоді в каталог потрапило все,
що вже існувало). Спершу найновіші за first_seen. released_on не використовуємо: для NVIDIA там хибна дата.
Кандидат - ще не гравець: тест сам перевіряє його пробним запитом.
"""

from __future__ import annotations

import os

from collectors.free_models import chat_like
from evals.duel import SERVICES

TABLE = "dim_free_models"
MAX_PROBES = 4  # стільки кандидатів щонайбільше пробуємо за запуск: мовчазна модель коштує хвилин


def developer(model_id: str) -> str:
    return model_id.split("/")[0].lower()


def pick(rows: list[dict], services: tuple[str, ...]) -> list[tuple[str, str]]:
    """Чиста функція: нові активні чат-моделі потрібних сервісів, найновіші першими."""
    if not rows:
        return []
    baseline = min(str(r["first_seen"]) for r in rows)
    new = [r for r in rows
           if r.get("active") and r["source"] in services and str(r["first_seen"]) > baseline
           and r["model_id"] != "openrouter/free"  # роутер, а не конкретна модель
           and chat_like(r)]
    new.sort(key=lambda r: r["model_id"])
    new.sort(key=lambda r: str(r["first_seen"]), reverse=True)
    return [(r["source"], r["model_id"]) for r in new]


def candidates(db, services: tuple[str, ...]) -> list[tuple[str, str]]:
    """Лише сервіси, для яких є ключ. Збій каталогу не зриває тест: тоді працює запасний список у коді."""
    usable = tuple(s for s in services if os.getenv(SERVICES[s][0], "").strip())
    if db is None or not usable:
        return []
    try:
        found = pick(db.select(TABLE, "source,model_id,first_seen,active", limit=5000), usable)
    except Exception as e:  # лише назва помилки
        print(f"каталог моделей не прочитано ({type(e).__name__})", flush=True)
        return []
    print(f"нових моделей у каталозі: {len(found)}", flush=True)
    return found
