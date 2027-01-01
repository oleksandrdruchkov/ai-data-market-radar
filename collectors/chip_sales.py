"""
collectors/chip_sales.py
Продані чипи ШІ по кварталах і виробниках (Epoch AI, Data on AI chip sales, CC BY 4.0)
-> fct_metric_values (sql/062_chip_sales.sql):

  chips_h100e_q_{виробник}  продано за квартал, в еквівалентах H100 (медіанна оцінка)
  chips_units_q_{виробник}  продано за квартал, штук (медіанна оцінка)

Дата точки - кінець кварталу. Наростаючий підсумок рахує сторінка (ui_chips.py).
Ряд щоразу перераховується з усього файлу; точки, яких більше немає в файлі, видаляються.

Запуск: python -m collectors.chip_sales
"""

from __future__ import annotations

import io
import os
from datetime import date

import pandas as pd
import requests

from collectors._metric_series import MetricSeriesCollector, SeriesResult
from collectors.epoch_horizons import HEADERS

CSV_URL = "https://epoch.ai/data/ai_chip_sales_timelines_by_chip.csv"
REGION = "GLOBAL"
MAKERS = ("Nvidia", "Google", "AMD", "Amazon", "Huawei", "Cambricon")
MEASURES = {"h100e": "Compute estimate in H100e (median)", "units": "Number of Units"}
COLS = ["Chip manufacturer", "End date", *MEASURES.values()]


def quarterly(df: pd.DataFrame) -> dict[str, list[tuple[date, float]]]:
    """Чиста функція: metric_id -> [(кінець кварталу, сума)]. Новий виробник або зміна колонок -
    помилка, щоб підсумок не став неповним мовчки."""
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Немає колонок {missing}. Наявні: {list(df.columns)}")
    unknown = sorted(set(df["Chip manufacturer"].dropna()) - set(MAKERS))
    if unknown:
        raise ValueError(f"Нові виробники у файлі: {unknown} - додайте їх у MAKERS і sql")
    d = df.assign(day=pd.to_datetime(df["End date"], errors="coerce"),
                  **{k: pd.to_numeric(df[c], errors="coerce") for k, c in MEASURES.items()}).dropna(subset=["day"])
    out = {}
    for measure in MEASURES:
        for (maker, day), value in d.groupby(["Chip manufacturer", "day"])[measure].sum(min_count=1).dropna().items():
            out.setdefault(f"chips_{measure}_q_{maker.lower()}", []).append((day.date(), round(float(value), 1)))
    return out


def load_csv() -> pd.DataFrame:
    path = os.getenv("EPOCH_CHIPS_CSV_PATH", "").strip()
    if path:
        return pd.read_csv(path)
    resp = requests.get(CSV_URL, headers=HEADERS, timeout=120)
    resp.raise_for_status()
    return pd.read_csv(io.BytesIO(resp.content))


class ChipSales(MetricSeriesCollector):
    source = "chip_sales"
    collector_version = "1"
    method_version = "v1"

    def fetch_series(self) -> list[SeriesResult]:
        self.results = [SeriesResult(metric_id=m, region=REGION, points=p) for m, p in quarterly(load_csv()).items()]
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
    ChipSales().run()
