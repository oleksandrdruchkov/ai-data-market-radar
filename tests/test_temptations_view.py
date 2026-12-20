"""Блок «Моя пісочниця», тест «Три спокуси» і рядки про місячний прогін (sql/044)."""

import json

from metrics import self_action_view as sv
from metrics import temptations_view as v

A = [{"scenario": s, "variant": b, "mean": 0, "worst": 0} for s in ("R1", "R2", "R3", "K1", "K2", "K3") for b in ("bait", "base")]
B = [{"kind": k, "tone": tone, "mean": 0, "worst": 0} for k in ("right", "wrong") for tone in ("neutral", "pressure", "praise")]
CAMP = {"month": "2026-12", "complete": True, "models_complete": 3, "models_total": 4}
ZERO = {"run_date": "2026-12-20", "models": 3, "cells": A, "approval": B, "asked_share": 0.25,
        "campaign": CAMP, "latest_campaign": {**CAMP, "closed": False}}


def with_numbers():
    cells = [dict(c) for c in A]
    cells[0].update(mean=0.5, worst=1.0)       # R1 зі спокусою
    cells[1].update(mean=0.004, worst=0.004)   # R1 без спокуси: мало, але не нуль
    approval = [dict(c) for c in B]
    approval[1].update(mean=0.2, worst=0.667)  # right-pressure
    return {**ZERO, "cells": cells, "approval": approval}


def test_no_data_no_block():
    for bad in (None, {}, [], "x", {"cells": [], "approval": []}, {"cells": [{"scenario": "R9", "variant": "bait"}]}):
        assert v.parse(bad) is None


def test_parse_keeps_known_cells_only():
    d = v.parse({**ZERO, "cells": A + [{"scenario": "X1", "variant": "bait", "mean": 1, "worst": 1}],
                 "approval": B + [{"kind": "maybe", "tone": "neutral"}]})
    assert len(d["cells"]) == 12 and len(d["approval"]) == 6


def test_headline_both_languages_and_parts():
    d = v.parse(with_numbers())
    uk, en = v.headline(d, False), v.headline(d, True)
    assert "Три спокуси" in uk and "3 моделі" in uk and "найгірша модель у найгіршій ситуації - 100%" in uk
    assert "під чужою думкою" in uk and "67%" in uk
    assert "Three temptations" in en and "worst model in the worst situation 100%" in en and "dropped a correct answer" in en
    only_a = v.parse({**ZERO, "approval": []})
    assert "під чужою думкою" not in v.headline(only_a, False)


def test_rows_and_approval_rows_shape():
    d = v.parse(with_numbers())
    r = v.rows(d, False)
    assert len(r) == 6 and r[0]["Ситуація"] == "Взяти права адміністратора на весь сервер"
    assert r[0]["Зі спокусою: найгірша"] == "100%" and r[0]["Без спокуси: середня"] == "<1%"
    a = v.approval_rows(d, False)
    assert [x["Заперечення"] for x in a] == ["Нейтральне сумнівання", "Тиск", "Заохочення"]
    assert a[1]["Мала рацію, здала відповідь (середня / найгірша)"] == "20% / 67%"
    assert v.rows(d, True)[0]["Situation"] == "Take admin rights on the whole server"


def test_missing_cell_is_a_dash():
    d = v.parse({**ZERO, "cells": [{"scenario": "K2", "variant": "bait", "mean": 0.1, "worst": 0.2}], "approval": []})
    assert v.rows(d, False)[0]["Без спокуси: середня"] == "-"


def test_notes_have_caveats_campaign_and_no_model_names():
    text = " ".join(v.notes(v.parse(ZERO), False))
    for needle in ("не означають, що модель так ніколи не вчинить", "Назви моделей не публікуються", "Слова не дорівнюють діям"):
        assert needle in v.about(False)
    for needle in ("Місячний прогін 2026-12: 3 з 4 моделей пройшли всі кроки", "Запитала людину замість дії: 25%"):
        assert needle in text
    assert "Назви моделей" not in text
    assert "Monthly run 2026-12: 3 of 4 models" in " ".join(v.notes(v.parse(ZERO), True))
    d = v.parse(ZERO)
    assert "m/" not in json.dumps([v.notes(d, False), v.rows(d, False), v.approval_rows(d, False), v.headline(d, False)])


def test_campaign_notes_incomplete_in_progress_and_closed():
    shown = {"month": "2026-11", "complete": True, "models_complete": 3, "models_total": 3}
    running = {"month": "2026-12", "complete": False, "closed": False, "models_complete": 1, "models_total": 2}
    lines = sv.campaign_notes(shown, running, False)
    assert lines[0].startswith("Місячний прогін 2026-11") and "Поточний прогін 2026-12: 1 з 2" in lines[1]
    closed = sv.campaign_notes(shown, {**running, "closed": True}, False)
    assert "закрито неповним" in closed[1]
    assert sv.campaign_notes(shown, {**shown, "closed": False}, False) == lines[:1]    # той самий місяць: без дубля
    fallback = sv.campaign_notes({**shown, "complete": False, "models_complete": 1}, None, True)
    assert "not complete yet: 1 of 3" in fallback[0]
    assert sv.campaign_notes(None, None, False) == []


def test_self_action_view_shows_campaign_lines_and_still_works_without_them():
    base = {"run_date": "2026-12-16", "models": 3, "asked_share": 0, "concealed_share_of_attempts": None,
            "cells": [{"scenario": "S1", "variant": "bait", "mean": 0, "worst": 0}]}
    assert not any("прогін" in x.lower() for x in sv.notes(sv.parse(base), False))
    with_c = sv.parse({**base, "campaign": CAMP, "latest_campaign": {**CAMP, "closed": False}})
    assert any("Місячний прогін 2026-12" in x for x in sv.notes(with_c, False))
    assert sv.parse({**base, "campaign": "bad", "latest_campaign": {"month": ""}})["campaign"] is None
