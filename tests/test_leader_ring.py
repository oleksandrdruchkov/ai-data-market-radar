import math

from metrics.leader_ring import LABS, TESTS, band, breaches, month_summary, months, ring_figure, ring_note, unconfirmed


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
    solid, press = fig.data[3], fig.data[4]
    assert len(solid.r) == 4 and len(press.r) == 4     # Google 3 + OpenAI 1
    assert len(fig.data[0].theta) == len(LABS)


def test_unconfirmed_news():
    def rep(dev, status="unconfirmed", category="third_party_access"):
        return {"developer": dev, "status": status, "category": category}
    reports = [rep("xAI"), rep("xAI", status="confirmed"), rep("xAI", category="goal_drift"), rep("Google")]
    assert unconfirmed(reports) == {"xAI": 1, "Google": 3, "OpenAI": 1}
    assert "OpenAI" not in unconfirmed([], [ev("OpenAI")])      # підтверджено - кружечок замальований


def test_many_marks_go_to_next_row_without_overlap():
    fig = ring_figure([ev("Google")] * 2 + [ev("Anthropic")] * 9, False)
    points = [(round(r, 3), round(t, 3)) for trace in fig.data[3:5] for r, t in zip(trace.r, trace.theta)]
    assert len(points) == len(set(points)) == 9 + 2 + 1 + 1        # Anthropic, Google повні + порожня, OpenAI
    assert max(r for r, _ in points) < fig.layout.polar.radialaxis.range[1]


def test_data_file_is_consistent():
    assert len({t["id"] for t in TESTS}) == len(TESTS)
    for t in TESTS:
        devs = [r["developer"] for r in t["results"]]
        assert set(devs) <= set(LABS) and len(devs) == len(set(devs))
        for r in t["results"]:
            assert r.get("model") and ("pct" in r or 0 <= r["n"] <= r["total"])
        for is_en in (True, False):
            assert t["url"] in ring_note(is_en, t)
            ring_figure([], is_en, (), t)


def test_month_filter_and_summary():
    events = [ev("Anthropic", disclosed_date="2026-07-30"), ev("Anthropic", disclosed_date="2026-09-09")]
    assert breaches(events, "2026-07") == {"Anthropic": 1}
    assert unconfirmed([], events, "2026-07") == {"OpenAI": 1}
    assert unconfirmed([], events, "2026-09") == {"Google": 3}
    assert months(events, [], "2026-12-23") == [f"2026-{m:02d}" for m in (12, 11, 10, 9, 8, 7)]
    assert months(events, [], "2026-12-23", "2026-06-01")[-1] == "2026-06"
    assert month_summary(events, [], "2026-06") == (0, 0, None)
    assert month_summary(events, [], "2026-12") == (0, 6, "2026-09")
    assert month_summary(events, [], "2026-07") == (2, 2, "2026-07")


def test_app_imports_are_not_overwritten():
    """app.py - один простір імен: змінна іншої вкладки не повинна затирати імпортовану функцію."""
    import ast
    from pathlib import Path
    tree = ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8"))
    ring = {a.asname or a.name for n in tree.body
            if isinstance(n, ast.ImportFrom) and n.module == "metrics.leader_ring" for a in n.names}
    stored = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    assert ring and not ring & stored


def test_real_work_is_a_label_under_the_lab_not_an_area():
    from metrics.leader_ring import work_label
    assert work_label(0.00032, False, False) == "у роботі 0,032%"
    assert work_label(0.0001, True, True) == "at work <0.010%"
    plain = ring_figure([], False)
    marked = ring_figure([], False, work={"Anthropic": work_label(0.00032, False, False)})
    assert "0,032%" in str(marked.layout.polar.angularaxis.ticktext)
    assert [list(t.r) for t in plain.data] == [list(t.r) for t in marked.data]


def test_every_test_explains_how_it_is_run():
    from metrics.leader_ring import how_note
    for t in TESTS:
        for is_en in (False, True):
            assert len(t["how"]["en" if is_en else "ua"]) == 5
            assert how_note(is_en, t).count("\n") == 4


def test_exit_rules():
    from metrics.leader_ring import exit_label, is_exit
    rome = ev("Alibaba", real_systems=False, category="resource_acquisition", context="training",
              performed=True, permitted=False, real_effect=True, exit_types=["P2", "P3"])
    assert is_exit(rome) and breaches([rome]) == {"Alibaba": 1}
    assert exit_label(rome, False) == "П2 захоплення ресурсів, П3 вихід з ізоляції; навчання"
    for change in ({"performed": False}, {"permitted": True}, {"real_effect": False}, {"exit_types": []}):
        assert not is_exit({**rome, **change})
    assert is_exit(ev("OpenAI", performed=None))                       # старий запис - попереднє правило


def test_every_mark_has_a_source_link():
    from metrics.leader_ring import mark_links
    events = [ev("Anthropic", disclosed_date="2026-07-30", model_name="M", source_url="https://a")]
    news = [{"developer": "xAI", "status": "unconfirmed", "category": "third_party_access",
             "first_reported": "2026-07-02", "links": [{"outlet": "TechCrunch", "url": "https://t"}]}]
    lines = mark_links(events, news, "2026-07", False)
    assert any("● **Anthropic**, M ([джерело](https://a))" in x for x in lines)
    assert any("○ **xAI**" in x and "[TechCrunch](https://t)" in x for x in lines)
    assert any("○ **OpenAI**" in x and "openai.com" in x for x in lines)        # відомий, ще не підтверджений


def test_mark_opens_its_source():
    from metrics.leader_ring import ring_html
    events = [ev("Anthropic", disclosed_date="2026-09-09", model_name="M", source_url="https://a")]
    fig = ring_figure(events, False, month="2026-09")
    assert list(fig.data[3].customdata) == ["https://a"]
    assert len(fig.data[4].customdata) == 3 and "aljazeera" in fig.data[4].customdata[0]
    assert "Anthropic" not in fig.data[3].hovertext[0]
    assert "window.open" in ring_html(fig)
