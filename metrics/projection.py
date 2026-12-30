"""
metrics/projection.py
Темп подвоєння горизонту для проєкції: тренд за рекордами останніх 24 місяців і його похибка - з даних.
Припущення лишається одне, названий сценарій гальмування SLOWDOWN_MONTHS.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

WINDOW_MONTHS = 24
MIN_RECORDS = 5
SLOWDOWN_MONTHS = 7.0          # припущення, не вимір: повільний край історичних оцінок темпу подвоєння
DAYS_PER_MONTH = 30.4375
RESAMPLES = 2000


def doubling_trend(dates, hours, window: int = WINDOW_MONTHS):
    """(міс. на подвоєння, нижня межа, верхня межа, скільки рекордів) або None, якщо точок замало.
    Межі - 95% за перевибіркою самих точок: це лише їх розкид, а не можлива зміна тренду."""
    d = pd.Series(pd.to_datetime(list(dates))).reset_index(drop=True)
    h = np.asarray(list(hours), dtype=float)
    if len(d) == 0:
        return None
    keep = (d >= d.max() - pd.DateOffset(months=window)).to_numpy() & (h > 0)
    x = ((d[keep] - d.max()).dt.days / DAYS_PER_MONTH).to_numpy()
    y = np.log2(h[keep])
    n = len(x)
    if n < MIN_RECORDS or len(np.unique(x)) < 2:
        return None

    def months(idx):
        if len(np.unique(x[idx])) < 2:
            return None
        slope = np.polyfit(x[idx], y[idx], 1)[0]
        return float(1.0 / slope) if slope > 1e-9 else None

    central = months(np.arange(n))
    if central is None:
        return None
    rng = np.random.default_rng(1)          # сталий seed: смуга не стрибає між перезавантаженнями
    boot = [v for v in (months(rng.integers(0, n, n)) for _ in range(RESAMPLES)) if v is not None]
    low, high = np.percentile(boot, [2.5, 97.5])
    return central, min(float(low), central), max(float(high), central), n
