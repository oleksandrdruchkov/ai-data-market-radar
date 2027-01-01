"""
collectors/chip_owners.py
Власники чипів ШІ наростаючим підсумком (Epoch AI, Data on AI Chip Owners, CC BY 4.0)
-> fct_metric_values (sql/063_chip_owners.sql):

  chips_h100e_own_{власник}  у власності на кінець кварталу, в еквівалентах H100 (медіана)
  chips_units_own_{власник}  те саме, штук

Файл уже наростаючий, але не в кожного виробника є дані за останні квартали. Тоді для пари
(виробник чипа, власник) переноситься останнє відоме значення, а квартал позначається
is_estimate=true (на сторінці - блідий стовпчик).

Запуск: python -m collectors.chip_owners
"""

from __future__ import annotations

import io
import os
from datetime import date

import pandas as pd
import requests

from collectors._metric_series import SeriesResult
from collectors.chip_sales import MAKERS, REGION, ChipSales
from collectors.epoch_horizons import HEADERS

CSV_URL = "https://epoch.ai/data/ai_chip_owners_cumulative_by_designer.csv"
# у файлі власників колонка штук називається інакше, ніж у файлі продажів
MEASURES = {"h100e": "Compute estimate in H100e (median)", "units": "Number of Units (median)"}
COLS = ["Chip manufacturer", "Owner", "End date", *MEASURES.values(), "Incomplete"]
# назва у файлі -> частина metric_id
OWNERS = {"Google": "google", "Microsoft": "microsoft", "Amazon": "amazon", "Meta": "meta",
          "Oracle": "oracle", "CoreWeave": "coreweave", "xAI": "xai", "China": "china",
          "China (smuggled)": "china_smuggled", "Other": "other"}


def by_owner(df: pd.DataFrame) -> tuple[dict[str, list[tuple[date, float]]], date]:
    """Чиста функція: (metric_id -> [(кінець кварталу, у власності)], останній повний квартал)."""
    missing = [c for c in COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Немає колонок {missing}. Наявні: {list(df.columns)}")
    for column, known in (("Owner", OWNERS), ("Chip manufacturer", MAKERS)):
        unknown = sorted(set(df[column].dropna()) - set(known))
        if unknown:
            raise ValueError(f"Нові значення «{column}» у файлі: {unknown} - додайте їх у код і sql")
    d = df.assign(day=pd.to_datetime(df["End date"], errors="coerce"),
                  partial=df["Incomplete"].astype(str).str.strip().str.lower().eq("true"),
                  **{k: pd.to_numeric(df[c], errors="coerce") for k, c in MEASURES.items()}).dropna(subset=["day"])
    full_to = d[~d["partial"]].groupby("Chip manufacturer")["day"].max().min()
    out = {}
    for measure in MEASURES:
        pairs = d.pivot_table(index="day", columns=["Chip manufacturer", "Owner"], values=measure, aggfunc="sum")
        totals = pairs.sort_index().ffill().fillna(0).T.groupby(level="Owner").sum().T
        for owner in totals.columns:
            out[f"chips_{measure}_own_{OWNERS[owner]}"] = [(day.date(), round(float(v), 1))
                                                          for day, v in totals[owner].items()]
    return out, full_to.date()


def load_csv() -> pd.DataFrame:
    path = os.getenv("EPOCH_CHIP_OWNERS_CSV_PATH", "").strip()
    if path:
        return pd.read_csv(path)
    resp = requests.get(CSV_URL, headers=HEADERS, timeout=120)
    resp.raise_for_status()
    return pd.read_csv(io.BytesIO(resp.content))


class ChipOwners(ChipSales):
    """run() (з прибиранням зниклих точок) - як у ChipSales."""
    source = "chip_owners"

    def fetch_series(self) -> list[SeriesResult]:
        series, full_to = by_owner(load_csv())
        self.results = [SeriesResult(metric_id=m, region=REGION, points=p,
                                     extra={d: {"is_estimate": d > full_to} for d, _ in p})
                        for m, p in series.items()]
        return self.results


if __name__ == "__main__":
    ChipOwners().run()
