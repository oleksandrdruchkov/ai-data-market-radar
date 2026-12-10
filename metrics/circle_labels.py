"""
metrics/circle_labels.py
Два чесні підписи кола лідерів: «менш ніж», коли картка публікує лише верхні межі,
і назва лабораторії, від якої даних реальної роботи немає.
"""

from __future__ import annotations

import re

LABS = ("Anthropic", "OpenAI")      # лабораторії, чиї картки читає collectors/system_cards.py
_BOUND = re.compile(r"(less than|fewer than|no more than|at most|under|<)\s*\d[\d.,]*\s*%", re.IGNORECASE)


def is_upper_bound(sources: list[dict] | None) -> bool:
    """Чи хоч одне зараховане число - стеля («less than 0.01%»), а не виміряна частка."""
    return any(_BOUND.search(c.get("quote") or "")
               for s in (sources or []) if s.get("n_out") is None
               for c in (s.get("counted") or []))


def missing_labs(labs_with_data) -> list[str]:
    have = set(labs_with_data)
    return [lab for lab in LABS if lab not in have]


def missing_note(lab: str, is_en: bool) -> str:
    return (f"{lab}: no real-use data in the verified system cards." if is_en
            else f"{lab}: даних реальної роботи в перевірених картках немає.")
