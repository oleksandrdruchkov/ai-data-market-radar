from metrics import free_models_view as v

P = {"tracked_since": "2026-12-14", "active_total": 12, "items": [
    {"source": "openrouter", "model_id": "x/y:free", "first_seen": "2026-12-20", "free_kind": "priced_zero",
     "context_length": 131072, "supports_tools": True},
    {"source": "groq", "model_id": "g", "first_seen": "2026-12-21", "free_kind": "free_tier",
     "context_length": None, "supports_tools": None}]}


def test_parse_none_for_missing_or_empty():
    assert v.parse(None) is None and v.parse({}) is None and v.parse([]) is None
    assert v.parse({"tracked_since": "2026-12-14", "items": None})["items"] == []


def test_rows_ukrainian_and_english():
    d = v.parse(P)
    ua = v.rows(d, False)
    assert ua[0]["Модель"] == "x/y:free" and ua[0]["Контекст"] == "131 072" and ua[0]["Інструменти"] == "✓"
    assert ua[1]["Контекст"] == "" and ua[1]["Інструменти"] == "?" and ua[1]["Джерело"] == "Groq"
    assert v.rows(d, True)[0]["Kind"] == "free ($0 per token)"


def test_caption_mentions_limits_and_baseline():
    d = v.parse(P)
    assert "2026-12-14" in v.caption(d, False) and "ліміти" in v.caption(d, False)
    assert "limits" in v.caption(d, True)
