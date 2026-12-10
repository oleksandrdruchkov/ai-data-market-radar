from metrics.oversight_view import coverage_lines, event_lines

E = {"verified": True, "real_systems": True, "context": "evaluation", "model_name": "M", "summary_ua": "щось",
     "event_date": "2026-01-01", "date_precision": "month", "source_url": "https://x"}
C = {"verified": True, "developer": "OpenAI", "scope": "API", "period_end": "2026-07-21", "measure": "eligible",
     "measured_by": "external", "share_low": 0.75, "share_high": 0.94, "source_url": "https://y"}


def test_only_verified_real_events_are_counted():
    head, lines = event_lines([E, {**E, "verified": False}, {**E, "real_systems": False}], False)
    assert "не менше 1" in head and len(lines) == 1 and "2026-01," in lines[0]
    assert event_lines([{**E, "verified": False}], False) == (None, [])


def test_coverage_keeps_latest_and_range():
    old = {**C, "period_end": "2026-05-01", "share_low": 0.5, "share_high": 0.5}
    lines = coverage_lines([C, old], False)
    assert len(lines) == 1 and "75–94%" in lines[0] and "зовнішня оцінка" in lines[0]
    assert coverage_lines([{**C, "verified": False}], True) == []
