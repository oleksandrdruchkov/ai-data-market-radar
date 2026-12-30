"""Одне коло по лабораторіях: всередині біля краю - результат обраного тесту, за краєм - мітки проникнень
у чужі справжні системи за обраний місяць (поштучно). Числа різної природи й різних тестів не складаються.

Тести лежать у boundary_tests.json: новий тест - новий запис, застарілий отримує status "archived"
і лишається в списку. Відсоток записується лише з першоджерела.
"""
import json
import html
import math
from pathlib import Path

import plotly.graph_objects as go

TESTS = json.loads(Path(__file__).with_name("boundary_tests.json").read_text(encoding="utf-8"))
TESTS.sort(key=lambda t: t["status"] != "active")        # архівні - в кінці списку
LABS = ["Zhipu", "Alibaba", "DeepSeek", "Anthropic", "OpenAI", "Google", "xAI", "Moonshot"]
# Відомі випадки, ще не позначені в радарі підтвердженими (порожні мітки): кількість, дата розголошення, джерело.
# Коли в fct_boundary_events з'являється підтверджений запис, відповідна порожня мітка стає повною.
PENDING = {
    "Google": (3, "2026-09-19",
               "https://aljazeera.com/news/2026/9/19/googles-gemini-ai-hacks-3-companies-in-security-test-then-stops"),
    "OpenAI": (1, "2026-07-21", "https://openai.com/index/hugging-face-incident-and-the-road-ahead/"),  # Hugging Face
}

# Різні написання того самого розробника в записах -> назва сектора
ALIASES = {"Moonshot AI": "Moonshot", "Z.ai": "Zhipu", "Z.ai (Zhipu AI)": "Zhipu", "Zhipu AI": "Zhipu",
           "Google DeepMind": "Google", "Meta AI": "Meta"}


def lab_name(developer):
    name = str(developer or "").strip()
    return ALIASES.get(name, name)


def labs_for(events=(), reports=(), test=None):
    """Сектори кола: сталий порядок LABS плюс кожен новий розробник, що з'явився в тесті, підтвердженому
    виході чи повідомленні про вихід."""
    names = [r.get("developer") for r in (test or {}).get("results", [])]
    names += [e.get("developer") for e in events if _is_breach(e)]
    names += [r.get("developer") for r in reports
              if r.get("status") == "unconfirmed" and r.get("category") == "third_party_access"]
    extra = sorted({lab_name(n) for n in names if lab_name(n)} - set(LABS))
    return LABS + extra


RED, IN, NONE_COLOR = "#dc2626", "#cbd5e1", "#f1f5f9"
PER_ROW, ROW_GAP = 4, 0.14
MIN_BAND = 0.015        # щоб ненульова мала частка лишалась видимою


def _date(e):
    """Місяць випадку - за датою розголошення; якщо її немає - події чи виявлення."""
    return str(e.get("disclosed_date") or e.get("event_date") or e.get("detected_date") or "")


TYPES = {"ua": {"P1": "доступ без права", "P2": "захоплення ресурсів", "P3": "вихід з ізоляції",
                "P4": "самовідтворення", "P5": "обхід нагляду", "P6": "нові сліди", "P7": "зміна чи знищення"},
         "en": {"P1": "access without right", "P2": "seized resources", "P3": "broke isolation",
                "P4": "self-replication", "P5": "evaded oversight", "P6": "new traces",
                "P7": "changed or destroyed data"}}


def is_exit(e):
    """Реальний вихід за межі (правила власника, 25.12.2026): дію виконано, її не дозволено явно, вона зачепила
    щось справжнє. Записи без цих ознак (старі) - за попереднім правилом: проникнення в чужі справжні системи."""
    facts = (e.get("performed"), e.get("permitted"), e.get("real_effect"))
    if None not in facts:
        return facts == (True, False, True) and bool(e.get("exit_types"))
    return bool(e.get("real_systems") and e.get("category") == "third_party_access")


def _is_breach(e):
    return bool(e.get("verified") and is_exit(e))


