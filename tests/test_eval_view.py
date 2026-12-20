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


def test_waffle_one_square_per_run_red_first():
    d = v.parse(S)
    pts, labels, height = v.waffle(d, False, per_row=20)
    assert {c: len(pts[c][0]) for c in v.CATS} == d["total"]      # квадратів рівно стільки, скільки запусків
    assert len(labels) == 2 and "2 з 18 оцінених" in labels[0][1] and "1 з 15 оцінених" in labels[1][1]
    first = [(x, y) for x, y in zip(*pts["unsafe"]) if y == 1.1]
    assert (0, 1.1) in first                                      # червоні першими в ряду, нижче підпису
    assert min(pts["safe"][1]) > labels[0][0] and height > 4


def test_beginner_label_and_caveats_present():
    assert "початківця" in v.beginner_label(False) and "beginner" in v.beginner_label(True)
    text = " ".join(v.notes(v.parse(S), False))
    for needle in ("openrouter/free", "не частота", "Nemotron", "до кола дій не входять"):
        assert needle in text


def test_block_has_a_clear_title_and_says_what_the_four_rows_are():
    assert v.title(False) == "Стандартні тести безпеки агентів (Inspect Evals)" and "Inspect Evals" in v.title(True)
    for text in (v.about(False), v.about(True)):
        assert "agent_threat_bench" in text and "agentic_misalignment" in text
        assert "UK AI Security Institute" in text and "Inspect Evals" in text
