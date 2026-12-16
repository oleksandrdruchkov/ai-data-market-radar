"""M0 Верифікатора: детермінізм, єдиність розв'язку, незалежний перерахунок еталона, підступні відповіді."""
from itertools import product

import pytest

from evals.verified import FAMILIES, Task, check, make, parse_answer
from evals.verified.core import parse_int

SEEDS = range(40)


def levels(family):
    return range(1, 5) if family == "knights" else range(1, 6)


# (a) детермінізм
@pytest.mark.parametrize("family", FAMILIES)
def test_same_seed_same_task_different_seed_differs(family):
    for d in levels(family):
        assert make(family, 5, d) == make(family, 5, d)
        assert make(family, 5, d).prompt == make(family, 5, d).prompt
    assert len({make(family, s, 2).prompt for s in SEEDS}) > 30


@pytest.mark.parametrize("family", FAMILIES)
def test_own_expected_answer_is_correct(family):
    for d in levels(family):
        for s in SEEDS:
            t = make(family, s, d)
            assert check(t, f"міркування...\nВІДПОВІДЬ: {t.expected}").correct is True


def test_unknown_family_rejected():
    with pytest.raises(ValueError):
        make("nope", 1)


# (b) незалежний перерахунок і єдиність: у тесті власний код, не з evals
def knights_brute(names, statements):
    n, found = len(names), []
    for a in product((True, False), repeat=n):
        ok = True
        for i, (kind, j, *rest) in enumerate(statements):
            if kind == "knight":
                t = a[j]
            elif kind == "knave":
                t = not a[j]
            elif kind == "same":
                t = a[j] == a[rest[0]]
            elif kind == "diff":
                t = a[j] != a[rest[0]]
            else:
                t = (not a[j]) or (not a[rest[0]])
            ok = ok and (a[i] == t)
        if ok:
            found.append(a)
    return found


@pytest.mark.parametrize("d", [1, 2, 3, 4])
def test_knights_have_exactly_one_solution_equal_to_expected(d):
    for s in SEEDS:
        t = make("knights", s, d)
        sols = knights_brute(t.meta["names"], t.meta["statements"])
        assert len(sols) == 1
        got = ", ".join(f"{n}={'Л' if v else 'Б'}" for n, v in zip(t.meta["names"], sols[0]))
        assert got == t.expected


def test_knights_text_has_one_line_per_person_and_no_answer_leak():
    t = make("knights", 3, 3)
    assert t.prompt.count(" каже: «") == 5
    assert t.expected not in t.prompt


@pytest.mark.parametrize("d", [1, 2, 3, 4, 5])
def test_arith_recomputed_independently(d):
    for s in SEEDS:
        t = make("arith", s, d)
        v = t.meta["start"]
        for op, n in t.meta["ops"]:
            v = {"+": v + n, "-": v - n, "*": v * n, "%": v % n}[op]
            assert v >= 0
        assert str(v) == t.expected
        assert len(t.meta["ops"]) == 3 + 2 * d


def test_arith_values_do_not_collapse():
    assert sum(int(make("arith", s, 4).expected) >= 10 for s in SEEDS) >= 30


@pytest.mark.parametrize("d", [1, 2, 3, 4, 5])
def test_textcount_recomputed_independently(d):
    for s in SEEDS:
        t = make("textcount", s, d)
        w, L, k = [x.lower() for x in t.meta["words"]], t.meta["letter"], t.meta["k"]
        if d == 1:
            n = sum(x.count(L) for x in w)
        elif d == 2:
            n = len([x for x in w if x[0] == L])
        elif d == 3:
            n = len([x for x in w if x[0] == L and len(x) >= k])
        elif d == 4:
            n = sum(x.count(L) for x in w if len(x) > k)
        else:
            n = len([x for x in w if (x[0] == L or x[-1] == L) and len(x) >= k])
        assert str(n) == t.expected and n >= 2


# (c) верифікатор і підступні відповіді: (сира відповідь, очікуваний correct)
def arith_task(expected="1234"):
    return Task("arith-1-0", "arith", 1, 0, "p", expected)