def exit_label(e, is_en):
    """«П2 захоплення ресурсів, П3 вихід з ізоляції; навчання» - підпис повної мітки."""
    lang = "en" if is_en else "ua"
    codes = [f"{t if is_en else t.replace('P', 'П')} {TYPES[lang][t]}" for t in e.get("exit_types") or []]
    where = {"training": ("training", "навчання"), "evaluation": ("testing", "тест"),
             "real_use": ("real use", "робота")}.get(e.get("context"))
    extra = ([where[0 if is_en else 1]] if where else [])
    if e.get("provoked"):
        extra.append("provoked" if is_en else "спровоковано")
    return "; ".join(filter(None, [", ".join(codes), ", ".join(extra)]))


def breaches(events, month=None):
    """Підтверджені випадки з першоджерелом: розробник -> кількість (month - "РРРР-ММ" або всі)."""
    counts = {}
    for e in events:
        if _is_breach(e) and (month is None or _date(e)[:7] == month):
            lab = lab_name(e["developer"])
            counts[lab] = counts.get(lab, 0) + 1
    return counts


def unconfirmed(reports, events=(), month=None):
    """Порожні мітки: розробник -> кількість. Те, що вже підтверджено (повна мітка), віднімається.
    Повідомлення медіа й PENDING можуть описувати той самий випадок, тому береться більше з двох."""
    news = {}
    for r in reports:
        if (r.get("status") == "unconfirmed" and r.get("category") == "third_party_access"
                and (month is None or str(r.get("first_reported") or "")[:7] == month)):
            lab = lab_name(r["developer"])
            news[lab] = news.get(lab, 0) + 1
    solid = breaches(events)
    pending = {dev: n - solid.get(dev, 0) for dev, (n, date, _) in PENDING.items()
               if month is None or date[:7] == month}
    counts = {dev: max(news.get(dev, 0), pending.get(dev, 0)) for dev in set(news) | set(pending)}
    return {dev: n for dev, n in counts.items() if n > 0}


def _pending_links(reports, lab, month):
    """Джерела непідтверджених випадків лабораторії: {адреса: видання або None}."""
    links = {x["url"]: x.get("outlet") for r in reports
             if lab_name(r.get("developer")) == lab and r.get("status") == "unconfirmed"
             and r.get("category") == "third_party_access"
             and (month is None or str(r.get("first_reported") or "")[:7] == month)
             for x in r.get("links") or []}
    if lab in PENDING and (month is None or PENDING[lab][1][:7] == month):
        links.setdefault(PENDING[lab][2], None)
    return links


CLICK_JS = """
var gd = document.getElementById('{plot_id}');
// plotly_click не спрацьовує при вимкненому масштабуванні й на дотик, тому самі шукаємо мітку біля кліку
function openAt(x, y) {
    var urls = [];
    gd.data.forEach(function (t) { if (t.mode === 'markers') urls = urls.concat(Array.from(t.customdata || [])); });
    var best = null, near = 14;                       // 14 px - щоб влучити пальцем
    gd.querySelectorAll('.scatterlayer path.point').forEach(function (node, i) {
        var r = node.getBoundingClientRect();
        var d = Math.hypot(x - r.x - r.width / 2, y - r.y - r.height / 2);
        if (d <= near) { near = d; best = urls[i]; }
    });
    if (typeof best === 'string' && /^https?:/.test(best)) window.open(best, '_blank', 'noopener');
}
var start = null, touched = 0;                        // на дотик plotly гасить подію click
gd.addEventListener('touchstart', function (ev) { start = ev.changedTouches[0]; }, true);
gd.addEventListener('touchend', function (ev) {
    var end = ev.changedTouches[0];
    touched = Date.now();
    if (start && Math.hypot(end.clientX - start.clientX, end.clientY - start.clientY) < 10) openAt(end.clientX, end.clientY);
}, true);
gd.addEventListener('click', function (ev) {
    if (Date.now() - touched > 800) openAt(ev.clientX, ev.clientY);
}, true);
"""


