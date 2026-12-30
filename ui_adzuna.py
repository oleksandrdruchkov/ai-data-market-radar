"""Частка ML серед вакансій розробників по країнах: тижневе середнє щоденних значень Adzuna."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

MIN_DAYS = 4   # тиждень із меншою кількістю днів не показуємо: середнє було б випадковим
COLORS = {"US": "#0f172a", "GB": "#2563eb", "DE": "#d97706", "IN": "#16a34a", "SG": "#dc2626"}


def weekly_share(daily: pd.DataFrame) -> pd.DataFrame:
    """period_start, value (частка) -> понеділок тижня та середнє за тиждень."""
    if daily.empty:
        return pd.DataFrame(columns=["week", "value"])
    day = pd.to_datetime(daily["period_start"])
    week = day - pd.to_timedelta(day.dt.weekday, unit="D")
    g = pd.to_numeric(daily["value"]).groupby(week.rename("week")).agg(["mean", "count"])
    return g[g["count"] >= MIN_DAYS]["mean"].rename("value").reset_index()


def share_figure(series: dict[str, pd.DataFrame]) -> go.Figure:
    fig = go.Figure()
    for region, daily in series.items():
        w = weekly_share(daily)
        fig.add_trace(go.Scatter(x=w["week"], y=100 * w["value"], mode="lines+markers", name=region,
                                 line=dict(color=COLORS.get(region), width=2),
                                 hovertemplate=region + " %{x|%d.%m}: %{y:.1f}%<extra></extra>"))
    fig.update_layout(height=240, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
                      margin=dict(l=35, r=10, t=10, b=30), legend=dict(orientation="h", y=1.15),
                      font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                      yaxis=dict(rangemode="tozero", ticksuffix="%", gridcolor="#f1f5f9"),
                      xaxis=dict(tickformat="%d.%m", gridcolor="#f1f5f9"))
    return fig


REGIONS = ("US", "GB", "DE", "IN", "SG")


def fetch_daily(supabase) -> dict[str, pd.DataFrame]:
    """Уся щоденна історія по кожній країні, сторінками по 1000 рядків."""
    out = {}
    for region in REGIONS:
        rows, off = [], 0
        while True:
            page = (supabase.table("fct_metric_values").select("period_start,value")
                    .eq("metric_id", "adzuna_ml_share").eq("region", region)
                    .order("period_start").range(off, off + 999).execute().data or [])
            rows.extend(page)
            if len(page) < 1000:
                break
            off += 1000
        out[region] = pd.DataFrame(rows)
    return out


def latest_shares(series: dict[str, pd.DataFrame]) -> tuple[list[tuple[str, float]], str | None]:
    """Останнє значення кожної країни та найсвіжіша дата."""
    cells, dates = [], []
    for region, daily in series.items():
        if not daily.empty:
            cells.append((region, float(daily["value"].iloc[-1])))
            dates.append(str(daily["period_start"].iloc[-1]))
    return cells, max(dates, default=None)
