"""Збирач цін оренди GPU: чисті функції та обхід знімків без мережі й бази."""

from datetime import date

import pytest

from collectors import gpu_rentals as g


def offer(provider, gpu, price, kind="on-demand"):
    return {"provider": provider, "gpu": gpu, "usd_hr": price, "kind": kind}


def snapshot(n):
    return {"offers": [o for i in range(n) for o in (offer(f"p{i}", "h100", 2.0 + i), offer(f"p{i}", "b200", 2 * (2.0 + i)))]}


def test_provider_median_ignores_spot_and_other_variants():
    offers = [offer("a", "h100", 2), offer("a", "h100-sxm", 4), offer("a", "h100", 1, "spot"),
              offer("b", "h100-pcie", 9), offer("c", "h100", 5, "secure"), offer("d", "h100", 0)]
    assert g.provider_prices(offers, g.MODELS["gpu_rent_h100"]) == {"a": 3, "c": 5}


def test_day_values():
    v = g.day_values(snapshot(5))
    assert v["gpu_rent_h100"] == {"value": 4.0, "lower_bound": 3.0, "upper_bound": 5.0, "numerator": 5}
    assert v[g.PREMIUM] == {"value": 2.0, "numerator": 5}
    assert "gpu_rent_b300" not in v


def test_too_few_providers_and_empty_snapshot():
    assert g.day_values(snapshot(4)) == {}
    with pytest.raises(ValueError):
        g.day_values({"offers": []})


class Fake(g.GpuRentals):
    def __init__(self, days):
        super().__init__(db=object())
        self.days = days

    def since(self, metric_id, region):
        return date(2019, 1, 1)

    def today(self):
        return date(2026, 9, 26)

    def download(self, day):
        return self.days.get(day)


def test_missing_day_stays_missing():
    series = {s.metric_id: s for s in Fake({date(2026, 9, 23): snapshot(5), date(2026, 9, 25): snapshot(5)}).fetch_series()}
    assert [d for d, _ in series["gpu_rent_h100"].points] == [date(2026, 9, 23), date(2026, 9, 25)]
    assert series["gpu_rent_b300"].error


def test_no_snapshots_is_an_error():
    with pytest.raises(RuntimeError):
        Fake({}).fetch_series()
