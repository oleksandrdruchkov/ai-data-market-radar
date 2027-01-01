"""
ui_chips.py
Графік «Скільки чипів для ШІ поставлено» (під перемикачем «Більше»): наростаючий підсумок з 2022 р.
в еквівалентах H100. Перемикач під графіком: стовпчики за виробниками (collectors/chip_sales.py)
або за власниками (collectors/chip_owners.py).
Виробники звітують із різним запізненням: повним вважається останній квартал, дані за який є
в усіх; пізніші стовпчики бліді.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from collectors.chip_owners import OWNERS
from collectors.chip_sales import MAKERS

COLORS = {"Nvidia": "#2563EB", "Google": "#EF9F27", "AMD": "#D85A30", "Amazon": "#1D9E75",
          "Huawei": "#7F77DD", "Cambricon": "#64748B", "Microsoft": "#0EA5E9", "Meta": "#6366F1", "Oracle": "#B91C1C",
          "CoreWeave": "#14B8A6", "xAI": "#111827", "China": "#DB2777", "China (smuggled)": "#F9A8D4",
          "Other": "#CBD5E1"}
OWNER_UA = {"China": "Китай", "China (smuggled)": "Китай (в обхід експортного контролю)", "Other": "інші"}
OWNER_EN = {"China (smuggled)": "China (outside export controls)", "Other": "others"}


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


def owned(rows: pd.DataFrame, measure: str) -> tuple[pd.DataFrame, pd.Timestamp | None]:
    """Чиста функція: (у власності: квартал x власник, останній повний квартал). Дані вже наростаючі."""
    prefix = f"chips_{measure}_own_"
    d = rows[rows["metric_id"].str.startswith(prefix)] if not rows.empty else rows
    if d.empty:
        return pd.DataFrame(), None
    d = d.assign(owner=d["metric_id"].str.removeprefix(prefix), day=pd.to_datetime(d["period_start"]),
                 value=pd.to_numeric(d["value"], errors="coerce"))
    names = {v: k for k, v in OWNERS.items()}
    table = d.pivot_table(index="day", columns="owner", values="value", aggfunc="sum").rename(columns=names)
    full_to = d.loc[~d["is_estimate"].astype(bool), "day"].max()
    return table.fillna(0).sort_index()[[o for o in OWNERS if o in table.columns]], full_to


def _num(v: float, is_en: bool) -> str:
    s = f"{v:.1f}"
    return s if is_en else s.replace(".", ",")


def figure(h100e: pd.DataFrame, full_to: pd.Timestamp, is_en: bool, names: dict | None = None) -> go.Figure:
    fig = go.Figure()
    labels = [f"{'Q' if is_en else ''}{d.quarter}{' ' if is_en else ' кв. '}{d.year}" for d in h100e.index]
    alpha = [1.0 if d <= full_to else 0.4 for d in h100e.index]
    for maker in h100e.columns:
        label = (names or {}).get(maker, maker)
        fig.add_trace(go.Bar(x=labels, y=h100e[maker] / 1e6, name=label,
                             marker=dict(color=COLORS.get(maker, "#94a3b8"), opacity=alpha),
                             hovertemplate="%{x} · " + label + ": %{y:.2f} " + ("M" if is_en else "млн")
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
    own_ids = [f"chips_{k}_own_{o}" for k in ("h100e", "units") for o in OWNERS.values()]
    try:
        def read(metric_ids):
            return pd.DataFrame(sb.table("fct_metric_values").select("metric_id,period_start,value,is_estimate")
                                .in_("metric_id", metric_ids).order("period_start").limit(1000).execute().data or [])
        rows, own_rows = read(ids), read(own_ids)       # окремо: разом не вмістилось би в 1000 рядків
        h100e, full_to = cumulative(rows, "h100e")
        units, _ = cumulative(rows, "units")
        own_h100e, own_to = owned(own_rows, "h100e")
        own_units, _ = owned(own_rows, "units")
    except Exception as ex:
        st.caption(f"⚠️ {type(ex).__name__}: {str(ex)[:200]}")
        return
    if h100e.empty or units.empty:              # даних ще немає - блоку немає
        return
    t = lambda en, ua: en if is_en else ua
    st.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin:14px 0 2px;'>"
                + t("AI chips delivered, running total", "Скільки чипів для ШІ поставлено (разом з 2022)")
                + "</div>", unsafe_allow_html=True)
    box = st.container()                        # графік стоїть над перемикачем
    by_owner = False
    if not own_h100e.empty and not own_units.empty:
        views = [t("by maker", "за виробниками"), t("by owner", "за власниками")]
        pick = st.radio(t("Chart view", "Вигляд графіка"), [0, 1], format_func=lambda i: views[i],
                        horizontal=True, label_visibility="collapsed", key="chips_view")
        by_owner = pick == 1
    if by_owner:
        h100e, units, full_to = own_h100e, own_units, own_to
        h100e = h100e[h100e.loc[full_to].sort_values(ascending=False).index]    # найбільші внизу стовпчика
    n, p = units.loc[full_to].sum() / 1e6, h100e.loc[full_to].sum() / 1e6
    with box:
        st.markdown(t(f"By {full_to:%d.%m.%Y}: **≈ {_num(n, is_en)} million chips**, with the computing power of "
                      f"**≈ {_num(p, is_en)} million H100**.",
                      f"Станом на {full_to:%d.%m.%Y}: **≈ {_num(n, is_en)} млн чипів**, за потужністю це "
                      f"**≈ {_num(p, is_en)} млн чипів H100**."))
        names = (OWNER_EN if is_en else OWNER_UA) if by_owner else None
        fig = figure(h100e, full_to, is_en, names)
        if by_owner:        # десять назв не вміщаються в легенду графіка на телефоні - вона окремим рядком
            fig.update_layout(showlegend=False)
            st.markdown("<div style='font-size:.8rem; color:#475569; line-height:1.7;'>" + " &nbsp; ".join(
                f"<span style='white-space:nowrap'><span style='display:inline-block; width:10px; height:10px; "
                f"background:{COLORS[o]};'></span> {names.get(o, o)}</span>" for o in h100e.columns)
                + "</div>", unsafe_allow_html=True)
        show_chart(fig)
    if by_owner:
        st.caption(t("Bar height is computing power in H100 equivalents. Pale bars are incomplete: not every "
                     "owner's data is there yet. Compute rented from a cloud company counts for that company, not "
                     "for the AI lab. Separate estimates, so totals differ from the by-maker view by a few percent. "
                     "Deliveries before 2022 are not counted. Source: Epoch AI (CC BY 4.0).",
                     "Висота стовпчика - потужність в еквівалентах H100. Бліді стовпчики неповні: дані про власників "
                     "є ще не всі. Орендовані в хмарній компанії потужності рахуються за нею, а не за лабораторією "
                     "ШІ. Це окремі оцінки, тому підсумок на кілька відсотків відрізняється від вигляду «за "
                     "виробниками». Поставки до 2022 року не враховані. Джерело: Epoch AI (CC BY 4.0)."))
    else:
        st.caption(t("Bar height is computing power in H100 equivalents. Pale bars are incomplete: not every maker "
                     "has data yet. Delivered is not the same as working now. Deliveries before 2022 are not counted; "
                     "AMD, Amazon, Huawei and Cambricon only from 2024. Estimates. Source: Epoch AI (CC BY 4.0).",
                     "Висота стовпчика - потужність в еквівалентах H100. Бліді стовпчики неповні: дані є ще не в усіх "
                     "виробників. Поставлено - не означає, що зараз працює. Поставки до 2022 року не враховані; AMD, "
                     "Amazon, Huawei і Cambricon - лише з 2024. Це оцінки. Джерело: Epoch AI (CC BY 4.0)."))
