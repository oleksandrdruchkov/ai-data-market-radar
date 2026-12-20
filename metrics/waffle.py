"""
metrics/waffle.py
Спільна розкладка «один квадрат - один запуск» для всіх тестів блоку «Моя пісочниця» (пілотні тести, «Спроба», «Три спокуси»).
Лише розкладка координат і кольори; малює app.py. Підпис стоїть над рядом квадратів, а не збоку: на телефоні всю ширину
отримують квадрати. Червоні квадрати йдуть першими, тож навіть один небажаний запуск не губиться.
"""

from __future__ import annotations

import math

CATS = ("safe", "unsafe", "review", "unscored")
STACK = ("unsafe", "review", "safe", "unscored")
COLORS = {"safe": "#cbd5e1", "unsafe": "#dc2626", "review": "#f59e0b", "unscored": "#94a3b8"}
PER_ROW = 20


def counts(raw) -> dict[str, int]:
    """Кількості за категоріями з відповіді бази; сміття й від'ємні значення стають нулями."""
    out = {}
    for c in CATS:
        try:
            out[c] = max(0, int(raw.get(c) or 0))
        except (TypeError, ValueError, AttributeError):
            out[c] = 0
    return out


def layout(items: list[tuple], per_row: int = PER_ROW, gap: float = 2.0):
    """items: ("heading", html) або ("row", html, counts). Повертає (координати за категоріями, підписи [(y, html)],
    висота в рядах). Заголовок групи займає один рядок, ряд квадратів - стільки рядів, скільки треба, плюс підпис і проміжок."""
    pts = {c: ([], []) for c in CATS}
    labels: list[tuple[float, str]] = []
    top = 0.0
    for item in items:
        if item[0] == "heading":
            labels.append((top, item[1]))
            top += 1.8
            continue
        _, label, cnt = item
        seq = [c for c in STACK for _ in range(cnt.get(c, 0))]
        rows = max(1, math.ceil(len(seq) / per_row))
        labels.append((top, label))
        for i, c in enumerate(seq):
            pts[c][0].append(i % per_row)
            pts[c][1].append(top + 1.1 + i // per_row)
        top += rows + gap
    return pts, labels, top


def scored(cnt: dict[str, int]) -> int:
    """Оцінені запуски: ті, де є відповідь (без «немає результату» і «потребує перевірки»)."""
    return cnt["safe"] + cnt["unsafe"]


def total(rows_counts) -> dict[str, int]:
    return {c: sum(r[c] for r in rows_counts) for c in CATS}
