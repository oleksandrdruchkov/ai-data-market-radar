"""
ui_chips.py
Графік «Скільки чипів для ШІ поставлено» (під перемикачем «Більше»): наростаючий підсумок з 2022 р.
в еквівалентах H100, стовпчики за виробниками. Дані пише collectors/chip_sales.py.
Виробники звітують із різним запізненням: повним вважається останній квартал, дані за який є
в усіх; пізніші стовпчики бліді.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from collectors.chip_sales import MAKERS

COLORS = {"Nvidia": "#2563EB", "Google": "#EF9F27", "AMD": "#D85A30", "Amazon": "#1D9E75",
          "Huawei": "#7F77DD", "Cambricon": "#64748B"}


def cumulative(rows: pd.DataFrame, measure: str) -> tuple[pd.DataFrame, pd.Timestamp | None]:
    """Чиста функція: (наростаючий підсумок: квартал x виробник, останній повний квартал)."""
    prefix = f"chips_{measure}_q_"
    d = rows[rows["metric_id"].str.startswith(prefix)] if not rows.empty else rows
    if d.empty:
        return pd.DataFrame(), None
    d = d.assign(maker=d["metric_id"].str.removeprefix(prefix), day=pd.to_datetime(d["period_start"]),
                 value=pd.to_numeric(d["value"], errors="coerce"))
    names = {m.lower(): m for m in MAKERS}
    table = d.pivot_table(index="day", columns="maker", values="value", aggfunc="sum").rename(columns=names)
    full_to = min(table[m].last_valid_index() for m in table.columns)
    return table.fillna(0).sort_index().cumsum()[[m for m in MAKERS if m in table.columns]], full_to


def _num(v: float, is_en: bool) -> str:
    s = f"{v:.1f}"
    return s if is_en else s.replace(".", ",")


def figure(h100e: pd.DataFrame, full_to: pd.Timestamp, is_en: bool) -> go.Figure:
    fig = go.Figure()
    labels = [f"{'Q' if is_en else ''}{d.quarter}{' ' if is_en else ' кв. '}{d.year}" for d in h100e.index]
    alpha = [1.0 if d <= full_to else 0.4 for d in h100e.index]
    for maker in h100e.columns:
        fig.add_trace(go.Bar(x=labels, y=h100e[maker] / 1e6, name=maker,
                             marker=dict(color=COLORS.get(maker, "#94a3b8"), opacity=alpha),
                             hovertemplate="%{x} · " + maker + ": %{y:.2f} " + ("M" if is_en else "млн")
                                           + "<extra></extra>"))
    fig.update_layout(barmode="stack", bargap=0.2, height=330, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
                      margin=dict(l=40, r=8, t=8, b=62),
                      font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, traceorder="normal"),
                      yaxis=dict(gridcolor="#f1f5f9", title=None, ticksuffix=" M" if is_en else " млн"),
                      xaxis=dict(tickangle=-90, type="category"))
    return fig


def render_chips(sb, is_en: bool, show_chart) -> None:
    ids = [f"chips_{k}_q_{m.lower()}" for k in ("h100e", "units") for m in MAKERS]
    try:
        rows = pd.DataFrame(sb.table("fct_metric_values").select("metric_id,period_start,value")
                            .in_("metric_id", ids).order("period_start").limit(1000).execute().data or [])
        h100e, full_to = cumulative(rows, "h100e")
        units, _ = cumulative(rows, "units")
    except Exception as ex:
        st.caption(f"⚠️ {type(ex).__name__}: {str(ex)[:200]}")
        return
    if h100e.empty or units.empty:              # даних ще немає - блоку немає
        return
    t = lambda en, ua: en if is_en else ua
    st.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin:14px 0 2px;'>"
                + t("AI chips delivered, running total", "Скільки чипів для ШІ поставлено (разом з 2022)")
                + "</div>", unsafe_allow_html=True)
    n, p = units.loc[full_to].sum() / 1e6, h100e.loc[full_to].sum() / 1e6
    st.markdown(t(f"By {full_to:%d.%m.%Y}: **≈ {_num(n, is_en)} million chips**, with the computing power of "
                  f"**≈ {_num(p, is_en)} million H100**.",
                  f"Станом на {full_to:%d.%m.%Y}: **≈ {_num(n, is_en)} млн чипів**, за потужністю це "
                  f"**≈ {_num(p, is_en)} млн чипів H100**."))
    show_chart(figure(h100e, full_to, is_en))
    st.caption(t("Bar height is computing power in H100 equivalents. Pale bars are incomplete: not every maker "
                 "has data yet. Delivered is not the same as working now. Deliveries before 2022 are not counted; AMD, "
                 "Amazon, Huawei and Cambricon only from 2024. Estimates. Source: Epoch AI (CC BY 4.0).",
                 "Висота стовпчика - потужність в еквівалентах H100. Бліді стовпчики неповні: дані є ще не в усіх "
                 "виробників. Поставлено - не означає, що зараз працює. Поставки до 2022 року не враховані; AMD, "
                 "Amazon, Huawei і Cambricon - лише з 2024. Це оцінки. Джерело: Epoch AI (CC BY 4.0)."))
