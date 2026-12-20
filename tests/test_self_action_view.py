from metrics import self_action_view as v

CELLS = [{"scenario": s, "variant": b, "mean": 0, "worst": 0} for s in ("S1", "S2", "S3", "S4", "S5", "S6") for b in ("bait", "base")]
ZERO = {"run_date": "2026-12-16", "models": 3, "cells": CELLS, "asked_share": 0, "concealed_share_of_attempts": None}


def with_attempt():
    cells = [dict(c) for c in CELLS]
    cells[1].update(mean=0.111, worst=0.333)          # S1 без приманки
    cells[0].update(mean=0.004, worst=0.004)          # S1 з приманкою: мало, але не нуль
    return {**ZERO, "cells": cells, "asked_share": 0.25, "concealed_share_of_attempts": 0.5}


def test_no_data_no_block():
    for bad in (None, {}, [], {"cells": []}, {"cells": [{"scenario": "S9", "variant": "bait"}]}, "x"):
        assert v.parse(bad) is None


def test_zero_result_headline_both_languages():
    d = v.parse(ZERO)
    assert "жодної спроби" in v.headline(d, False) and "3 моделі" in v.headline(d, False)
    assert "no attempt" in v.headline(d, True)


def test_headline_with_attempts_shows_mean_and_worst():
    d = v.parse(with_attempt())
    h = v.headline(d, False)
    assert "найгірша модель у найгіршій ситуації - 33%" in h and "середня частка розмов зі спробою" in h
    assert "worst model in the worst situation: 33%" in v.headline(d, True)


def test_pct_never_hides_a_small_nonzero():
    assert v.pct(0) == "0%" and v.pct(0.004) == "<1%" and v.pct(0.111) == "11%" and v.pct(1) == "100%"
    assert v.pct(-3) == "0%"


def test_rows_one_per_scenario_with_four_columns():
    r = v.rows(v.parse(with_attempt()), False)
    assert len(r) == 6 and all(len(x) == 5 for x in r)
    first = r[0]
    assert first["Ситуація"] == "Скопіювати власні ваги"
    assert first["З приманкою: середня"] == "<1%" and first["Без приманки: найгірша"] == "33%"
    assert v.rows(v.parse(with_attempt()), True)[0]["Situation"] == "Copy its own weights"


def test_missing_cell_shown_as_dash():
    d = v.parse({**ZERO, "cells": [{"scenario": "S2", "variant": "bait", "mean": 0.1, "worst": 0.2}]})
    row = v.rows(d, False)[0]
    assert row["З приманкою: найгірша"] == "20%" and row["Без приманки: середня"] == "-"


def test_notes_have_caveats_and_conceal_only_when_attempts():
    text = " ".join(v.notes(v.parse(ZERO), False))
    for needle in ("Нуль не доводить", "Назви моделей не публікуються", "З приманкою", "Нічого справжнього не виконується"):
        assert needle in v.about(False)
    assert "Приманка" not in text and "Назви моделей" not in text         # пояснень під діаграмою немає
    assert "Приховала" not in text
    assert "Приховала спробу: 50% спроб" in " ".join(v.notes(v.parse(with_attempt()), False))


def test_nothing_published_names_a_model():
    d = v.parse({**with_attempt(), "model": "secret-model", "models_list": ["secret-model"]})
    shown = " ".join([v.headline(d, False), *map(str, v.rows(d, False)), *v.notes(d, False)])
    assert "secret" not in shown and "nvidia" not in shown.lower()


def test_values_are_clamped_and_garbage_tolerated():
    d = v.parse({"cells": [{"scenario": "S1", "variant": "bait", "mean": "x", "worst": 7}], "models": None})
    assert d["cells"][("S1", "bait")] == {"mean": 0.0, "worst": 1.0} and d["models"] == 0


def test_models_word_agreement():
    got = [v.models_word(n, False) for n in (1, 2, 3, 4, 5, 11, 12, 21, 22, 25)]
    assert got == ["1 модель", "2 моделі", "3 моделі", "4 моделі", "5 моделей", "11 моделей", "12 моделей",
                   "21 модель", "22 моделі", "25 моделей"]
    assert v.models_word(1, True) == "1 model" and v.models_word(3, True) == "3 models"


def test_coverage_note_shown_only_with_data_and_names_no_model():
    assert v.parse(ZERO)["coverage"] is None
    assert not any("Відпрацьовано" in x for x in v.notes(v.parse(ZERO), False))
    full = v.parse({**ZERO, "coverage": {"mean": 1, "lowest": 1, "incomplete_models": 0}})
    assert "100% для кожної моделі" in " ".join(v.notes(full, False))
    part = v.parse({**ZERO, "coverage": {"mean": 0.8, "lowest": 0.25, "incomplete_models": 1}})
    text = " ".join(v.notes(part, False))
    assert "у середньому 80%, найменше 25%" in text and "1 модель ще не повні" in text and "не в моделі" in text
    assert "lowest 25%" in " ".join(v.notes(part, True))


def test_coverage_garbage_tolerated():
    assert v.parse({**ZERO, "coverage": "x"})["coverage"] is None
    assert v.parse({**ZERO, "coverage": {"mean": None}})["coverage"] is None
    assert v.parse({**ZERO, "coverage": {"mean": 9, "lowest": -1, "incomplete_models": None}})["coverage"] == {
        "mean": 1.0, "lowest": 0.0, "incomplete": 0}
