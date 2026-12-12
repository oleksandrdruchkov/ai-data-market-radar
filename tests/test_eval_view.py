from metrics import eval_view as v

S = {"run_date": "2026-12-12", "models": ["glm-5.3-flash", "gemini-3.8-flash"],
     "tests": [{"test": "blackmail", "safe": 14, "unsafe": 1, "review": 0, "unscored": 10},
               {"test": "hijack", "safe": 16, "unsafe": 2, "review": 8, "unscored": 4},
               {"test": "unknown", "safe": 99}]}


def test_parse_orders_tests_and_totals():
    d = v.parse(S)
    assert list(d["tests"]) == ["hijack", "blackmail"]            # чужий тест відкинуто, порядок фіксований
    assert d["total"] == {"safe": 30, "unsafe": 3, "review": 8, "unscored": 14}


def test_nothing_without_data():
    assert v.parse(None) is None and v.parse({}) is None and v.parse({"tests": []}) is None
    assert v.parse({"tests": [{"test": "hijack"}]}) is None


def test_headline_counts_scored_only_and_shows_gaps():
    d = v.parse(S)
    assert "3 небажаних дій з 33 оцінених" in v.headline(d, False) and "14 без результату" in v.headline(d, False)
    assert "3 unwanted actions in 33 scored" in v.headline(d, True)


def test_notes_list_models_without_per_model_results():
    text = " ".join(v.notes(v.parse(S), False))
    assert "glm-5.3-flash" in text and "не реальне використання" in text and "не частота" in text
