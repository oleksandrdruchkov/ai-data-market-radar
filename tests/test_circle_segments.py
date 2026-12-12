import pytest

from metrics.circle_segments import CONTROL, OUT, OVERSIGHT, UNCONFIRMED, human_review_notes, segments


def total(s):
    return sum(v for v in s.values() if v is not None)


@pytest.mark.parametrize("args", [(0.00032,), (0.01, 0.2, 0.3), (0.0, None, 0.5), (1.0,)])
def test_circle_is_always_100_percent(args):
    assert total(segments(*args)) == pytest.approx(1.0)


def test_missing_measure_is_none_not_zero():
    s = segments(0.00032)
    assert s[CONTROL] is None and s[OVERSIGHT] is None
    assert s[UNCONFIRMED] == pytest.approx(0.99968)
    assert s[OUT] == 0.00032


@pytest.mark.parametrize("args", [(0.5, 0.4, 0.2), (-0.1,)])
def test_impossible_shares_rejected(args):
    with pytest.raises(ValueError):
        segments(*args)


def test_human_review_note_latest_verified_only():
    row = {"developer": "A", "scope": "p", "source_url": "u", "verified": True}
    rows = [{**row, "period_end": "2026-07-31", "human_reviews_per_week": 10},
            {**row, "period_end": "2026-08-31", "human_reviews_per_week": 50},
            {**row, "period_end": "2026-09-30", "human_reviews_per_week": 99, "verified": False},
            {**row, "scope": "q", "period_end": "2026-08-31", "human_reviews_per_week": None}]
    notes = human_review_notes(rows, True)
    assert len(notes) == 1 and "about 50 " in notes[0] and "not a share" in notes[0]