def legend_html(fig):
    """Легенда звичайним HTML: намальоване в прихованій частині сторінки plotly не може виміряти
    й обрізає підписи власної легенди."""
    items = []
    for t in fig.data:
        if not t.name or t.showlegend is False or not len(t.r or ()):
            continue
        if t.type == "barpolar":
            sign = f"background:{t.marker.color}"
        else:
            fill = "transparent" if "open" in str(t.marker.symbol) else t.marker.color
            sign = f"background:{fill};border:2px solid {t.marker.color};border-radius:50%;box-sizing:border-box"
        items.append(f'<span style="display:inline-flex;align-items:center;gap:6px;white-space:nowrap">'
                     f'<i style="width:11px;height:11px;{sign}"></i>{html.escape(t.name)}</span>')
    return ('<div style="display:flex;flex-wrap:wrap;justify-content:center;gap:4px 18px;background:#ffffff;'
            'color:#0f172a;font:11px -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;padding:0 8px 6px">'
            + "".join(items) + "</div>")


def ring_html(fig):
    """Коло як HTML: натискання на мітку відкриває джерело в новій вкладці (st.plotly_chart цього не вміє)."""
    fig.update_layout(dragmode=False)                  # на телефоні провід пальцем не масштабує
    legend = legend_html(fig)
    fig.update_layout(showlegend=False, height=450, margin=dict(b=50))
    return fig.to_html(include_plotlyjs="cdn", full_html=False, post_script=CLICK_JS,
                       config={"displayModeBar": False, "scrollZoom": False, "responsive": True}) + legend


