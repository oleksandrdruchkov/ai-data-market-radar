import math

from metrics.leader_ring import LABS, band, breaches, ring_figure, unconfirmed


def ev(dev, **kw):
    return {"developer": dev, "verified": True, "real_systems": True, "category": "third_party_access", **kw}


def test_breaches_count_only_verified_real_access():
    events = [ev("Anthropic"), ev("Anthropic"), ev("OpenAI", verified=False),
              ev("OpenAI", real_systems=False), ev("OpenAI", category="goal_drift")]
    assert breaches(events) == {"Anthropic": 2}


def test_band_area_equals_share():
    assert math.isclose(1 - band(0.25) ** 2, 0.25)
    assert band(0) == 1.0 and band(None) == 1.0
    assert band(2 / 2200) < 1          # мала ненульова частка видима


def test_figure_marks():
    fig = ring_figure([ev("Anthropic")] * 4, False)
    solid, press = fig.data[2], fig.data[3]
    assert len(solid.r) == 4 and len(press.r) == 4     # Google 3 + OpenAI 1
    assert len(fig.data[0].theta) == len(LABS)


def test_unconfirmed_news():
    def rep(dev, status="unconfirmed", category="third_party_access"):
        return {"developer": dev, "status": status, "category": category}
    reports = [rep("xAI"), rep("xAI", status="confirmed"), rep("xAI", category="goal_drift"), rep("Google")]
    assert unconfirmed(reports) == {"xAI": 1, "Google": 3, "OpenAI": 1}
    assert "OpenAI" not in unconfirmed([], [ev("OpenAI")])      # підтверджено - кружечок замальований
