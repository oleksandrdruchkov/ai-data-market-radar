"""
collectors/data_centers.py
Електрична потужність великих дата-центрів ШІ по кварталах і власниках (Epoch AI, AI data centers,
CC BY 4.0) -> fct_metric_values (sql/064_data_centers.sql):

  dc_power_q_{власник}  повна потужність об'єктів на кінець кварталу, МВт ("Power (MW)": разом з
                        охолодженням; "IT power" і "Current power" у файлі - без нього)

is_estimate=true - квартал ще не настав: це очікуваний графік будівництва за Epoch.
Запуск: python -m collectors.data_centers
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from datetime import date

import pandas as pd
import requests

from collectors._metric_series import SeriesResult
from collectors.chip_sales import REGION, ChipSales
from collectors.epoch_horizons import HEADERS

ZIP_URL = "https://epoch.ai/data/data_centers/data_centers.zip"
# власник у файлі -> частина metric_id; решта (і невизначені) - "other"
OWNERS = {"Google": "google", "Meta": "meta", "Amazon": "amazon", "SpaceXSI": "spacexsi",
          "Microsoft": "microsoft", "Oracle": "oracle", "CoreWeave": "coreweave"}
FIRST, LAST = "2023-03-31", "2028-12-31"


def by_quarter(timelines: pd.DataFrame, centers: pd.DataFrame) -> dict[str, list[tuple[date, float]]]:
    """Чиста функція: metric_id -> [(кінець кварталу, МВт)]."""
    for name, df, need in (("timelines", timelines, ["Data center", "Date", "Power (MW)"]),
                           ("data_centers", centers, ["Name", "Owner"])):
        missing = [c for c in need if c not in df.columns]
        if missing:
            raise ValueError(f"{name}: немає колонок {missing}. Наявні: {list(df.columns)}")
    owner = {n: re.sub(r"\s*#\w+", "", str(o)).strip() for n, o in zip(centers["Name"], centers["Owner"])}
    t = timelines.assign(day=pd.to_datetime(timelines["Date"], errors="coerce"),
                         mw=pd.to_numeric(timelines["Power (MW)"], errors="coerce")).dropna(subset=["day", "mw"])
    # стан кожного об'єкта тримається до наступного запису про нього
    sites = t.sort_values("day").pivot_table(index="day", columns="Data center", values="mw",
                                             aggfunc="last").ffill()
    ends = pd.date_range(FIRST, LAST, freq="QE")
    state = sites.reindex(sites.index.union(ends)).ffill().loc[ends].fillna(0)
    groups = [OWNERS.get(owner.get(c), "other") for c in state.columns]
    totals = state.T.groupby(groups).sum().T
    return {f"dc_power_q_{g}": [(d.date(), round(float(v), 1)) for d, v in totals[g].items()]
            for g in totals.columns}


def load_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    path = os.getenv("EPOCH_DC_ZIP_PATH", "").strip()
    if path:
        source = path
    else:
        resp = requests.get(ZIP_URL, headers=HEADERS, timeout=120)
        resp.raise_for_status()
        source = io.BytesIO(resp.content)
    with zipfile.ZipFile(source) as z:
        return (pd.read_csv(io.BytesIO(z.read("data_center_timelines.csv"))),
                pd.read_csv(io.BytesIO(z.read("data_centers.csv"))))


class DataCenters(ChipSales):
    """run() (з прибиранням зниклих точок) - як у ChipSales."""
    source = "data_centers"

    def fetch_series(self) -> list[SeriesResult]:
        today = date.today()
        self.results = [SeriesResult(metric_id=m, region=REGION, points=p,
                                     extra={d: {"is_estimate": d > today} for d, _ in p})
                        for m, p in by_quarter(*load_tables()).items()]
        return self.results


if __name__ == "__main__":
    DataCenters().run()
