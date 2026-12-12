"""
collectors/epoch_extra.py
Два ряди з того самого архіву Epoch AI, що й collectors/epoch_horizons.py (CC BY 4.0),
-> fct_metric_values (sql/036_epoch_rli_open_lag.sql):

  rli_frontier          % проєктів Remote Labor Index, виконаних повністю: рекорд на дату
                        випуску моделі, яка його встановила
  open_weight_lag_days  коли модель з відкритими вагами встановлює рекорд ECI серед відкритих:
                        скільки днів тому перша закрита модель уже мала не менший ECI

Відставання рахується за точковими оцінками ECI (довірчі інтервали можуть перетинатися).
Моделі з групою доступу "Other" (вагам невідомий статус) не враховуються.
Ряди щоразу перераховуються з усього архіву; точки, яких більше немає в розрахунку, видаляються.

Запуск: python -m collectors.epoch_extra
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from collectors._metric_series import MetricSeriesCollector, SeriesResult
from collectors.epoch_horizons import load_zip_bytes, read_csv

RLI_CSV = "rli_external.csv"
ECI_CSV = "eci_scores.csv"
REGION = "GLOBAL"


def rli_frontier(df: pd.DataFrame) -> list[tuple[date, float]]:
    """Рекорди RLI у відсотках за датою випуску. У файлі Score - частка 0..1."""
    d = df.assign(day=pd.to_datetime(df["Release date"], errors="coerce"),
                  score=pd.to_numeric(df["Score"], errors="coerce")).dropna(subset=["day", "score"])
    if ((d["score"] < 0) | (d["score"] > 1)).any():
        raise ValueError("RLI: Score поза 0..1 - формат файлу змінився")
    out, best = [], float("-inf")
    for day, score in d.groupby("day")["score"].max().items():
        if score > best:
            best = score
            out.append((day.date(), round(float(score) * 100, 4)))
    return out


def open_weight_lag(df: pd.DataFrame) -> list[tuple[date, float]]:
    d = df.assign(day=pd.to_datetime(df["date"], errors="coerce"),
                  score=pd.to_numeric(df["eci"], errors="coerce")).dropna(subset=["day", "score"])
    closed = d[d["Accessibility group"] == "Closed weights"]
    opened = d[d["Accessibility group"] == "Open weights"]
    out, best = [], float("-inf")
    for day, score in opened.groupby("day")["score"].max().items():
        if score <= best:
            continue
        best = score
        reached = closed.loc[closed["score"] >= score, "day"]
        if len(reached):   # якщо жодна закрита модель ще не досягла - відставання не визначене
            out.append((day.date(), float((day - reached.min()).days)))
    return out


SERIES = (
    ("rli_frontier", RLI_CSV, ["Release date", "Score"], rli_frontier),
    ("open_weight_lag_days", ECI_CSV, ["date", "eci", "Accessibility group"], open_weight_lag),
)


class EpochExtra(MetricSeriesCollector):
    source = "epoch_extra"
    collector_version = "1"
    method_version = "v1"

    def fetch_series(self) -> list[SeriesResult]:
        blob = load_zip_bytes()
        out = []
        for metric_id, name, cols, calc in SERIES:
            res = SeriesResult(metric_id=metric_id, region=REGION)
            try:
                res.points = calc(read_csv(blob, name, cols))
                if not res.points:
                    res.error = f"{name}: жодної точки"
            except Exception as e:
                res.error = f"{type(e).__name__}: {e}"
            out.append(res)
        self.results = out
        return out

    def run(self) -> dict:
        self.results = []
        stats = super().run()
        if stats["failed"]:
            return stats
        for s in self.results:
            self.db.delete_not_in("fct_metric_values", eq={"metric_id": s.metric_id, "region": REGION},
                                  column="period_start", keep=[d.isoformat() for d, _ in s.points])
        return stats


if __name__ == "__main__":
    EpochExtra().run()
