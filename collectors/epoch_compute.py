"""
collectors/epoch_compute.py
Обчислення на навчання моделей (Epoch AI, Notable AI Models, CC BY 4.0) -> fct_metric_values
(sql/052_train_compute.sql):

  train_compute_x_gpt2  у скільки разів більше обчислень пішло на навчання найбільшої на дату
                        моделі, ніж GPT-2 (1.5B). Точка - дата виходу моделі, що побила рекорд.

Для багатьох закритих моделей обчислення не оприлюднені, тому ряд - нижня межа.
Ряд щоразу перераховується з усього файлу; точки, яких більше немає в розрахунку, видаляються.

Запуск: python -m collectors.epoch_compute
"""

from __future__ import annotations

import io
import os
from datetime import date

import pandas as pd
import requests

from collectors._metric_series import MetricSeriesCollector, SeriesResult
from collectors.epoch_horizons import HEADERS

CSV_URL = "https://epoch.ai/data/notable_ai_models.csv"
METRIC = "train_compute_x_gpt2"
REGION = "GLOBAL"
ANCHOR = "GPT-2 (1.5B)"
COLS = ["Model", "Publication date", "Training compute (FLOP)"]


def compute_frontier(df: pd.DataFrame) -> list[tuple[date, float]]:
    """Рекорди обчислень на навчання, у разах від GPT-2; перша точка - сам GPT-2 (= 1)."""
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Немає колонок {missing}. Наявні: {list(df.columns)}")
    d = df.assign(day=pd.to_datetime(df["Publication date"], errors="coerce"),
                  flop=pd.to_numeric(df["Training compute (FLOP)"], errors="coerce")).dropna(subset=["day", "flop"])
    anchor = d[d["Model"] == ANCHOR]
    if anchor.empty:
        raise ValueError(f"Немає моделі {ANCHOR} з обчисленнями - формат файлу змінився")
    start, base = anchor["day"].iloc[0], float(anchor["flop"].iloc[0])
    out, best = [(start.date(), 1.0)], base
    for day, flop in d[d["day"] > start].groupby("day")["flop"].max().items():
        if flop > best:
            best = float(flop)
            out.append((day.date(), round(best / base, 4)))
    return out


def load_csv() -> pd.DataFrame:
    path = os.getenv("EPOCH_MODELS_CSV_PATH", "").strip()
    if path:
        return pd.read_csv(path)
    resp = requests.get(CSV_URL, headers=HEADERS, timeout=120)
    resp.raise_for_status()
    return pd.read_csv(io.BytesIO(resp.content))


class EpochCompute(MetricSeriesCollector):
    source = "epoch_compute"
    collector_version = "1"
    method_version = "v1"

    def fetch_series(self) -> list[SeriesResult]:
        res = SeriesResult(metric_id=METRIC, region=REGION, points=compute_frontier(load_csv()))
        self.results = [res]
        return self.results

    def run(self) -> dict:
        self.results = []
        stats = super().run()
        if stats["failed"] or not self.results:     # файл не прочитано - старі точки не чіпаємо
            return stats
        for s in self.results:
            self.db.delete_not_in("fct_metric_values", eq={"metric_id": s.metric_id, "region": REGION},
                                  column="period_start", keep=[d.isoformat() for d, _ in s.points])
        return stats


if __name__ == "__main__":
    EpochCompute().run()
