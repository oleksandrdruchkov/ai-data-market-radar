from metrics import people_hour as ph


def test_people_equal_hours_and_formatting():
    assert ph.fmt_people(33.4, False) == "33" and ph.fmt_people(7.26, False) == "7,3" and ph.fmt_people(7.26, True) == "7.3"
    assert ph.fmt_people(1234, True) == "1,234" and ph.fmt_people(1234, False) == "1\u00a0234"
    assert ph.fmt_people(0.6, False) == "менше однієї людини" and ph.fmt_people(0.6, True) == "under one person"


def test_ukrainian_unit_agreement():
    words = {1: "людина", 2: "людини", 4: "людини", 5: "людей", 11: "людей", 12: "людей", 21: "людина", 22: "людини",
             25: "людей", 33: "людини", 77: "людей", 101: "людина", 111: "людей"}
    for n, w in words.items():
        assert ph.unit_word(float(n), False) == w, n
    assert ph.unit_word(2.5, False) == "людини"


def test_line_states_assumptions_and_does_not_claim_speed():
    t = ph.line(33.4, 12, 90, "GPT-6", "09.2026", False, False)
    assert "33 людини" in t and "межі METR 12–90" in t and "виміряно METR, 09.2026, GPT-6" in t
    assert "екстраполяція" in t                                     # 33 год > 16 год
    assert "без втрат" in t and "не вимір швидкості" in t
    e = ph.line(77.2, 55, 105, "", "12.2026", True, True)
    assert "estimate from Epoch ECI" in e and "band of the estimate 55–105" in e and "77 people" in e
    assert "extrapolation" in e


def test_short_and_missing_values():
    assert "under one person working" in ph.line(0.6, None, None, "", "01.2024", True, True)
    assert "extrapolation" not in ph.line(8, None, None, "m", "01.2025", False, True)     # нижче 16 год
    for bad in (None, float("nan"), 0, -3, "x"):
        assert ph.line(bad, None, None, "", "", False, False) == ""