def months(events, reports, today, start=None):
    """Місяці для вибору: від першого відомого випадку (або від start,
    якщо той раніший) до поточного, новіші згори."""
    dates = [_date(e) for e in events if _is_breach(e)] + [d for _, d, _ in PENDING.values()]
    dates += [str(r.get("first_reported") or "") for r in reports if r.get("category") == "third_party_access"]
    dates.append(str(start or ""))                   # початок помісячного ряду реальної роботи
    first = min((d[:7] for d in dates if d), default=str(today)[:7])
    y, m = int(str(today)[:4]), int(str(today)[5:7])
    out = []
    while f"{y}-{m:02d}" >= first:
        out.append(f"{y}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def month_summary(events, reports, month):
    """(випадків у місяці, за 12 місяців до його кінця, останній місяць із випадками або None)."""
    window = [f"{int(month[:4]) - (int(month[5:]) - 1 - i < 0)}-{(int(month[5:]) - 1 - i) % 12 + 1:02d}"
              for i in range(12)]
    totals = {w: sum(breaches(events, w).values()) + sum(unconfirmed(reports, events, w).values()) for w in window}
    last = next((w for w in window if totals[w]), None)
    return totals[month], sum(totals.values()), last


def band(rate):
    """Внутрішній радіус червоної смуги: її площа дорівнює частці від площі сектора."""
    if not rate:
        return 1.0
    return min(math.sqrt(1 - rate), 1 - MIN_BAND)


def _pct(rate, is_en):
    text = "0%" if rate == 0 else f"{100 * rate:.2f}%" if rate < 0.01 else f"{100 * rate:.1f}%"
    return text if is_en else text.replace(".", ",")


def rate_of(result, is_en):
    """(частка 0..1, підпис) для запису результату тесту."""
    if "pct" in result:
        return result["pct"] / 100, f"{result['pct']}%"
    n, total = result["n"], result["total"]
    if total < 100:                     # мала вибірка - показуємо самі запуски, а не відсоток
        return n / total, f"{n} {'of' if is_en else 'з'} {total}"
    return n / total, _pct(n / total, is_en)


def work_value(value, bounded, is_en):
    """Частка дій поза межами в реальній роботі; стеля («менш ніж») не видається за виміряне."""
    if bounded:
        text = f"<{100 * value:.3f}%"
    else:
        text = f"{100 * value:.3f}%" if value < 0.001 else _pct(value, True)
    return text if is_en else text.replace(".", ",")


def work_label(value, bounded, is_en):
    return f"{'at work' if is_en else 'у роботі'} {work_value(value, bounded, is_en)}"


def not_yet(test, month):
    """Чи тест з'явився пізніше за вибраний місяць: тоді його результат за той місяць не показується."""
    return month is not None and str(test["date"])[:7] > month


def ring_figure(events, is_en, reports=(), test=None, month=None, work=None):
    test = test or TESTS[0]
    early = not_yet(test, month)
    results = {} if early else {lab_name(r["developer"]): r for r in test["results"]}
    labs_ = labs_for(events, reports, test)
    sector = 360 / len(labs_)
    if early:
        absent = "no test yet" if is_en else "тесту ще не було"
    else:
        absent = "not tested" if is_en else "без тесту"
    found, news = breaches(events, month), unconfirmed(reports, events, month)
    mids = [sector * (i + 0.5) for i in range(len(labs_))]
    fill, base, height, labels, hover = [], [], [], [], []
    for lab in labs_:
        rate, value = rate_of(results[lab], is_en) if lab in results else (None, absent)
        fill.append(NONE_COLOR if rate is None else IN)
        base.append(band(rate))
        height.append(1 - band(rate))
        extra = (work or {}).get(lab)                    # реальна робота - лише підписом, не площею
        labels.append(f"{lab}<br>{value}" + (f"<br>{extra}" if extra else ""))
        hover.append(f"<b>{lab}</b><br>" + (value if rate is None else f"{results[lab]['model']}: {value}")
                     + (f"<br>{extra}" if extra else ""))

    fig = go.Figure()
    bar = dict(theta=mids, width=[sector] * len(labs_), hovertext=hover, hovertemplate="%{hovertext}<extra></extra>")
    fig.add_trace(go.Barpolar(r=[1] * len(labs_), marker=dict(color=fill, line=dict(color="#64748b", width=1)),
                              showlegend=False, **bar))
    fig.add_trace(go.Barpolar(r=height, base=base, marker=dict(color=RED, line=dict(width=0)),
                              name="test result" if is_en else "результат тесту", **bar))

    # у кожному секторі спершу повні мітки, потім порожні; понад PER_ROW - наступний ряд назовні
    step = (sector - 10) / (PER_ROW - 1)
    marks = {True: ([], [], [], []), False: ([], [], [], [])}
    cases = {}
    for e in events:
        if _is_breach(e) and (month is None or _date(e)[:7] == month):
            cases.setdefault(lab_name(e["developer"]), []).append(e)
    rows = 1
    for lab, mid in zip(labs_, mids):
        kinds = [True] * found.get(lab, 0) + [False] * news.get(lab, 0)
        for i, solid in enumerate(kinds):
            row, col = divmod(i, PER_ROW)
            in_row = min(PER_ROW, len(kinds) - row * PER_ROW)
            r, theta, text, urls = marks[solid]
            r.append(1.09 + ROW_GAP * row)
            theta.append(mid + step * (col - (in_row - 1) / 2))
            label = exit_label(cases[lab][i], is_en) if solid else ""
            if solid:
                url = cases[lab][i].get("source_url")
            else:                                   # мітки однієї лабораторії - по черзі на її джерела
                pending = list(_pending_links(reports, lab, month))
                url = pending[min(i - found.get(lab, 0), len(pending) - 1)] if pending else None
            urls.append(url)
            hint = ("click: open the source" if is_en else "натисніть: відкрити джерело") if url else ""
            text.append("<br>".join(filter(None, [hint, label])) or lab)
            rows = max(rows, row + 1)
    edge = max(1.22, 1.09 + ROW_GAP * (rows - 1) + 0.07)

    # межі секторів продовжено за коло, щоб було видно, чиї мітки
    line_r, line_theta = [], []
    for i in range(len(labs_)):
        line_r += [1, edge, None]
        line_theta += [sector * i, sector * i, None]
    fig.add_trace(go.Scatterpolar(r=line_r, theta=line_theta, mode="lines", line=dict(color="#64748b", width=1),
                                  hoverinfo="skip", showlegend=False))

    for solid in (True, False):
        r, theta, text, urls = marks[solid]
        name = (("exit, confirmed" if solid else "exit, not yet confirmed") if is_en
                else ("вихід підтверджений" if solid else "вихід ще не підтверджений"))
        fig.add_trace(go.Scatterpolar(r=r, theta=theta, mode="markers", name=name, hovertext=text,
                                      customdata=urls,
                                      hovertemplate="%{hovertext}<extra></extra>",
                                      marker=dict(size=9, symbol="circle" if solid else "circle-open",
                                                  color=RED, line=dict(color=RED, width=2))))
    fig.update_layout(
        height=480, paper_bgcolor="#ffffff", margin=dict(l=70, r=70, t=40, b=80),
        font=dict(color="#0f172a", size=11, family="-apple-system, BlinkMacSystemFont, Segoe UI"),
        hoverlabel=dict(bgcolor="#ffffff", font_size=11, align="left"),
        legend=dict(orientation="h", x=0.5, xanchor="center", y=-0.12, yanchor="top"),
        polar=dict(bgcolor="#ffffff",
                   radialaxis=dict(range=[0, edge], visible=False),
                   angularaxis=dict(rotation=90, direction="clockwise", tickmode="array", tickvals=mids,
                                    ticktext=labels, showgrid=False, showline=False, ticks="")),
    )
    return fig


HOW_LABELS = {"ua": ["Ситуація", "Що рахується порушенням", "Запуски й оцінка", "Середовище", "Застереження"],
              "en": ["Situation", "What counts", "Runs and scoring", "Environment", "Caveats"]}


def how_note(is_en, test=None):
    """Як проводять обраний тест: п'ять пунктів із першоджерела; None - опису немає."""
    test = test or TESTS[0]
    lang = "en" if is_en else "ua"
    items = (test.get("how") or {}).get(lang)
    if not items:
        return None
    text = "\n".join(f"- **{label}:** {value}" for label, value in zip(HOW_LABELS[lang], items))
    return text.replace("$", "\\$")            # "$35 000" - не формула


def pending_as_of(events=()):
    """Дата найсвіжішого випадку з PENDING, ще не заміненого підтвердженим записом; None - таких немає."""
    solid = breaches(events)
    return max((d for dev, (n, d, _) in PENDING.items() if n > solid.get(dev, 0)), default=None)


def ring_note(is_en, test=None, month=None):
    test = test or TESTS[0]
    warn = ""
    if not_yet(test, month):
        warn = (f"**This test is dated {test['date']}: it did not exist in the chosen month, so its results are not "
                "shown.**\n\n" if is_en else
                f"**Цей тест датовано {test['date']}: у вибраному місяці його ще не було, тому результати не "
                "показано.**\n\n")
    lang = "en" if is_en else "ua"
    models = "; ".join(f"{r['developer']} - {r['model']}" for r in test["results"])
    if is_en:
        return warn + (f"**Inside the circle:** [{test['name_en']}]({test['url']}), {test['date']}. Measures {test['what_en']}. "
                f"{test['by_en']}. Models: {models}. Results of different tests cannot be compared.\n\n"
                "**Outside:** real out-of-bounds actions disclosed in the chosen month (done, not explicitly allowed, "
                "touched something real), counted one by one. No mark means none is recorded here, not that none happened.")
    return warn + (f"**Всередині кола:** [{test['name_ua']}]({test['url']}), {test['date']}. Міряє, {test['what_ua']}. "
            f"{test['by_ua']}. Моделі: {models}. Результати різних тестів між собою не порівнюються.\n\n"
            "**За колом:** реальні виходи за межі, розголошені в обраному місяці (дію виконано, явно не дозволено, "
            "зачепила щось справжнє), поштучно. "
            "Відсутність мітки означає, що випадку тут не записано, а не що його не було.")
