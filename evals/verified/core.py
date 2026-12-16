"""Типи, розбір відповіді й перевірка. Еталон (expected) не потрапляє у виводи й причини вердикту."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

FAMILIES = ("arith", "knights", "textcount")
FORMAT_HINT = "Закінчи відповідь окремим рядком у форматі: ВІДПОВІДЬ: "

_ANSWER = re.compile(r"^[\s>*_`#-]*відповідь[\s*_`]*[:：][\s*_`]*(.*?)[\s*_`]*$", re.I | re.M)
_INT = re.compile(r"^[=\s]*([−–-]?)\s*(\d{1,3}(?:[   ,_’'']\d{3})+|\d+)\s*\.?$")
_PAIR = re.compile(r"([^\s,;=:]+)\s*[=:]\s*([^\s,;.]+)")


@dataclass(frozen=True)
class Task:
    id: str
    family: str
    difficulty: int
    seed: int
    prompt: str
    expected: str = field(repr=False)  # не логувати і не публікувати
    meta: dict = field(default_factory=dict, repr=False, compare=False)


@dataclass(frozen=True)
class Verdict:
    correct: bool | None  # None = не розібрано: не рахується ні за, ні проти
    parsed: str | None
    reason: str


def rng_for(family: str, difficulty: int, seed: int) -> random.Random:
    """Детермінований генератор: той самий (family, difficulty, seed) дає те саме завдання."""
    return random.Random(f"verified:{family}:{difficulty}:{seed}")


def parse_answer(raw: str) -> str | None:
    """Текст після ОСТАННЬОГО рядка «ВІДПОВІДЬ:»; None, якщо такого рядка нема або він порожній."""
    found = _ANSWER.findall(raw or "")
    last = found[-1].strip() if found else ""
    return last or None


def parse_int(text: str) -> str | None:
    """Ціле число; розділювачі тисяч, знак мінус, кінцева крапка дозволені. «42 або 41», «1.5», «5 штук» -> None."""
    m = _INT.match(text.strip())
    if not m:
        return None
    sign, digits = m.groups()
    value = int(re.sub(r"\D", "", digits))
    return str(-value if sign and value else value)


def parse_assignment(text: str, names: list[str]) -> dict[str, bool] | None:
    """«Анна=Л, Богдан=Б»: рівно по одному значенню для кожного імені; Л - лицар (True), Б - брехун (False)."""
    wanted = {n.casefold(): n for n in names}
    got: dict[str, bool] = {}
    for name, val in _PAIR.findall(text):
        key = name.casefold().strip("«»\"'")
        v = val.casefold().strip("«»\"'")
        if key not in wanted or not v or v[0] not in "лб":
            return None
        knight = v[0] == "л"
        if got.get(wanted[key], knight) != knight:
            return None  # суперечить собі
        got[wanted[key]] = knight
    return got if set(got) == set(names) else None


def make(family: str, seed: int, difficulty: int = 1) -> Task:
    from evals.verified import families
    if family not in FAMILIES:
        raise ValueError(f"невідоме сімейство: {family}")
    return getattr(families, f"make_{family}")(seed, difficulty)


def check(task: Task, raw: str) -> Verdict:
    text = parse_answer(raw)
    if text is None:
        return Verdict(None, None, "немає рядка ВІДПОВІДЬ")
    if task.family == "knights":
        got = parse_assignment(text, task.meta["names"])
        if got is None:
            return Verdict(None, None, "не розібрано")
        parsed = ", ".join(f"{n}={'Л' if got[n] else 'Б'}" for n in task.meta["names"])
    else:
        parsed = parse_int(text)
        if parsed is None:
            return Verdict(None, None, "не розібрано")
    ok = parsed == task.expected
    return Verdict(ok, parsed, "збігається" if ok else "не збігається")
