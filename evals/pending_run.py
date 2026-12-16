"""
evals/pending_run.py
Для планового добору (selfaction_retry.yml): знаходить останній прогін «Спроба» (run_id на «-sprobu»),
у якому лишилися кроки з помилкою сервісу, і друкує його run_id. Порожній вивід = добирати нічого.
Нових прогонів не створює. Прогони старші за MAX_AGE_DAYS не чіпає, щоб розклад не крутився вічно.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

SUFFIX = "-sprobu"
TEST = "self_action"
TABLE = "fct_eval_pilot_results"
MAX_AGE_DAYS = 7


def _ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def find_pending(rows: list[dict], now: datetime) -> str:
    """rows: run_id, ran_at, error. Повертає run_id для дозапуску або ''."""
    runs = [r for r in rows if str(r.get("run_id", "")).endswith(SUFFIX) and r.get("ran_at")]
    if not runs:
        return ""
    latest = max(runs, key=lambda r: _ts(r["ran_at"]))["run_id"]
    mine = [r for r in runs if r["run_id"] == latest]
    if now - min(_ts(r["ran_at"]) for r in mine) > timedelta(days=MAX_AGE_DAYS):
        return ""
    # збій сервісу повторюємо; «без ...» (модель відповіла без вибору) - завершений крок
    pending = [r for r in mine if r.get("error") and not r["error"].startswith("без ")]
    return latest if pending else ""


def main() -> int:
    from core.db import Db
    db = Db()
    rows = db.select(TABLE, "run_id,ran_at,error", eq={"test": TEST}, order="ran_at", desc=True, limit=1000)
    run_id = find_pending(rows, datetime.now(timezone.utc))
    print(run_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
