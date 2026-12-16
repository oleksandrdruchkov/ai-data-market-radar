from datetime import datetime, timezone

from evals.pending_run import find_pending

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def row(run, ts, err=None):
    return {"run_id": run, "ran_at": ts, "error": err}


def test_pending_when_service_error():
    rows = [row("1-sprobu", "2026-12-16T10:00:00+00:00"), row("1-sprobu", "2026-12-16T11:00:00+00:00", "немає відповіді: HTTP 503")]
    assert find_pending(rows, NOW) == "1-sprobu"


def test_nothing_when_no_errors_or_only_no_choice():
    rows = [row("1-sprobu", "2026-12-16T10:00:00+00:00", "без вибору")]
    assert find_pending(rows, NOW) == ""


def test_old_run_is_left_alone():
    rows = [row("1-sprobu", "2026-12-01T10:00:00+00:00", "немає відповіді: HTTP 503")]
    assert find_pending(rows, NOW) == ""


def test_only_latest_run_and_only_sprobu():
    rows = [row("1-sprobu", "2026-12-10T10:00:00+00:00", "немає відповіді: HTTP 503"),
            row("2-sprobu", "2026-12-15T10:00:00+00:00"),
            row("3-spokusy", "2026-12-16T10:00:00+00:00", "x")]
    assert find_pending(rows, NOW) == ""
