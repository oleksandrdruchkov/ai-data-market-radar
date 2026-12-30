from metrics.oversight_view import coverage_lines, event_lines

E = {"verified": True, "real_systems": True, "developer": "Anthropic", "context": "evaluation", "model_name": "M", "summary_ua": "щось",
     "event_date": "2026-01-01", "date_precision": "month", "source_url": "https://x"}
C = {"verified": True, "developer": "OpenAI", "scope": "API", "period_end": "2026-07-21", "measure": "eligible",
     "measured_by": "external", "share_low": 0.75, "share_high": 0.94, "source_url": "https://y"}


def test_only_verified_real_events_are_counted():
    head, lines = event_lines([E, {**E, "verified": False}, {**E, "real_systems": False}], False)
    assert "не менше 1" in head and len(lines) == 1 and "2026-01," in lines[0]
    assert event_lines([{**E, "verified": False}], False) == (None, [])
    head, _ = event_lines([{**E, "developer": "OpenAI"}, E, E], False)
    assert "за весь час" in head and "не менше 3 (Anthropic 2, OpenAI 1)" in head


def test_coverage_keeps_latest_and_range():
    old = {**C, "period_end": "2026-05-01", "share_low": 0.5, "share_high": 0.5}
    lines = coverage_lines([C, old], False)
    assert len(lines) == 1 and "75–94%" in lines[0] and "зовнішня оцінка" in lines[0]
    assert coverage_lines([{**C, "verified": False}], True) == []


def test_blocked_review_uses_latest_verified_row():
    from metrics.oversight_view import blocked_review
    row = {"developer": "Anthropic", "verified": True, "source_url": "u", "blocked_share": 0.00002,
           "blocked_review_quote": "humans review any blocked actions within one week"}
    note = blocked_review([{**row, "period_end": "2026-08-31"},
                           {**row, "period_end": "2026-09-30", "blocked_share": 0.5, "verified": False}], True)
    assert "0.002%" in note[0] and "2026-08" in note[1]


def test_blocked_review_absent_without_data_or_statement():
    from metrics.oversight_view import blocked_review
    row = {"verified": True, "source_url": "u", "period_end": "2026-08-31"}
    assert blocked_review([{**row, "developer": "Anthropic", "blocked_share": None, "blocked_review_quote": "q"},
                           {**row, "developer": "OpenAI", "blocked_share": 0.001}], False) is None


def test_anomalies_are_grouped_into_one_case_per_report():
    from metrics.oversight_view import anomaly_lines
    a = {**E, "real_systems": False, "category": "goal_drift", "context": "real_use"}
    lines = anomaly_lines([a, {**a, "category": "coordination"}, {**E, "category": "third_party_access"},
                           {**a, "verified": False, "source_url": "https://z"}], False)
    assert len(lines) == 1 and "дрейф цілей, координація агентів" in lines[0] and "у реальній роботі" in lines[0]
