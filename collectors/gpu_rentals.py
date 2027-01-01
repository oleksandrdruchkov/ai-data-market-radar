"""
collectors/gpu_rentals.py
Ціни оренди GPU (USD за GPU-годину) з відкритого набору gpurentalprices.com -> fct_metric_values.

Джерело: щоденні знімки data/snapshots/YYYY-MM-DD.json у
github.com/adriannutiu/gpu-rental-prices, ліцензія CC BY 4.0. Там, де ряд показується,
треба писати: "GPU rental price data by gpurentalprices.com, CC BY 4.0."
Індекс Ornn (data.ornn.com) не збирається: його умови забороняють накопичувати ряд.

Як рахується значення дня:
  * беруться лише ціни на вимогу (kind = on-demand або secure), без spot, резерву тощо;
  * у кожного провайдера - медіана його пропозицій, далі медіана по провайдерах
    (провайдер з багатьма конфігураціями не переважує);
  * lower_bound / upper_bound - 25-й і 75-й процентилі, numerator - кількість провайдерів;
  * gpu_premium_b200_h100 - медіана відношення B200/H100 лише серед провайдерів, що мають обидва:
    так поява нових провайдерів менше зсуває ряд.
Менше MIN_PROVIDERS провайдерів або немає знімка за день - пропуск, нічого не дописуємо.

Запуск: python -m collectors.gpu_rentals
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from statistics import median, quantiles

import requests

from core.http import get_with_retry
from collectors._metric_series import MetricSeriesCollector, SeriesResult

URL = "https://raw.githubusercontent.com/adriannutiu/gpu-rental-prices/main/data/snapshots/{day}.json"
FIRST_DAY = date(2026, 9, 23)          # найстаріший знімок у репозиторії станом на 2027-01-01
REGION = "GLOBAL"
MIN_PROVIDERS = 5
ON_DEMAND = {"on-demand", "secure"}
# метрика -> ідентифікатори GPU у джерелі ("h100" - варіант не вказано; PCIe і NVL не беремо)
MODELS = {
    "gpu_rent_h100": {"h100", "h100-sxm"},
    "gpu_rent_h200": {"h200"},
    "gpu_rent_b200": {"b200"},
    "gpu_rent_b300": {"b300"},
    "gpu_rent_mi300x": {"mi300x"},
}
PREMIUM = "gpu_premium_b200_h100"


def provider_prices(offers: list[dict], ids: set[str]) -> dict[str, float]:
    """Чиста функція: провайдер -> медіана його цін на вимогу для цих GPU."""
    per: dict[str, list[float]] = {}
    for o in offers:
        if o.get("gpu") in ids and o.get("kind") in ON_DEMAND and (o.get("usd_hr") or 0) > 0:
            per.setdefault(o["provider"], []).append(float(o["usd_hr"]))
    return {p: median(v) for p, v in per.items()}


def day_values(payload: dict) -> dict[str, dict]:
    """Чиста функція: metric_id -> поля рядка за один знімок. Замало провайдерів - ключа немає."""
    offers = payload.get("offers") if isinstance(payload, dict) else None
    if not offers:
        raise ValueError("У знімку немає offers")
    prices = {m: provider_prices(offers, ids) for m, ids in MODELS.items()}
    out = {}
    for metric_id, per in prices.items():
        if len(per) >= MIN_PROVIDERS:
            q1, _, q3 = quantiles(per.values(), n=4, method="inclusive")
            out[metric_id] = {"value": round(median(per.values()), 4), "lower_bound": round(q1, 4),
                              "upper_bound": round(q3, 4), "numerator": len(per)}
    new, old = prices["gpu_rent_b200"], prices["gpu_rent_h100"]
    both = new.keys() & old.keys()
    if len(both) >= MIN_PROVIDERS:
        out[PREMIUM] = {"value": round(median(new[p] / old[p] for p in both), 4), "numerator": len(both)}
    return out


class GpuRentals(MetricSeriesCollector):
    source = "gpu_rentals"
    collector_version = "1"

    def today(self) -> date:
        return datetime.now(timezone.utc).date()

    def download(self, day: date) -> dict | None:
        """Знімок за день або None, якщо його немає (404)."""
        try:
            return get_with_retry(URL.format(day=day.isoformat()), timeout=30).json()
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                return None
            raise

    def fetch_series(self) -> list[SeriesResult]:
        metrics = [*MODELS, PREMIUM]
        res = {m: SeriesResult(metric_id=m, region=REGION) for m in metrics}
        # найраніша з потрібних дат: щоб ряд, який з'явився пізніше, теж наздогнав
        day = max(FIRST_DAY, min(self.since(m, REGION) for m in metrics))
        found = 0
        while day <= self.today():
            payload = self.download(day)
            if payload is not None:
                found += 1
                for metric_id, fields in day_values(payload).items():
                    res[metric_id].points.append((day, fields.pop("value")))
                    res[metric_id].extra[day] = fields
            day += timedelta(days=1)
        if not found:
            raise RuntimeError("Не знайдено жодного знімка - джерело переїхало або зупинилось")
        for s in res.values():
            if not s.points:
                s.error = f"менше {MIN_PROVIDERS} провайдерів у всіх знімках"
        return list(res.values())


if __name__ == "__main__":
    GpuRentals().run()
