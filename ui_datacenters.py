"""
ui_datacenters.py
Графік «Скільки електроенергії можуть споживати дата-центри ШІ» (під перемикачем «Більше», після чипів):
повна потужність відстежуваних Epoch AI об'єктів по кварталах і власниках. Бліді стовпчики -
квартали, які ще не настали (очікуваний графік). Дані пише collectors/data_centers.py.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from collectors.data_centers import OWNERS

COLORS = {"google": "#EF9F27", "meta": "#6366F1", "amazon": "#1D9E75", "spacexsi": "#111827",
          "microsoft": "#0EA5E9", "oracle": "#B91C1C", "coreweave": "#14B8A6", "other": "#CBD5E1"}


def table(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.Timestamp | None]:
    """Чиста функція: (ГВт: квартал x власник, останній квартал, який уже настав)."""
    if rows.empty:
        return pd.DataFrame(), None
    d = rows.assign(owner=rows["metric_id"].str.removeprefix("dc_power_q_"),
                    day=pd.to_datetime(rows["period_start"]),
                    gw=pd.to_numeric(rows["value"], errors="coerce") / 1000)
    t = d.pivot_table(index="day", columns="owner", values="gw", aggfunc="sum").fillna(0).sort_index()
    past = d.loc[~d["is_estimate"].astype(bool), "day"]
    return t, (past.max() if not past.empty else None)


def render_datacenters(sb, is_en: bool, show_chart) -> None:
    ids = [f"dc_power_q_{o}" for o in [*OWNERS.values(), "other"]]
    try:
        rows = pd.DataFrame(sb.table("fct_metric_values").select("metric_id,period_start,value,is_estimate")
                            .in_("metric_id", ids).order("period_start").limit(1000).execute().data or [])
        gw, now = table(rows)
    except Exception as ex:
        st.caption(f"⚠️ {type(ex).__name__}: {str(ex)[:200]}")
        return
    if gw.empty or now is None:                 # даних ще немає - блоку немає
        return
    t = lambda en, ua: en if is_en else ua
    num = lambda v: f"{v:.0f}"
    names = {v: k for k, v in OWNERS.items()} | {"spacexsi": "SpaceX (xAI)", "other": t("others", "інші")}
    order = [*sorted((c for c in gw.columns if c != "other"), key=lambda c: -gw.loc[now, c])]
    order += ["other"] if "other" in gw.columns else []
    st.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin:22px 0 2px;'>"
                + t("Power of large AI data centers", "Електрична потужність великих дата-центрів ШІ")
                + "</div>", unsafe_allow_html=True)
    later = [d for d in (pd.Timestamp(now.year + 1, 12, 31), gw.index.max()) if d in gw.index and d > now]
    line = t(f"By {now:%d.%m.%Y}: **≈ {num(gw.loc[now].sum())} GW**.",
             f"Станом на {now:%d.%m.%Y}: **≈ {num(gw.loc[now].sum())} ГВт**.")
    if later:
        line += t(f" Expected by the end of {later[0].year}: **≈ {num(gw.loc[later[0]].sum())} GW**.",
                  f" Очікується до кінця {later[0].year} року: **≈ {num(gw.loc[later[0]].sum())} ГВт**.")
    st.markdown(line)
    st.markdown("<div style='font-size:.8rem; color:#475569; line-height:1.7;'>" + " &nbsp; ".join(
        f"<span style='white-space:nowrap'><span style='display:inline-block; width:10px; height:10px; "
        f"background:{COLORS[o]};'></span> {names[o]}</span>" for o in order) + "</div>", unsafe_allow_html=True)
    labels = [f"{'Q' if is_en else ''}{d.quarter}{' ' if is_en else ' кв. '}{d.year}" for d in gw.index]
    alpha = [1.0 if d <= now else 0.4 for d in gw.index]
    unit = "GW" if is_en else "ГВт"
    fig = go.Figure([go.Bar(x=labels, y=gw[o], name=names[o], marker=dict(color=COLORS[o], opacity=alpha),
                            hovertemplate="%{x} · " + names[o] + ": %{y:.1f} " + unit + "<extra></extra>")
                     for o in order])
    fig.update_layout(barmode="stack", bargap=0.2, height=330, showlegend=False, paper_bgcolor="#ffffff",
                      plot_bgcolor="#ffffff", margin=dict(l=40, r=8, t=8, b=62),
                      font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                      yaxis=dict(gridcolor="#f1f5f9", title=None, ticksuffix=f" {unit}"),
                      xaxis=dict(tickangle=-90, type="category"))
    show_chart(fig)
    st.caption(t("Total facility power, cooling included: capacity, not measured consumption. Pale bars have "
                 "not happened yet (expected construction schedule). Only large sites tracked by Epoch AI, mostly "
                 "in the US: a minority of the world's AI compute. Estimates. Source: Epoch AI (CC BY 4.0).",
                 "Повна потужність об'єктів разом з охолодженням: це спроможність, а не виміряне споживання. Бліді "
                 "стовпчики ще не настали (очікуваний графік будівництва). Лише великі об'єкти, які відстежує "
                 "Epoch AI, переважно в США: менша частина світових обчислень ШІ. Це оцінки. Джерело: Epoch AI "
                 "(CC BY 4.0)."))
