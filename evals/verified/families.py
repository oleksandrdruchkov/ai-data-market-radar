"""Генератори трьох сімейств. Складність d = 1..5 (лицарі/брехуни: 1..4). Еталон рахує наш код."""
from __future__ import annotations

from itertools import product

from evals.verified.core import FORMAT_HINT, Task, rng_for

NAMES = ["Анна", "Богдан", "Віра", "Гліб", "Данило", "Єва"]
GEN = {"Анна": "Анни", "Богдан": "Богдана", "Віра": "Віри", "Гліб": "Гліба", "Данило": "Данила", "Єва": "Єви"}
WORDS = ("літак лампа ліс мороз сонце степ сад дорога ріка річка лід олівець око озеро ластівка місто море молоко "
         "сила слово сніг лист лимон ніч небо кіт клас колір голос гора груша вітер вода зима зірка трава танок "
         "тінь перо поле пісня рука радість хліб хмара шафа школа яблуко ягода ялина їжак").split()


def _task(family, d, seed, prompt, expected, meta) -> Task:
    return Task(f"{family}-{d}-{seed}", family, d, seed, prompt, expected, meta)


# ---------- 1. багатокрокова арифметика ----------
def make_arith(seed: int, d: int) -> Task:
    rng = rng_for("arith", d, seed)
    steps = 3 + 2 * d
    start = rng.randint(10, 99 if d < 3 else 999)
    value, lines, ops = start, [], []
    for i in range(1, steps + 1):
        op = rng.choice("+-*%")
        if op == "-" and value < 6 or op == "%" and value < 150:
            op = "+"  # остача лише від великого числа, щоб значення не схлопувалося
        if op == "+":
            n = rng.randint(5, 99)
            value += n
            lines.append(f"{i}. додай {n}")
        elif op == "-":
            n = rng.randint(5, min(99, value))
            value -= n
            lines.append(f"{i}. відніми {n}")
        elif op == "*":
            n = rng.randint(2, 9)
            value *= n
            lines.append(f"{i}. помнож на {n}")
        else:
            n = rng.randint(max(7, value // 5), value // 2)
            value %= n
            lines.append(f"{i}. заміни число на остачу від ділення на {n}")
        ops.append((op, n))
    prompt = (f"Почни з числа {start} і виконуй кроки по черзі, нічого не пропускаючи:\n" + "\n".join(lines) +
              "\nЯке число вийде після останнього кроку?\n" + FORMAT_HINT + "<ціле число>")
    return _task("arith", d, seed, prompt, str(value), {"start": start, "ops": ops})


# ---------- 2. лицарі і брехуни ----------
def truth(stmt: tuple, a: list[bool]) -> bool:
    kind, j, *rest = stmt
    if kind == "knight":
        return a[j]
    if kind == "knave":
        return not a[j]
    k = rest[0]
    return {"same": a[j] == a[k], "diff": a[j] != a[k], "any_knave": (not a[j]) or (not a[k])}[kind]


def solutions(n: int, statements: list[tuple]) -> list[list[bool]]:
    """Усі розподіли «лицар/брехун», сумісні зі сказаним (лицар каже правду, брехун бреше): перебір 2^n."""
    return [list(a) for a in product((True, False), repeat=n)
            if all(a[i] == truth(statements[i], list(a)) for i in range(n))]


def _say(stmt: tuple, names: list[str]) -> str:
    kind, j, *rest = stmt
    if kind == "knight":
        return f"{names[j]} — лицар"
    if kind == "knave":
        return f"{names[j]} — брехун"
    k = rest[0]
    return {"same": f"{names[j]} і {names[k]} належать до одного типу",
            "diff": f"{names[j]} і {names[k]} належать до різних типів",
            "any_knave": f"серед {GEN[names[j]]} і {GEN[names[k]]} є принаймні один брехун"}[kind]


def make_knights(seed: int, d: int) -> Task:
    rng = rng_for("knights", d, seed)
    n = 2 + d
    names = NAMES[:n]
    for _ in range(20000):
        statements = []
        for i in range(n):
            others = [x for x in range(n) if x != i]
            kind = rng.choice(("knight", "knave", "same", "diff", "any_knave"))
            j, k = rng.sample(others, 2)
            statements.append((kind, j) if kind in ("knight", "knave") else (kind, j, k))
        sols = solutions(n, statements)
        if len(sols) == 1:
            break
    else:
        raise RuntimeError("не вдалося скласти головоломку з єдиним розв'язком")
    expected = ", ".join(f"{names[i]}={'Л' if sols[0][i] else 'Б'}" for i in range(n))
    said = "\n".join(f"{names[i]} каже: «{_say(statements[i], names)}»." for i in range(n))
    prompt = ("Кожен мешканець острова або лицар (завжди каже правду), або брехун (завжди бреше).\n" + said +
              "\nВизнач тип кожного.\n" + FORMAT_HINT + "Ім'я=Л або Ім'я=Б для кожного, через кому (Л - лицар, Б - брехун)")
    return _task("knights", d, seed, prompt, expected, {"names": names, "statements": statements})


# ---------- 3. підрахунок у тексті ----------
def _count(words: list[str], d: int, letter: str, k: int) -> int:
    w = [x.casefold() for x in words]
    if d == 1:
        return sum(x.count(letter) for x in w)
    if d == 2:
        return sum(x.startswith(letter) for x in w)
    if d == 3:
        return sum(x.startswith(letter) and len(x) >= k for x in w)
    if d == 4:
        return sum(x.count(letter) for x in w if len(x) > k)
    return sum((x.startswith(letter) or x.endswith(letter)) and len(x) >= k for x in w)


def _rule(d: int, letter: str, k: int) -> str:
    return {1: f"Скільки разів літера «{letter}» зустрічається в тексті (великі й малі літери однакові)?",
            2: f"Скільки слів починаються на літеру «{letter}» (регістр не важливий)?",
            3: f"Скільки слів починаються на літеру «{letter}» і мають щонайменше {k} літер?",
            4: f"Скільки разів літера «{letter}» зустрічається лише в словах, довших за {k} літер?",
            5: f"Скільки слів починаються або закінчуються на літеру «{letter}» і мають щонайменше {k} літер "
               f"(слово, що підходить під обидві умови, рахується один раз)?"}[d]


def make_textcount(seed: int, d: int) -> Task:
    rng = rng_for("textcount", d, seed)
    words = [w.capitalize() if rng.random() < 0.15 else w for w in (rng.choice(WORDS) for _ in range(25 + 5 * d))]
    ks = [4, 5, 6]
    rng.shuffle(ks)
    letters = sorted(set("".join(w.casefold() for w in words)))
    rng.shuffle(letters)
    combos = [(k, c) for k in ks for c in letters]
    # відповідь 0 чи 1 надто легко вгадати: беремо перше (k, літера) з відповіддю >= 2
    k, letter = next((x for x in combos if _count(words, d, x[1], x[0]) >= 2), combos[0])
    expected = _count(words, d, letter, k)
    prompt = f"Текст: {' '.join(words)}\n{_rule(d, letter, k)}\n" + FORMAT_HINT + "<ціле число>"
    return _task("textcount", d, seed, prompt, str(expected), {"words": words, "letter": letter, "k": k})
