"""
metrics/model_names.py
Одна модель під різними назвами. Три рівні:

  1. canonical(): зводить те, де сумніву немає (регістр, дефіси й пробіли, назва розробника перед назвою моделі).
  2. ALIASES: довідник синонімів. Поповнюється лише за рішенням власника.
  3. suspicious(): назви схожі, але не зведені. Нічого не об'єднується: запис не зараховується, доки власник
     не вирішить (синонім - у ALIASES, різні моделі - у DIFFERENT).
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

# (розробник, назва після canonical) -> основна назва
ALIASES = {("openai", "e1m1"): "eim1"}          # одрук у медіа; власник погодив 28.12.2026
# пари, про які власник сказав: це різні моделі
DIFFERENT: set[frozenset] = set()

SIMILAR = 0.85
HELD = "можлива та сама модель під іншою назвою"
_NOISE = r"\b(an?|early|checkpoint|snapshot|version|of|the|claude|openai)\b"
_SEVERAL = r"\s+(?:and|і|та)\s+|\s*[&+/]\s*"


def canonical(name: str, developer: str = "") -> str:
    n = " ".join(re.sub(_NOISE, " ", re.sub(r"[^a-z0-9.]+", " ", (name or "").lower())).split())
    words = (developer or "").lower().split()
    if words and n.startswith(words[0] + " "):
        n = n[len(words[0]) + 1:]                                # «DeepSeek V4.1» = «V4.1»
    n = re.sub(r"(?<=[a-z]) (?=\d)", "", n)                      # «EIM-1», «EIM 1» = «EIM1»
    return ALIASES.get(((developer or "").lower(), n), n)


def unnamed(name: str) -> bool:
    n = (name or "").lower()
    return not re.search(r"\d", n) and bool(re.search(r"model|модел", n))


def suspicious(a: str, b: str, developer: str = "") -> bool:
    """Назви різні, але це може бути та сама модель."""
    x, y = canonical(a, developer), canonical(b, developer)
    if x == y and not (unnamed(a) or unnamed(b)):
        return False                                             # та сама назва: це вже перший рівень
    if frozenset((x, y)) in DIFFERENT:
        return False
    if unnamed(a) or unnamed(b):
        return x != y or a.strip().lower() != b.strip().lower()
    p, q = ({canonical(s, developer) for s in re.split(_SEVERAL, n) if s} for n in (a, b))
    if p & q:                                                    # «HPIM» і «HPIM and GPT-5.6 Sol»
        return True
    tx, ty = (set(re.findall(r"[a-z]+|[\d.]+", n)) for n in (x, y))
    if tx and ty and (tx <= ty or ty <= tx):                     # «V4.1 Flash» і «V4.1 Flash 1017»
        return True
    look = str.maketrans("1l0", "iio")                           # одрук: 1/I/l, 0/O
    if x.translate(look) == y.translate(look):
        return True
    return re.findall(r"\d+", x) == re.findall(r"\d+", y) and SequenceMatcher(None, x, y).ratio() >= SIMILAR