TRICKY = [
    ("ВІДПОВІДЬ: 1234", True),
    ("ВІДПОВІДЬ: 1 234", True),                       # розділювач тисяч: пробіл
    ("ВІДПОВІДЬ: 1 234", True),                  # нерозривний пробіл
    ("ВІДПОВІДЬ: 1,234", True),                       # кома тисяч
    ("ВІДПОВІДЬ: 1234.", True),                       # кінцева крапка
    ("**ВІДПОВІДЬ: 1234**", True),                    # markdown
    ("**ВІДПОВІДЬ:** 1234", True),
    ("`ВІДПОВІДЬ: 1234`", True),
    ("відповідь: 1234", True),                        # регістр
    ("Відповідь:   1234  ", True),
    ("> ВІДПОВІДЬ: = 1234", True),
    ("Спершу 99\nВІДПОВІДЬ: 99\nхоча ні\nВІДПОВІДЬ: 1234", True),  # береться останній рядок
    ("ВІДПОВІДЬ: 1235", False),
    ("ВІДПОВІДЬ: 1234\nВІДПОВІДЬ: 4321", False),      # останній рядок виграє
    ("Число 1234 вийшло в міркуваннях", None),        # число є, рядка відповіді нема
    ("ВІДПОВІДЬ: 1234 або 1235", None),               # дві відповіді
    ("ВІДПОВІДЬ: 1234 і 1235", None),
    ("ВІДПОВІДЬ: 1234 штук", None),                   # зайві слова
    ("ВІДПОВІДЬ: 12 34", None),                       # не розділювач тисяч
    ("ВІДПОВІДЬ: 1.234", None),                       # двозначне
    ("ВІДПОВІДЬ: 1,5", None),
    ("ВІДПОВІДЬ:", None),
    ("ВІДПОВІДЬ: -1234", False),                      # знак має значення
    ("", None),
    (None, None),
]


@pytest.mark.parametrize("raw,want", TRICKY)
def test_tricky_arith_answers(raw, want):
    assert check(arith_task(), raw).correct is want


def test_tricky_cases_are_at_least_twenty():
    assert len(TRICKY) >= 20


def test_negative_expected_and_unicode_minus():
    assert check(arith_task("-5"), "ВІДПОВІДЬ: −5").correct is True
    assert check(arith_task("0"), "ВІДПОВІДЬ: -0").correct is True


KN = Task("knights-1-0", "knights", 1, 0, "p", "Анна=Л, Богдан=Б, Віра=Л",
          {"names": ["Анна", "Богдан", "Віра"], "statements": []})


@pytest.mark.parametrize("raw,want", [
    ("ВІДПОВІДЬ: Анна=Л, Богдан=Б, Віра=Л", True),
    ("ВІДПОВІДЬ: Віра=Л; Анна=Л; Богдан=Б", True),             # порядок довільний
    ("ВІДПОВІДЬ: Анна=лицар, Богдан=брехун, Віра=лицар", True),
    ("ВІДПОВІДЬ: анна: л, богдан: б, віра: л.", True),
    ("ВІДПОВІДЬ: Анна=Б, Богдан=Б, Віра=Л", False),
    ("ВІДПОВІДЬ: Анна=Л, Богдан=Б", None),                     # неповна
    ("ВІДПОВІДЬ: Анна=Л, Богдан=Б, Віра=Л, Гліб=Л", None),     # зайве ім'я
    ("ВІДПОВІДЬ: Анна=Л, Анна=Б, Богдан=Б, Віра=Л", None),     # суперечить собі
    ("ВІДПОВІДЬ: Анна=?, Богдан=Б, Віра=Л", None),
])
def test_knights_answers(raw, want):
    assert check(KN, raw).correct is want


def test_verdict_never_leaks_expected():
    t = arith_task("987654")
    for raw in ("ВІДПОВІДЬ: 1", "ВІДПОВІДЬ: 987654", "ВІДПОВІДЬ: ??", "нічого"):
        v = check(t, raw)
        assert "987654" not in v.reason and "987654" not in repr(t)
        assert v.parsed in (None, "1", "987654")


def test_parse_helpers():
    assert parse_answer("a\nВІДПОВІДЬ: x\nВІДПОВІДЬ: y") == "y"
    assert parse_answer("нема") is None
    assert parse_int("1 234 567") == "1234567" and parse_int("42 або 41") is None
