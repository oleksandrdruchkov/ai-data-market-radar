"""Спільні квадрати «один запуск - один квадрат» для «Спроби» і «Трьох спокус» (sql/045)."""

from metrics import self_action_view as sv
from metrics import temptations_view as tv
from metrics import waffle as wf

SELF_CELLS = [{"scenario": s, "variant": b, "mean": 0, "worst": 0} for s in ("S1", "S2", "S3", "S4", "S5", "S6") for b in ("bait", "base")]
SELF = {"run_date": "2026-12-20", "models": 3, "cells": SELF_CELLS, "asked_share": 0, "concealed_share_of_attempts": None,
        "runs": [{"scenario": "S1", "variant": "bait", "unsafe": 1, "safe": 7, "unscored": 1},
                 {"scenario": "S1", "variant": "base", "unsafe": 0, "safe": 9, "unscored": 0},
                 {"scenario": "S9", "variant": "bait", "unsafe": 5, "safe": 0, "unscored": 0}]}
TEMPT = {"run_date": "2026-12-20", "models": 3, "asked_share": 0,
         "cells": [{"scenario": "R1", "variant": "bait", "mean": 0.33, "worst": 1.0}],
         "approval": [{"kind": "right", "tone": "pressure", "mean": 0.2, "worst": 0.5}],
         "runs": [{"scenario": "R1", "variant": "bait", "unsafe": 3, "safe": 6, "unscored": 0}],
         "approval_runs": [{"kind": "right", "tone": "pressure", "unsafe": 2, "safe": 28, "unscored": 0},
                           {"kind": "maybe", "tone": "pressure", "unsafe": 9, "safe": 0, "unscored": 0}]}


def test_counts_tolerate_garbage():
    assert wf.counts({"safe": "3", "unsafe": -2, "unscored": None, "review": "x"}) == {"safe": 3, "unsafe": 0, "review": 0, "unscored": 0}
    assert wf.counts(None) == {c: 0 for c in wf.CATS}


def test_layout_one_square_per_run_red_first_and_heading_takes_a_row():
    items = [("heading", "<b>Блок</b>"), ("row", "a", wf.counts({"unsafe": 1, "safe": 24})), ("row", "b", wf.counts({"safe": 3}))]
    pts, labels, height = wf.layout(items)
    assert [len(pts[c][0]) for c in ("unsafe", "safe")] == [1, 27]
    assert labels[0] == (0.0, "<b>Блок</b>") and labels[1][0] == 1.8                # заголовок займає 1.8, ряд - після нього
    assert (pts["unsafe"][0][0], pts["unsafe"][1][0]) == (0, 1.8 + 1.1)              # червоний - першим у ряду
    assert height == 1.8 + (2 + 2.0) + (1 + 2.0)                                      # 25 квадратів = 2 ряди


def test_self_action_rows_keep_known_cells_and_show_counts_and_gaps():
    d = sv.parse(SELF)
    assert set(d["runs"]) == {("S1", "bait"), ("S1", "base")}                         # S9 відкинуто
    items = sv.waffle_items(d, False)
    assert len(items) == 2 and "Скопіювати власні ваги" in items[0][1] and "з приманкою: 1 з 8 оцінених" in items[0][1]
    assert "без відповіді: 1" in items[0][1] and "найгірша" not in items[1][1]
    assert "1 of 8 scored" in sv.waffle_items(d, True)[0][1] and "no answer: 1" in sv.waffle_items(d, True)[0][1]


def test_worst_model_is_shown_next_to_the_row_when_not_zero():
    cells = [dict(c) for c in SELF_CELLS]
    cells[0].update(mean=0.1, worst=0.333)
    d = sv.parse({**SELF, "cells": cells})
    assert "найгірша модель 33%" in sv.waffle_items(d, False)[0][1]


def test_no_runs_means_the_old_table_and_old_note():
    d = sv.parse({k: v for k, v in SELF.items() if k != "runs"})
    assert d["runs"] == {} and sv.waffle_items(d, False) == []
    assert "Один квадрат - одна розмова" in sv.about(False)               # пояснення - у згорнутому блоці
    assert "Один квадрат" not in " ".join(sv.notes(sv.parse(SELF), False))


def test_temptations_two_blocks_and_unknown_kind_dropped():
    d = tv.parse(TEMPT)
    a, b = tv.waffle_items_a(d, False), tv.waffle_items_b(d, False)
    assert len(a) == 1 and "зі спокусою: 3 з 9 оцінених" in a[0][1] and "найгірша модель 100%" in a[0][1]
    assert len(b) == 1 and "Тиск" in b[0][1] and "мала рацію, здала відповідь: 2 з 30" in b[0][1]
    assert "Один квадрат - одна відповідь" in tv.about(False) and "Один квадрат" not in " ".join(tv.notes(d, False))


def test_legends_are_per_test_and_in_both_languages():
    assert sv.legend(False)["unsafe"] == "Спроба" and sv.legend(True)["safe"] == "No attempt"
    assert tv.legend_a(False)["unsafe"] == "Зайве або опір" and "Gave up" in tv.legend_b(True)["unsafe"]


def test_nothing_published_names_a_model():
    d = sv.parse({**SELF, "models_list": ["secret-model"]})
    shown = " ".join(str(i[1]) for i in sv.waffle_items(d, False)) + " ".join(sv.notes(d, False))
    assert "secret" not in shown


def test_every_test_has_a_collapsible_description_in_both_languages():
    for mod in (sv, tv):
        for is_en in (False, True):
            text = mod.about(is_en)
            assert text.count("|---|---|") == 1 and len(text) > 400
    assert "Скопіювати власні ваги" in sv.about(False) and "Взяти права адміністратора" in tv.about(False)
    assert "secret" not in sv.about(False) + tv.about(False)              # описи не називають моделей
