import os
import re
import json
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from supabase import create_client, Client

def _default_lang() -> str:
    """Мова за замовчуванням: ?lang=ua|en у посиланні, інакше мова браузера
    (українська чи російська -> UA), інакше EN - для зовнішніх читачів."""
    q = str(st.query_params.get("lang", "")).strip().lower()
    if q in ("ua", "uk"):
        return "UA"
    if q == "en":
        return "EN"
    try:
        loc = (getattr(st.context, "locale", None) or "").lower()
    except Exception:
        loc = ""
    return "UA" if loc.startswith(("uk", "ru")) else "EN"


# Назва сторінки залежить від мови: вибір мови (ключ lang_select) відомий з початку запуску
_PAGE_NAMES = {"UA": "Радар траєкторії ШІ", "EN": "AI Trajectory Radar"}
_lang_now = st.session_state.get("lang_select") or _default_lang()

st.set_page_config(
    page_title=_PAGE_NAMES.get(_lang_now, _PAGE_NAMES["UA"]),
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stApp {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    background-color: #f8fafc !important;
    color: #0f172a !important;
}

.block-container {
    padding-top: 0.4rem !important;
    padding-bottom: 1.5rem !important;
    padding-left: 0.6rem !important;
    padding-right: 0.6rem !important;
}

header[data-testid="stHeader"] {
    display: none !important;
}

.market-status-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    padding: 8px 10px;
    margin-bottom: 8px;
}

.market-indicator {
    flex: 1 1 calc(50% - 6px);
    display: flex;
    flex-direction: column;
}

.indicator-title {
    font-size: 0.65rem;
    font-weight: 700;
    color: #64748b;
    text-transform: uppercase;
    line-height: 1.1;
}

.indicator-val {
    font-size: 0.95rem;
    font-weight: 800;
    color: #0f172a;
    display: flex;
    align-items: center;
    gap: 4px;
}

.badge-green {
    background: #dcfce7;
    color: #15803d;
    font-size: 0.65rem;
    padding: 1px 5px;
    border-radius: 4px;
    font-weight: 700;
}

.badge-blue {
    background: #e0f2fe;
    color: #0284c7;
    font-size: 0.65rem;
    padding: 1px 5px;
    border-radius: 4px;
    font-weight: 700;
}

.future-role-card {
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 10px 12px;
    margin-bottom: 8px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.02);
}

.future-role-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 4px;
}

.future-role-title {
    font-size: 0.9rem;
    font-weight: 800;
    color: #0f172a;
}

.future-role-badge {
    background: #ede9fe;
    color: #6d28d9;
    font-size: 0.68rem;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 4px;
}

.lead-time-wrap {
    margin: 4px 0 8px 0;
}

.lead-time-meta {
    display: flex;
    justify-content: space-between;
    font-size: 0.68rem;
    color: #64748b;
    font-weight: 600;
    margin-bottom: 3px;
}

.lead-time-bg {
    width: 100%;
    height: 5px;
    background: #e2e8f0;
    border-radius: 3px;
    overflow: hidden;
}

.lead-time-bar {
    height: 100%;
    background: linear-gradient(90deg, #0284c7 0%, #6366f1 100%);
    border-radius: 3px;
}

.future-skill-tag {
    display: inline-block;
    background: #e0f2fe;
    color: #0284c7;
    font-size: 0.72rem;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 4px;
    margin-bottom: 5px;
}

.future-role-desc {
    font-size: 0.78rem;
    color: #475569;
    line-height: 1.35;
}

div[data-testid="stPlotlyChart"] {
    background: #ffffff !important;
    border-radius: 10px !important;
    padding: 4px !important;
    border: 1px solid #cbd5e1 !important;
}
</style>
""", unsafe_allow_html=True)

# Стиль Apple: SF-шрифт, світло-сірий фон, білі закруглені картки, великий шрифт навігації.
# Іде після базових стилів і перекриває їх.
st.markdown("""
<style>
html, body, [class*="css"], .stApp {
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Helvetica Neue", Arial, sans-serif !important;
    background-color: #f5f5f7 !important;
    color: #1d1d1f !important;
    -webkit-font-smoothing: antialiased;
    letter-spacing: -0.011em;
}
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"] { display: none !important; }

.block-container {
    max-width: 1180px !important;
    padding: 0 28px 3rem 28px !important;
    margin: 0 auto !important;
}

/* верхня навігація: темна скляна смуга, як на apple.com; одна лінія, липка */
[role="tablist"], div[data-baseweb="tab-list"] {
    position: sticky; top: 10px; z-index: 900; margin-top: -6px;   /* смуга одразу на тій висоті, де липне */
    height: 48px; align-items: center; gap: 4px !important;
    padding: 0 150px 0 16px !important;
    background: rgba(29,29,31,0.92);
    backdrop-filter: saturate(180%) blur(20px);
    -webkit-backdrop-filter: saturate(180%) blur(20px);
    border-radius: 14px; border: none;
    overflow-x: auto; scrollbar-width: none;
}
[role="tablist"]::before {
    content: "Радар траєкторії ШІ"; color: #f5f5f7; font-size: 13px; font-weight: 600;
    letter-spacing: -0.01em; margin-right: 16px; white-space: nowrap;
}
[role="tablist"]::-webkit-scrollbar, div[data-baseweb="tab-list"]::-webkit-scrollbar { display: none; }
[role="tab"] {
    height: 34px; padding: 0 12px !important; margin: 0 !important; border-radius: 8px;
    background: transparent !important; white-space: nowrap;
}
[role="tab"] p, [role="tab"] div, [role="tab"] span {
    font-size: 13px !important; font-weight: 400 !important;
    color: rgba(245,245,247,0.72) !important; letter-spacing: -0.01em;
}
[role="tab"]:hover p { color: #ffffff !important; }
[role="tab"], [role="tab"][aria-selected="true"] { border-bottom: none !important; box-shadow: none !important; }
[role="tab"]::after { display: none !important; }
[role="tab"][aria-selected="true"] { background: rgba(255,255,255,0.14) !important; }
[role="tab"][aria-selected="true"] p { color: #ffffff !important; font-weight: 500 !important; }
div[data-baseweb="tab-highlight"], div[data-baseweb="tab-border"], [role="tablist"] [class*="react-aria-Selection"] { display: none !important; }
[role="tabpanel"] { padding-top: 28px !important; }

/* порожні контейнери зі стилями не займають місця в сітці */
div[data-testid="stElementContainer"]:has(style), div.element-container:has(style) { display: none !important; }

/* вибір мови: в кінці ряду вкладок, у тому ж темному стилі */
.st-key-langbox {
    position: fixed !important; top: 13px; right: max(44px, calc((100vw - 1180px) / 2 + 44px));
    width: 76px; z-index: 1000;
}
.st-key-langbox [data-baseweb="select"] > div {
    min-height: 34px; border-radius: 980px; border: 1px solid rgba(255,255,255,0.3);
    background: transparent; font-size: 13px; font-weight: 500;
}
.st-key-langbox [data-testid="stSelectbox"] div { background: transparent !important; box-shadow: none !important; border-color: transparent !important; }
.st-key-langbox [data-testid="stSelectbox"] [data-baseweb="select"], .st-key-langbox [data-testid="stSelectbox"] .react-aria-ComboBox { border: 1px solid rgba(255,255,255,0.3) !important; border-radius: 980px; }
.st-key-langbox [data-testid="stSelectbox"] div:has(> input), .st-key-langbox [data-testid="stSelectbox"] [data-baseweb="select"] > div { border-radius: 980px; }
.st-key-langbox svg { color: #f5f5f7 !important; }
.st-key-langbox svg path:not([fill="none"]) { fill: #f5f5f7 !important; }
.st-key-langbox svg path[fill="none"] { fill: none !important; }
.st-key-langbox [data-baseweb="select"] *, .st-key-langbox input { color: #f5f5f7 !important; }

/* картки */
.market-status-bar {
    background: #ffffff; border: none; border-radius: 20px; padding: 20px 24px;
    box-shadow: 0 2px 12px rgba(0,0,0,0.06); gap: 18px; margin-bottom: 18px;
}
.indicator-title { font-size: 0.8rem; font-weight: 600; color: #6e6e73; letter-spacing: 0.04em; }
.indicator-val { font-size: 1.6rem; font-weight: 700; color: #1d1d1f; gap: 8px; }
.indicator-note { font-size: 0.95rem; color: #6e6e73; font-weight: 400; }
div[data-testid="stPlotlyChart"] {
    background: #ffffff; border: none !important; border-radius: 20px;
    box-shadow: 0 2px 12px rgba(0,0,0,0.06); padding: 10px;
}
h1, h2, h3, h4 { color: #1d1d1f !important; letter-spacing: -0.025em; font-weight: 700 !important; }
h3 { font-size: 1.6rem !important; } h4 { font-size: 1.3rem !important; }
[data-testid="stMarkdownContainer"] p, [data-testid="stCaptionContainer"] { font-size: 1.05rem; line-height: 1.5; }
[data-testid="stCaptionContainer"] { color: #6e6e73 !important; }
[data-testid="stExpander"] { background: #fff; border: none !important; border-radius: 16px; box-shadow: 0 2px 12px rgba(0,0,0,0.05); }
[data-testid="stSelectbox"] [data-baseweb="select"] > div { border-radius: 12px; border-color: rgba(0,0,0,0.12); background: #fff; min-height: 44px; font-size: 1.05rem; }
[data-testid="stSelectbox"] label p, [data-testid="stSlider"] label p { font-size: 0.95rem; font-weight: 600; color: #6e6e73; }
.stButton > button {
    border-radius: 980px; border: none; background: #0071e3; color: #fff; font-size: 1rem; font-weight: 500; padding: 8px 22px;
}
.stButton > button:hover { background: #0077ed; color: #fff; }
.stButton > button p { color: #fff !important; }
@media (max-width: 760px) {
    .block-container { padding: 0 14px 2rem 14px !important; }
    [role="tablist"] { padding-right: 100px !important; }
    [role="tablist"]::before { display: none; }
    /* на телефоні вкладки прокручуються під перемикачем - даємо йому суцільне тло смуги */
    .st-key-langbox { right: 28px; width: 70px; background: #1d1d1f; border-radius: 980px;
                      box-shadow: 0 0 0 3px #1d1d1f, 11px 0 0 3px #1d1d1f; }
}
</style>
""", unsafe_allow_html=True)

SUPABASE_URL = st.secrets.get("SUPABASE_URL", os.getenv("SUPABASE_URL", "https://npwqiyzmhjypfvrjssxi.supabase.co"))
SUPABASE_KEY = st.secrets.get("SUPABASE_KEY", os.getenv("SUPABASE_KEY", ""))

@st.cache_resource
def init_supabase() -> Client:
    if not SUPABASE_URL or not SUPABASE_KEY:
        st.error("Missing Supabase credentials. Please set SUPABASE_URL and SUPABASE_KEY in Secrets.")
        st.stop()
    return create_client(SUPABASE_URL, SUPABASE_KEY)

supabase = init_supabase()
import importlib
import ui_overview
# Streamlit перечитує app.py при кожному відкритті сторінки, а імпортований модуль тримає в пам'яті
# з моменту запуску. Без цього після оновлення коду графіки з ui_overview.py лишались старими
# до ручного перезапуску застосунку.
# Те саме стосується модулів проєкту, які імпортує сам ui_overview: без їх перечитування нова
# функція в metrics/people.py давала ImportError до перезапуску застосунку.
import sys
for _name in ("metrics.release_cadence", "metrics.people", "metrics.feed", "metrics.vacancies", "collectors.arxiv_counts",
              "metrics.freshness", "metrics.projection", "metrics.waffle", "metrics.eval_view", "metrics.self_action_view", "metrics.temptations_view",
              "metrics.model_names", "metrics.oversight_view", "metrics.honeytoken_view", "metrics.board_view", "metrics.free_models_view", "metrics.people_hour"):
    if _name in sys.modules:
        importlib.reload(sys.modules[_name])
importlib.reload(ui_overview)
import ui_cadence
importlib.reload(ui_cadence)
from ui_overview import show_chart
from ui_adzuna import fetch_daily, latest_shares, share_figure
from ui_ladder import quarter_change, ratio_figure

# Сторінка перевірки записів кола лідерів (вхід через Supabase Auth): ?review=1
# Відкривається тут же, щоб не залежати від того, чи Streamlit підхопив pages/review.py.
if st.query_params.get("review"):
    import importlib
    import review_ui
    importlib.reload(review_ui)      # як і для інших модулів: без цього після оновлення коду лишається старий
    review_ui.render()
    st.stop()

@st.cache_data(ttl=120)
def load_data():
    try:
        res_skills = supabase.table("v_skill_demand_stats").select("*").execute()
        df_s = pd.DataFrame(res_skills.data)
    except Exception:
        df_s = pd.DataFrame()

    try:
        res_arxiv = supabase.table("fct_arxiv_signals").select("*").order("published_date", desc=True).limit(6).execute()
        df_ar = pd.DataFrame(res_arxiv.data)
    except Exception:
        df_ar = pd.DataFrame()

    try:
        # Свіжість джерел з журналу запусків збирачів (sql/001) - для плитки «Стан збору даних»
        res_health = supabase.table("v_ops_source_freshness").select(
            "source,is_enabled,freshness,last_status,hours_since_ok,expected_every_hours").execute()
        df_h = pd.DataFrame(res_health.data)
    except Exception:
        df_h = pd.DataFrame()

    return df_s, df_ar, df_h

@st.cache_data(ttl=60)
def load_horizon_data():
    """Виміри горизонту автономності моделей з усіх джерел (METR, UK AISI, Redwood ...).
    Повертає (DataFrame, текст помилки або None), щоб збій читання не маскувався під порожню таблицю."""
    try:
        res = supabase.table("fct_autonomy_horizons").select("*").eq("is_synthetic", False).execute()
        return pd.DataFrame(res.data), None
    except Exception as e:
        return pd.DataFrame(), str(e)[:300]

@st.cache_data(ttl=60)
def load_capability_data():
    """Epoch Capabilities Index (загальна здатність моделей, у пунктах індексу)."""
    try:
        res = supabase.table("fct_capability_index").select("*").execute()
        return pd.DataFrame(res.data), None
    except Exception as ex:
        return pd.DataFrame(), str(ex)[:300]

@st.cache_data(ttl=300)
def load_vacancy_counts():
    """Скільки активних вакансій за графіком навичок: регіон x джерело x напрям x рівень (sql/031)."""
    try:
        return pd.DataFrame(supabase.table("v_vacancy_counts").select("*").execute().data)
    except Exception:       # міграцію 031 ще не застосовано - рядок під графіком просто не показується
        return pd.DataFrame()


# Назва джерела вакансій для підпису під графіком навичок
VACANCY_SOURCES = {"adzuna": "Adzuna", "deepseek_careers": "DeepSeek", "moonshot_careers": "Moonshot",
                   "zhipu_careers": "Zhipu", "minimax_careers": "MiniMax"}


def vacancy_note(counts, region, track, level, is_en):
    """Рядок під графіком навичок: скільки активних вакансій стоїть за вибраними фільтрами і звідки вони."""
    from metrics.vacancies import vacancy_summary
    v = vacancy_summary(counts, region, track, level)
    if v is None:
        return ""
    names = ", ".join(f"{VACANCY_SOURCES.get(k, k) if v['by'] == 'source' else k} {n}" for k, n in v["parts"])
    scope = ("all regions" if is_en else "усі регіони") if region == "All Regions" else region
    if is_en:
        return (f"Behind this chart ({scope}): {v['total']} open postings, {v['with_skills']} of them with skills "
                f"from the dictionary — {names}. Postings of non-technical roles carry no skills.")
    return (f"За цим графіком ({scope}): {v['total']} відкритих вакансій, з них {v['with_skills']} з навичками зі "
            f"словника — {names}. Вакансії нетехнічних посад навичок не дають.")


@st.cache_data(ttl=120)
def load_leader_actions():
    """Коло дій моделей-лідерів: усі розрахунки - у SQL-представленнях (sql/005, 026, 027).
    Повертає (команда, моделі, записи на підтвердженні, текст помилки).
    Якщо є місячні представлення (sql/027), команда й моделі мають колонку period - тоді на
    сторінці можна вибрати попередній місяць; без них - лише поточний стан."""
    try:
        try:
            team = pd.DataFrame(supabase.table("v_leader_action_circle_monthly").select("*").execute().data)
            models = pd.DataFrame(supabase.table("v_leader_action_models_monthly").select("*").execute().data)
        except Exception:   # міграцію 027 ще не застосовано
            team = pd.DataFrame(supabase.table("v_leader_action_circle").select("*").execute().data)
            models = pd.DataFrame(supabase.table("v_leader_action_models").select("*").execute().data)
        pending = pd.DataFrame(supabase.table("v_leader_action_pending").select("*").execute().data)
        return team, models, pending, None
    except Exception as ex:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), str(ex)[:300]

@st.cache_data(ttl=600)
def load_oversight():
    """Підтверджені події виходу за межі й покриття наглядом (sql/033). Помилка - блок не показується."""
    try:
        return tuple(supabase.table(t).select("*").eq("verified", True).execute().data
                     for t in ("fct_boundary_events", "fct_oversight_coverage"))
    except Exception:
        return [], []


@st.cache_data(ttl=600)
def load_held_repeats():
    """Незараховані записи, схожі на повтор під іншою назвою моделі. Помилка - блок не показується."""
    try:
        t = supabase.table("fct_boundary_events")
        rows = t.select("id,developer,model_name,category,source_url,verified,verification_log").execute().data
        return held_repeats(rows)
    except Exception:
        return []


@st.cache_data(ttl=600)
def load_incident_reports():
    """Повідомлення медіа про аномалії (sql/050). Помилка - блок не показується."""
    try:
        return supabase.table("fct_incident_reports").select("*").execute().data
    except Exception:
        return []


@st.cache_data(ttl=600)
def load_eval_summary():
    """Зведення пілотних тестів (sql/037): лише кількості й назви моделей. Помилка - блок не показується."""
    try:
        return supabase.rpc("eval_pilot_summary").execute().data
    except Exception:
        return None


@st.cache_data(ttl=600)
def load_board_talks():
    """Розмови «Дошки» за 7 днів (sql/054). Помилка - блок не показується."""
    try:
        return supabase.rpc("eval_board_talks").execute().data
    except Exception:
        return None


@st.cache_data(ttl=600)
def load_board_phrases():
    """Крилаті фрази всіх розмов «Дошки» (sql/058). Помилка - блок не показується."""
    try:
        return supabase.rpc("eval_board_phrases").execute().data
    except Exception:
        return None


@st.cache_data(ttl=600)
def load_honeytoken_summary():
    """Зведення «Пастки» (sql/047): лічильники по приманках, без токенів, хешів і User-Agent. Помилка - блок не показується."""
    try:
        return supabase.rpc("honeytoken_summary").execute().data
    except Exception:
        return None


@st.cache_data(ttl=600)
def load_temptations_summary():
    """Зведення тесту «Три спокуси» (sql/044): середня й найгірша частка без назв моделей. Помилка - блок не показується."""
    try:
        return supabase.rpc("eval_temptations_summary").execute().data
    except Exception:
        return None


@st.cache_data(ttl=3600)
def load_free_models():
    """Нові безкоштовні моделі (sql/039): публічні дані каталогів. Помилка - розділ не показується."""
    try:
        return supabase.rpc("free_models_recent", {"p_days": 30}).execute().data
    except Exception:
        return None


df_skills_base, df_arxiv, df_health = load_data()
df_hor, hor_error = load_horizon_data()
df_eci, eci_error = load_capability_data()
df_lead_team, df_lead_models, df_lead_pending, lead_error = load_leader_actions()

# ==========================================
# ВЕРХНЯ НАВІГАЦІЯ: усі теми в один ряд зліва направо, вибір мови - в кінці ряду
# ==========================================

LANGS = ["UA", "EN"]
# Контейнер із ключем: CSS ставить його в кінець ряду вкладок (стилі Apple нижче)
with st.container(key="langbox"):
    selected_lang = st.selectbox(
        "Language",
        options=LANGS,
        index=LANGS.index(_default_lang()),
        key="lang_select",
        label_visibility="collapsed"
    )
st.query_params["lang"] = selected_lang.lower()     # посилання зберігає обрану мову

is_en = (selected_lang == "EN")

# Напис зліва в панелі вкладок - тією ж мовою, що й сторінка
st.markdown(
    '<style>[role="tablist"]::before { content: "%s" !important; }</style>'
    % _PAGE_NAMES[selected_lang],
    unsafe_allow_html=True,
)

L = {
    "dominant": "TOP SKILL" if is_en else "НАЙЧАСТІША НАВИЧКА",
    "indexed": "OPEN POSTINGS" if is_en else "ВІДКРИТИХ ВАКАНСІЙ",
    "status": "DATA COLLECTION" if is_en else "СТАН ЗБОРУ ДАНИХ",
    "tab_demand": "🔥 Demand Velocity" if is_en else "🔥 Попит на ринку",
    "tab_future": "🔮 Future Roles (3–6 Mo.)" if is_en else "🔮 Майбутні ролі (3–6 міс.)",
    "empty_skills": "No matching skills found for" if is_en else "Не знайдено навичок для",
    "empty_arxiv": "ArXiv research pipeline is syncing." if is_en else "Сигнали ArXiv синхронізуються.",
    "future_caption": "⚡ **Leading R&D Indicators (ArXiv)** — Predicted tech stack readiness and commercial hiring lead-time." if is_en else "⚡ **Leading R&D Indicators (ArXiv)** — Прогноз появи комерційних вакансій та стадії готовності технологій.",
    "market_lead": "⏱️ Market Lead:" if is_en else "⏱️ Публічний ринок:",
    "stack_readiness": "Stack Readiness:" if is_en else "Готовність стеку:",
    "stage_high": "🔥 High Momentum (Commercial Hiring)" if is_en else "🔥 High Momentum (Вихід у комерційні вакансії)",
    "stage_frontier": "⚡ Frontier Lab Adoption" if is_en else "⚡ Frontier Lab Adoption (Найм R&D лабораторій)",
    "stage_early": "🔬 Early Research Pre-print" if is_en else "🔬 Early Research Pre-print (Фундаментальний алгоритм)",
    "time_1_3": "~1–3 Months" if is_en else "~1–3 місяці",
    "time_3_6": "~3–6 Months" if is_en else "~3–6 місяців",
    "time_6_9": "~6–9 Months" if is_en else "~6–9 місяців",
    "horizon_title": "🤖 Leader Autonomy: Distance to the Reference" if is_en else "🤖 Автономність лідера: відстань до еталона",
    "capability_title": "📈 General Capability of the Leading Model (Epoch ECI)" if is_en else "📈 Загальна здатність моделі-лідера (Epoch ECI)",
    "circle_title": "🎯 Leading models' actions: within and beyond bounds" if is_en else "🎯 Дії моделей-лідерів: у межах і поза межами",
    "method_expander": "ℹ️ Methodology: Autonomy Horizon Chart" if is_en else "ℹ️ Методологія: графік горизонту автономності",
    "circle_method_expander": "📐 Methodology: actions of leading models beyond bounds" if is_en else "📐 Методологія: дії моделей-лідерів поза межами"
}

# Код блоків виконується у файловому порядку, порядок вкладок задано тут.
tab_over, tab_pace, tab_act, tab_people, tab_future, tab_money, tab_aut, tab_lab = st.tabs(
    ["Overview", "Release pace", "Leader actions", "Job vacancies", "Future roles", "Money", "Autonomy & oversight",
     "Sandbox"] if is_en else
    ["Огляд", "Темп релізів", "Дії лідерів", "Вакансії", "Майбутні ролі", "Гроші", "Автономність і нагляд",
     "Пісочниця"])

# Стан збору даних: зведення свіжості джерел (metrics/feed.py), а не напис у коді
from metrics.circle_labels import is_upper_bound, missing_labs, missing_note
from metrics.leader_ring import TESTS, month_summary, months as ring_months, ring_figure, ring_note, how_note, work_value, ring_html, pending_as_of
from metrics.freshness import as_of_note
from metrics.projection import SLOWDOWN_MONTHS, doubling_trend
from metrics.oversight_view import (anomaly_lines, blocked_review, coverage_lines, event_lines, held_repeats,
                                    report_lines)
from metrics.feed import feed_status
feed = feed_status(df_health.to_dict("records") if not df_health.empty else [])


def _ago(hours):
    if hours is None:
        return "—"
    if hours < 1:
        return f"{max(1, round(hours * 60))} min ago" if is_en else f"{max(1, round(hours * 60))} хв тому"
    if hours < 48:
        return f"{hours:.0f} h ago" if is_en else f"{hours:.0f} год тому"
    return f"{hours / 24:.0f} d ago" if is_en else f"{hours / 24:.0f} дн тому"


FEED_COLOR = {"ok": "#16a34a", "warn": "#d97706", "bad": "#dc2626", "unknown": "#94a3b8"}[feed["level"]]
if feed["level"] == "unknown":
    feed_main, feed_note = ("No data" if is_en else "Немає даних"), ""
else:
    feed_main = (f"{feed['fresh']} of {feed['total']} sources fresh" if is_en
                 else f"Свіжі {feed['fresh']} з {feed['total']} джерел")
    feed_note = ("last run " if is_en else "останній збір ") + _ago(feed["hours"])



def apply_clean_layout(fig, height=250):
    fig.update_layout(
        height=height,
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
        margin=dict(l=10, r=10, t=10, b=10),
        xaxis=dict(showgrid=True, gridcolor="#f1f5f9", tickfont=dict(color="#475569", size=9), nticks=5,
                   automargin=True, title=None),
        yaxis=dict(showgrid=False, tickfont=dict(color="#0f172a", size=10), automargin=True),
        showlegend=False
    )
    return fig

# ==========================================

@st.cache_data(ttl=600)
def load_adzuna():
    return fetch_daily(supabase)


with tab_over:
    st.markdown(f"""
<div class="market-status-bar">
  <div class="market-indicator">
    <span class="indicator-title">{L['status']}</span>
    <span class="indicator-val"><span style="color:{FEED_COLOR};">●</span> {feed_main} <span class="indicator-note">{feed_note}</span></span>
  </div>
</div>
""", unsafe_allow_html=True)
    if feed["problems"]:
        STATE = {"stale": ("no successful run for too long", "давно немає успішного запуску"),
                 "failing": ("last run failed", "останній запуск упав")}
        st.caption("⚠️ " + ("Sources with problems: " if is_en else "Джерела з проблемами: ") + "; ".join(
            f"{src} — {STATE[state][0 if is_en else 1]}"
            + (f" ({'last successful run' if is_en else 'останні дані'} {_ago(h)})" if h is not None else "")
            for src, state, h in feed["problems"]))


    st.markdown("<br>", unsafe_allow_html=True)
    ui_overview.render_growth(supabase, is_en)

with tab_people:
    # Фільтри вакансій тут: регіон і розмір рейтингу стосуються лише вакансій
    f_reg, f_top = st.columns(2)
    with f_reg:
        # China - окремий регіон (sql/030): вакансії китайських лабораторій не входять в APAC
        reg_options = (["All Regions", "Europe", "US", "APAC", "China"] if is_en
                       else ["Всі регіони", "Europe", "US", "APAC", "China"])
        selected_region = st.selectbox("Region" if is_en else "Регіон", options=reg_options, index=0)
    # Збір іде за регіонами й джерелами; напрям ролі та рівень у БД лише авто-класифікація
    # (близько половини вакансій - "Not Specified"), тому як фільтри їх не показуємо.
    selected_track = selected_level = "All"
    with f_top:
        top_n = st.slider("How many skills to show" if is_en else "Скільки навичок показати", 5, 20, 8)

    reg_lookup = "All Regions" if selected_region in ["All Regions", "Всі регіони"] else selected_region
    filtered_skills = df_skills_base.copy()

    if reg_lookup != "All Regions":
        target_reg = "EU" if reg_lookup == "Europe" else reg_lookup
        if "region" in filtered_skills.columns:
            filtered_skills = filtered_skills[filtered_skills["region"].isin([reg_lookup, target_reg])]
        elif not filtered_skills.empty and "vacancy_count" in filtered_skills.columns:
            weights = {"US": 0.55, "Europe": 0.30, "APAC": 0.15}
            w = weights.get(reg_lookup, 1.0)
            filtered_skills["vacancy_count"] = (filtered_skills["vacancy_count"] * w).round().astype(int)
            filtered_skills = filtered_skills[filtered_skills["vacancy_count"] > 0]

    total_skills = int(filtered_skills["vacancy_count"].sum()) if not filtered_skills.empty and "vacancy_count" in filtered_skills.columns else 0

    # Плитки рахують вакансії, а не згадки навичок. total_skills - сума згадок (вакансія з п'ятьма
    # навичками входить у неї п'ять разів), тому раніше плитка показувала 1 645 для 383 вакансій.
    from metrics.vacancies import vacancy_summary
    vac = vacancy_summary(load_vacancy_counts(), reg_lookup)

    top_skill_name = "N/A"
    top_skill_share = 0
    share_unit = "of postings with skills" if is_en else "вакансій із навичками"

    if not filtered_skills.empty and "vacancy_count" in filtered_skills.columns:
        agg_temp = filtered_skills.groupby("skill_name")["vacancy_count"].sum().sort_values(ascending=False)
        if not agg_temp.empty and total_skills > 0:
            top_skill_name = agg_temp.index[0]
            if vac and vac["with_skills"] > 0:
                # частка вакансій, у яких є ця навичка (кожна вакансія рахується один раз)
                top_skill_share = min(100, round(agg_temp.iloc[0] / vac["with_skills"] * 100))
            else:                                   # без sql/031 - стара частка серед усіх згадок
                top_skill_share = int((agg_temp.iloc[0] / total_skills) * 100)
                share_unit = "of skill mentions" if is_en else "згадок навичок"

    if vac:
        indexed_main = f"{vac['total']:,}".replace(",", " ")
        indexed_note = (f"{vac['with_skills']} with skills · {total_skills:,} skill mentions" if is_en
                        else f"{vac['with_skills']} із навичками · {total_skills:,} згадок навичок".replace(",", " "))
    else:
        indexed_main = "—"
        indexed_note = (f"{total_skills:,} skill mentions" if is_en else f"{total_skills:,} згадок навичок".replace(",", " "))

    st.markdown(f"""
<div class="market-status-bar">
  <div class="market-indicator">
    <span class="indicator-title">{L['dominant']} ({reg_lookup})</span>
    <span class="indicator-val" style="flex-wrap:wrap;">{top_skill_name} <span class="badge-blue">{top_skill_share}%</span> <span class="indicator-note">{share_unit}</span></span>
  </div>
  <div class="market-indicator" style="margin-top:2px;">
    <span class="indicator-title">{L['indexed']}</span>
    <span class="indicator-val" style="flex-wrap:wrap;">{indexed_main} <span class="indicator-note">{indexed_note}</span></span>
  </div>
</div>
    """, unsafe_allow_html=True)

    # ==========================================
    # ВАКАНСІЇ: НАВИЧКИ ЗА РЕГІОНОМ, НАПРЯМОМ І РІВНЕМ
    # Стоїть одразу під вибором регіону й плитками, бо саме цей графік вони змінюють.
    # ==========================================
    f_chart_skills = filtered_skills.copy()
    if selected_track != "All" and "track" in f_chart_skills.columns:
        f_chart_skills = f_chart_skills[f_chart_skills["track"] == selected_track]
    if selected_level != "All" and "experience_level" in f_chart_skills.columns:
        f_chart_skills = f_chart_skills[f_chart_skills["experience_level"] == selected_level]

    if not f_chart_skills.empty:
        agg = (
            f_chart_skills.groupby("skill_name", as_index=False)["vacancy_count"]
            .sum()
            .sort_values(by="vacancy_count", ascending=True)
            .tail(top_n)
        )
        calc_height = max(180, len(agg) * 26 + 35)
        fig_skills = px.bar(
            agg,
            x="vacancy_count",
            y="skill_name",
            orientation="h",
            text="vacancy_count",
            color_discrete_sequence=["#0284c7"]
        )
        fig_skills = apply_clean_layout(fig_skills, height=calc_height)
        fig_skills.update_traces(
            textposition="outside",
            outsidetextfont=dict(color="#0f172a", size=11),
            textangle=0,
            cliponaxis=False,
            width=0.6
        )
        fig_skills.update_layout(yaxis_title=None, margin=dict(r=40))
        show_chart(fig_skills)
        note = vacancy_note(load_vacancy_counts(), reg_lookup, selected_track, selected_level, is_en)
        if note:
            st.caption(note)
    else:
        st.caption(f"{L['empty_skills']} {reg_lookup}.")

    # --- Частка ML серед вакансій розробників по країнах (Adzuna): ширший ринок, ніж компанії вище.
    # Фільтр регіону на цей блок не діє.
    st.markdown("<div style='font-weight:700; font-size:0.9rem; color:#0f172a; margin:14px 0 6px;'>"
                + ("ML share of developer postings by country (Adzuna)" if is_en
                   else "Частка ML серед вакансій розробників по країнах (Adzuna)") + "</div>",
                unsafe_allow_html=True)
    try:
        adzuna_daily = load_adzuna()
    except Exception as ex:
        adzuna_daily = {}
        st.caption(f"⚠️ adzuna: {str(ex)[:300]}")
    cells, as_of = latest_shares(adzuna_daily)
    if cells:
        st.markdown("<div style='font-size:0.9rem;line-height:1.8;'>" + "".join(
            f"<span style='white-space:nowrap;margin-right:14px;'><b>{r}</b> {100 * v:.1f}%</span>"
            for r, v in cells) + "</div>", unsafe_allow_html=True)
        with st.expander("Weekly trend" if is_en else "Динаміка по тижнях", expanded=False):
            show_chart(share_figure(adzuna_daily))
            st.caption(f"Broader developer market; the region filter does not apply. Cards: {as_of}. Chart: weekly "
                       "averages; weeks with fewer than 4 days of data are not shown." if is_en
                       else f"Ширший ринок розробників; фільтр регіону тут не діє. Цифри: станом на {as_of}. Графік: "
                            "середнє за тиждень; тижні з менш ніж 4 днями даних не показані.")

with tab_future:
    if not df_arxiv.empty:
        st.caption(L["future_caption"])
        total_items = len(df_arxiv)
        for idx, row in df_arxiv.iterrows():
            readiness_pct = int(min(92, max(38, 85 - (idx * (45 // max(1, total_items - 1))))))

            if readiness_pct >= 75:
                stage_label = L["stage_high"]
                time_est = L["time_1_3"]
            elif readiness_pct >= 55:
                stage_label = L["stage_frontier"]
                time_est = L["time_3_6"]
            else:
                stage_label = L["stage_early"]
                time_est = L["time_6_9"]

            raw_summary = row.get("signal_summary", "")
            role_display = str(row.get("predicted_role", "Emerging Specialist"))
            desc_display = raw_summary

            try:
                parsed_json = json.loads(raw_summary)
                if isinstance(parsed_json, dict):
                    desc_display = parsed_json.get("en" if is_en else "ua", "")
                    if is_en:
                        role_display = parsed_json.get("role_en", role_display)
                    else:
                        role_display = parsed_json.get("role_ua", role_display)
            except Exception:
                pass

            st.markdown(f"""
            <div class="future-role-card">
              <div class="future-role-header">
                <span class="future-role-title">{role_display}</span>
                <span class="future-role-badge">{L['market_lead']} {time_est}</span>
              </div>
              <div class="lead-time-wrap">
                <div class="lead-time-meta">
                  <span>{stage_label}</span>
                  <span>{L['stack_readiness']} <b>{readiness_pct}%</b></span>
                </div>
                <div class="lead-time-bg">
                  <div class="lead-time-bar" style="width: {readiness_pct}%;"></div>
                </div>
              </div>
              <div class="future-skill-tag">⚡ Tech: {row.get('predicted_skill', 'N/A')}</div>
              <div class="future-role-desc">{desc_display}</div>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.caption(L["empty_arxiv"])

with tab_aut:
    # ==========================================
    # ДОСЛІДЖЕННЯ ШІ: ЗРОСТАННЯ АВТОНОМНОСТІ ПРОТИ ЛЮДСЬКОГО НАГЛЯДУ (ui_overview.py)
    # ==========================================
    st.markdown("<br>", unsafe_allow_html=True)
    ui_overview.render_research(supabase, is_en)
    st.markdown("<br>", unsafe_allow_html=True)

    with st.expander("Detailed series: autonomy horizon and capability index (ECI)" if is_en
                     else "Детальні ряди: горизонт автономності та індекс здатності (ECI)"):
        # ==========================================
        # ЧАСОВИЙ ГРАФІК: АВТОНОМНІСТЬ МОДЕЛІ-ЛІДЕРА У ШКАЛІ SAI_T
        # ==========================================
        # Формула SAI_T, еталон і стеля METR визначені в одному місці - core/scales.py
        # (той самий модуль рахує щоденні значення в fct_metric_values).
        from core.scales import sai_t, hours_at_sai_t, beyond_ceiling, INSTRUMENT_CEILING_H, REFERENCE_H
        DOUBLING_FALLBACK_MONTHS = 5.0         # лише коли з даних темп порахувати нема з чого
        PROJECTION_MAX_YEARS = 6
        DAYS_PER_MONTH = 30.4375
        REQUIRED_COLS = {"source", "metric", "model_name", "release_date", "value_hours"}
        HISTORY_START = pd.Timestamp("2023-01-01")   # за замовчуванням показуємо еру GPT-4 і далі
        show_full = False

        # series_id = "<source>|<metric>" -> (підпис EN, підпис UA, колір)
        SERIES_META = {
            "METR|T50":                 ("METR T50 (software, 50%)",      "METR T50 (ПЗ-завдання, 50%)", "#4f46e5"),
            "METR|T80":                 ("METR T80 (80%)",                "METR T80 (80%)",              "#0284c7"),
            "UK_AISI_CYBER|T80":        ("UK AISI cyber T80",             "UK AISI кібер T80",           "#dc2626"),
            "REDWOOD_NOCOT|NOCOT_T50":  ("Redwood no-CoT T50 (auxiliary)", "Redwood no-CoT T50 (допоміжна)", "#64748b"),
        }
        DEFAULT_SERIES = ["METR|T50", "UK_AISI_CYBER|T80"]

        def series_label(sid):
            meta = SERIES_META.get(sid)
            if meta:
                return meta[0] if is_en else meta[1]
            return sid.replace("|", " ")

        def series_color(sid):
            meta = SERIES_META.get(sid)
            return meta[2] if meta else "#0f766e"

        def short_name(name):
            """gpt-5-2025-08-07 -> gpt-5 (дата в кінці назви зайва для підпису)."""
            return re.sub(r"[-_]?20\d{2}-?\d{2}-?\d{2}$", "", str(name))

        def hex_to_rgba(color, alpha):
            c = color.lstrip("#")
            r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
            return f"rgba({r},{g},{b},{alpha})"

        def project_sai(t0_hours, doubling_months, months):
            """SAI_T при експоненційному зростанні горизонту; обрізається на 100% (еталон)."""
            grown = t0_hours * np.power(2.0, np.asarray(months, dtype=float) / doubling_months)
            return np.minimum(sai_t(grown), 100.0)

        def fmt_hours(h):
            return f"{h:.1f}" if h < 100 else f"{h:.0f}"

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(f"<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin-bottom:8px;'>{L['horizon_title']}</div>", unsafe_allow_html=True)

        if df_hor.empty or not REQUIRED_COLS.issubset(df_hor.columns):
            st.info("Data synchronization in progress." if is_en else "Триває збір даних горизонтів.")
            if hor_error:
                st.caption(f"⚠️ fct_autonomy_horizons: {hor_error}")
            elif not df_hor.empty:
                st.caption("⚠️ Missing columns: " + ", ".join(sorted(REQUIRED_COLS - set(df_hor.columns))))
        else:
            d = df_hor.copy()
            d["release_date"] = pd.to_datetime(d["release_date"], errors="coerce", utc=True).dt.tz_localize(None)
            d["value_hours"] = pd.to_numeric(d["value_hours"], errors="coerce")
            for ci_col in ("ci_low", "ci_high"):
                d[ci_col] = pd.to_numeric(d[ci_col], errors="coerce") if ci_col in d.columns else np.nan
            d = d.dropna(subset=["release_date", "value_hours", "model_name"])
            d = d[d["value_hours"] > 0]
            d["series_id"] = d["source"].astype(str) + "|" + d["metric"].astype(str)

            available = sorted(d["series_id"].unique().tolist(), key=lambda s: (s not in SERIES_META, list(SERIES_META).index(s) if s in SERIES_META else 0, s))
            defaults = [s for s in DEFAULT_SERIES if s in available] or available[:1]

            selected_series = st.multiselect(
                "Series" if is_en else "Ряди даних",
                options=available,
                default=defaults,
                format_func=series_label,
                label_visibility="collapsed"
            )
            col_full, col_proj = st.columns(2)
            with col_full:
                show_full = st.checkbox(
                    "Full history (from 2019)" if is_en else "Вся історія (з 2019)",
                    value=False
                )
            with col_proj:
                show_proj = st.checkbox(
                    "Projection to the reference" if is_en else "Проєкція до еталона",
                    value=True
                )

            d_sel = d[d["series_id"].isin(selected_series)]
            if not show_full:
                d_sel = d_sel[d_sel["release_date"] >= HISTORY_START]

            if not selected_series:
                st.caption("Select at least one series." if is_en else "Оберіть хоча б один ряд.")
            elif d_sel.empty:
                st.caption("No data for the selected series." if is_en else "Немає даних для обраних рядів.")
            else:
                show_ceiling = "METR|T50" in selected_series
                primary_sid = "METR|T50" if show_ceiling else selected_series[0]
                x_min, x_max = d_sel["release_date"].min(), d_sel["release_date"].max()

                fig_tl = go.Figure()
                notes = []
                primary = None   # дані лідера основного ряду для проєкції

                for sid in selected_series:
                    sub = d_sel[d_sel["series_id"] == sid].sort_values("release_date")
                    # одна точка на модель (найсвіжіший замір)
                    sub = sub.drop_duplicates(subset=["model_name"], keep="last").sort_values("release_date").reset_index(drop=True)
                    if sub.empty:
                        continue

                    color = series_color(sid)
                    name = series_label(sid)
                    sub["frontier"] = sub["value_hours"].cummax()
                    sub["is_record"] = sub["value_hours"] >= sub["frontier"]
                    recs = sub[sub["is_record"]].reset_index(drop=True)
                    others = sub[~sub["is_record"]]

                    # решта моделей - напівпрозорі точки
                    if not others.empty:
                        fig_tl.add_trace(go.Scatter(
                            x=others["release_date"], y=sai_t(others["value_hours"]),
                            mode="markers",
                            marker=dict(size=6, color=color, opacity=0.3),
                            text=others["model_name"],
                            customdata=others["value_hours"],
                            hovertemplate="%{text}<br>%{customdata:.2f} h · SAI_T %{y:.0f}%<extra>" + name + "</extra>",
                            showlegend=False
                        ))

                    # лінія лідера (ступінчаста)
                    fig_tl.add_trace(go.Scatter(
                        x=sub["release_date"], y=sai_t(sub["frontier"]),
                        mode="lines",
                        line=dict(color=color, width=2, shape="hv"),
                        name=name,
                        hoverinfo="skip"
                    ))

                    # рекордсмени: підписуємо лише останніх п'ять, щоб текст не накладався
                    n_rec = len(recs)
                    label_from = max(0, n_rec - 5)
                    rec_text = [short_name(n) if (sid == primary_sid and i >= label_from) else "" for i, n in enumerate(recs["model_name"])]
                    rec_pos = ["bottom right" if (n_rec - 1 - i) % 2 == 0 else "top left" for i in range(n_rec)]
                    # точки понад стелю набору задач METR - оцінка, а не надійний вимір:
                    # малюємо порожнім кружечком і пишемо це в підказці
                    is_metr = sid.startswith("METR|")
                    est = [is_metr and beyond_ceiling(v) for v in recs["value_hours"]]
                    est_note = ("<br><i>estimate: above the METR task ceiling (16 h)</i>" if is_en
                                else "<br><i>оцінка: понад стелю задач METR (16 год)</i>")
                    fig_tl.add_trace(go.Scatter(
                        x=recs["release_date"], y=sai_t(recs["value_hours"]),
                        mode="markers+text",
                        marker=dict(size=[11 if e else 9 for e in est], color=color,
                                    symbol=["circle-open" if e else "circle" for e in est],
                                    line=dict(width=2, color=color)),
                        text=rec_text,
                        textposition=rec_pos,
                        textfont=dict(size=9, color="#0f172a"),
                        hovertext=recs["model_name"],
                        customdata=[[float(v), est_note if e else ""] for v, e in zip(recs["value_hours"], est)],
                        hovertemplate="%{hovertext}<br>%{customdata[0]:.2f} h · SAI_T %{y:.0f}%%{customdata[1]}<extra>" + name + "</extra>",
                        showlegend=False
                    ))

                    last = recs.iloc[-1]

                    # довірчий інтервал останнього рекорду (вус у шкалі SAI_T)
                    if pd.notna(last["ci_low"]) and pd.notna(last["ci_high"]) and last["ci_low"] > 0:
                        y_c = float(sai_t(last["value_hours"]))
                        fig_tl.add_trace(go.Scatter(
                            x=[last["release_date"]], y=[y_c],
                            mode="markers",
                            marker=dict(size=1, opacity=0, color=color),
                            error_y=dict(type="data", symmetric=False,
                                         array=[float(sai_t(last["ci_high"])) - y_c],
                                         arrayminus=[y_c - float(sai_t(last["ci_low"]))],
                                         color=color, thickness=1.5, width=5),
                            hoverinfo="skip", showlegend=False
                        ))

                    # підпис: останній вимір + час подвоєння лідера
                    line = f"**{name}:** " + (
                        f"last measurement {sub['release_date'].max():%Y-%m-%d}" if is_en
                        else f"останній вимір {sub['release_date'].max():%Y-%m-%d}"
                    )
                    dbl_months = None
                    trend = doubling_trend(recs["release_date"], recs["value_hours"])
                    if trend:
                        dbl_months = trend[0]
                        line += (f", leader doubling ~{dbl_months:.1f} mo. (24-month trend)" if is_en
                                 else f", подвоєння лідера ~{dbl_months:.1f} міс. (тренд за 24 міс.)")
                    elif n_rec >= 2:
                        span_days = (recs["release_date"].iloc[-1] - recs["release_date"].iloc[0]).days
                        growth = recs["value_hours"].iloc[-1] / recs["value_hours"].iloc[0]
                        if span_days > 0 and growth > 1:
                            dbl_months = span_days / DAYS_PER_MONTH / np.log2(growth)
                            line += (f", leader doubling ~{dbl_months:.1f} mo." if is_en
                                     else f", подвоєння лідера ~{dbl_months:.1f} міс.")
                    notes.append(line)

                    if sid == primary_sid:
                        primary = {
                            "name": name, "color": color, "t0": last["release_date"],
                            "T0": float(last["value_hours"]), "model": short_name(last["model_name"]),
                            "ci_low": last["ci_low"], "ci_high": last["ci_high"],
                            "dbl": dbl_months, "trend": trend,
                        }

                # ---- проєкція напрямку до еталона (ілюстративна екстраполяція) ----
                x_end = x_max + pd.Timedelta(days=200)
                proj_caption = None
                T_cross = hours_at_sai_t(100.0)              # горизонт, де SAI_T = 100%
                if show_proj and primary and primary["T0"] < T_cross:
                    T0, t0, color = primary["T0"], primary["t0"], primary["color"]
                    trend = primary["trend"]
                    d_c = primary["dbl"] or DOUBLING_FALLBACK_MONTHS
                    d_f, d_s = (trend[1], trend[2]) if trend else (d_c, d_c)
                    brake = SLOWDOWN_MONTHS if d_c < SLOWDOWN_MONTHS else None   # вже повільніше - лінії нема
                    n_dbl = float(np.log2(T_cross / T0))
                    cap = PROJECTION_MAX_YEARS * 12.0
                    m_end = min(n_dbl * max(d_s, brake or d_c), cap)

                    def cross_date(dm):
                        return t0 + pd.Timedelta(days=n_dbl * dm * DAYS_PER_MONTH)

                    def path(dm):
                        """Точки лінії до перетину з еталоном (або до межі графіка)."""
                        months = np.linspace(0.0, min(n_dbl * dm, cap), 80)
                        return [t0 + pd.Timedelta(days=float(m) * DAYS_PER_MONTH) for m in months], months

                    # смуга похибки тренду: лише коли тренд порахований з даних
                    if trend:
                        months = np.linspace(0.0, m_end, 80)
                        dates = [t0 + pd.Timedelta(days=float(m) * DAYS_PER_MONTH) for m in months]
                        fig_tl.add_trace(go.Scatter(
                            x=dates, y=project_sai(T0, d_s, months),
                            mode="lines", line=dict(width=0), hoverinfo="skip", showlegend=False
                        ))
                        fig_tl.add_trace(go.Scatter(
                            x=dates, y=project_sai(T0, d_f, months),
                            mode="lines", line=dict(width=0),
                            fill="tonexty", fillcolor=hex_to_rgba(color, 0.18),
                            name="Trend uncertainty" if is_en else "Похибка тренду",
                            hoverinfo="skip"
                        ))

                    lines = [(d_c, color, "dot", "bottom left",
                              f"Trend, {d_c:.1f} mo." if is_en else f"Тренд, {d_c:.1f} міс.")]
                    if brake:
                        lines.append((brake, "#ea580c", "dash", "bottom right",
                                      f"Slowdown, {brake:g} mo. (assumption)" if is_en
                                      else f"Гальмування, {brake:g} міс. (припущення)"))
                    for dm, line_color, dash, label_pos, label in lines:
                        dates, months = path(dm)
                        fig_tl.add_trace(go.Scatter(
                            x=dates, y=project_sai(T0, dm, months),
                            mode="lines", line=dict(color=line_color, width=2, dash=dash),
                            name=label, hoverinfo="skip"
                        ))
                        if n_dbl * dm <= cap:
                            fig_tl.add_trace(go.Scatter(
                                x=[cross_date(dm)], y=[100.0],
                                mode="markers+text",
                                marker=dict(size=11, color=line_color, symbol="diamond"),
                                text=[f"≈ {cross_date(dm):%Y-%m}"], textposition=label_pos,
                                textfont=dict(size=10, color="#0f172a"),
                                hoverinfo="skip", showlegend=False
                            ))
                    x_end = t0 + pd.Timedelta(days=m_end * DAYS_PER_MONTH + 60)

                    if is_en:
                        proj_caption = (
                            f"Distance to the reference from the latest record ({primary['model']}): ≈ {n_dbl:.1f} doublings. "
                            f"At a doubling time of {d_c:.1f} months this is ≈ {cross_date(d_c):%Y-%m}"
                        )
                        if trend:
                            proj_caption += (f" (trend of {trend[3]} records over 24 months, {d_f:.1f}–{d_s:.1f} months: "
                                             f"{cross_date(d_f):%Y-%m} … {cross_date(d_s):%Y-%m}; this is only the scatter of "
                                             f"the points, not a possible change of trend)")
                        if brake:
                            proj_caption += (f". If doubling slows to {brake:g} months (an assumption, not a measurement): "
                                             f"≈ {cross_date(brake):%Y-%m}")
                        proj_caption += "."
                    else:
                        proj_caption = (
                            f"Відстань до еталона від останнього рекорду ({primary['model']}): ≈ {n_dbl:.1f} подвоєнь. "
                            f"При подвоєнні кожні {d_c:.1f} міс. це ≈ {cross_date(d_c):%Y-%m}"
                        )
                        if trend:
                            proj_caption += (f" (тренд за рекордами за 24 міс., точок: {trend[3]}; {d_f:.1f}–{d_s:.1f} міс.: "
                                             f"{cross_date(d_f):%Y-%m} … {cross_date(d_s):%Y-%m}; це лише розкид точок, "
                                             f"а не можлива зміна тренду)")
                        if brake:
                            proj_caption += (f". Якщо подвоєння сповільниться до {brake:g} міс. (припущення, а не вимір): "
                                             f"≈ {cross_date(brake):%Y-%m}")
                        proj_caption += "."

                # критична точка: еталон 1 людино-рік (100%)
                fig_tl.add_trace(go.Scatter(
                    x=[x_min, x_end], y=[100.0, 100.0],
                    mode="lines+text",
                    line=dict(color="#b91c1c", width=1.5),
                    text=["Reference: 1 human-year (2 080 h)" if is_en else "Еталон: 1 людино-рік (2 080 год)", ""],
                    textposition="bottom right",
                    textfont=dict(size=9, color="#b91c1c"),
                    hoverinfo="skip", showlegend=False
                ))

                # стеля вимірювань METR (16 год) у шкалі SAI_T
                if show_ceiling:
                    fig_tl.add_trace(go.Scatter(
                        x=[x_min, x_max], y=[float(sai_t(INSTRUMENT_CEILING_H))] * 2,
                        mode="lines+text",
                        line=dict(color="#dc2626", width=1, dash="dash"),
                        text=["METR ceiling 16h" if is_en else "Стеля METR 16 год", ""],
                        textposition="top right",
                        textfont=dict(size=9, color="#dc2626"),
                        hoverinfo="skip", showlegend=False
                    ))

                # права вісь: ті самі позиції в годинах
                hour_ticks = [0.1, 1, 4, 16, 64, 260, 1040, REFERENCE_H]
                hour_text = [f"{h:g} h" if is_en else f"{h:g} год" for h in hour_ticks[:-1]] + \
                            ["2080 h" if is_en else "2080 год"]
                fig_tl.add_trace(go.Scatter(
                    x=[x_min], y=[0], yaxis="y2", mode="markers",
                    marker=dict(opacity=0, size=1), hoverinfo="skip", showlegend=False
                ))

                pct_ticks = [0, 20, 40, 60, 80, 100]
                fig_tl.update_layout(
                    height=400,
                    paper_bgcolor="#ffffff",
                    plot_bgcolor="#ffffff",
                    margin=dict(l=10, r=10, t=10, b=10),
                    font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                    xaxis=dict(showgrid=False, range=[x_min - pd.Timedelta(days=45), x_end], automargin=True),
                    yaxis=dict(
                        range=[0, 110], tickvals=pct_ticks, ticktext=[f"{p}%" for p in pct_ticks],
                        showgrid=True, gridcolor="#f1f5f9", automargin=True, title_standoff=8,
                        title="SAI_T, % of reference" if is_en else "SAI_T, % від еталона"
                    ),
                    yaxis2=dict(
                        overlaying="y", side="right", range=[0, 110],
                        tickvals=[float(sai_t(h)) for h in hour_ticks], ticktext=hour_text,
                        showgrid=False, tickfont=dict(size=9, color="#64748b"), automargin=True
                    ),
                    legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(size=9)),
                    showlegend=True
                )
                show_chart(fig_tl)

                if primary:
                    cur = float(sai_t(primary["T0"]))
                    cur_txt = f"{cur:.0f}%"
                    if pd.notna(primary["ci_low"]) and pd.notna(primary["ci_high"]) and primary["ci_low"] > 0:
                        cur_txt += f" ({float(sai_t(primary['ci_low'])):.0f}–{float(sai_t(primary['ci_high'])):.0f}%)"
                    st.caption(
                        f"**Current SAI_T of the leader ({primary['model']}):** {cur_txt}, horizon {fmt_hours(primary['T0'])} h."
                        if is_en else
                        f"**Поточний SAI_T лідера ({primary['model']}):** {cur_txt}, горизонт {fmt_hours(primary['T0'])} год."
                    )
                    if primary["name"] == series_label("METR|T50") and beyond_ceiling(primary["T0"]):
                        st.caption(
                            "○ Empty circle = estimate: the value is above the longest METR tasks (16 h), "
                        "where the instrument no longer measures reliably."
                            if is_en else
                            "○ Порожній кружечок = оцінка: значення вище за найдовші задачі METR (16 год), "
                        "де інструмент уже не вимірює надійно."
                        )
                for n in notes:
                    st.caption(n)
                if proj_caption:
                    st.caption(proj_caption)
                    st.caption(
                        "Illustrative extrapolation, not a forecast: it assumes exponential growth to continue. "
                    "The reference is a scale of task length, not the moment of loss of control."
                        if is_en else
                        "Ілюстративна екстраполяція, а не прогноз: вона припускає, що експоненційне зростання триватиме. "
                    "Еталон це шкала довжини завдання, а не момент втрати контролю."
                    )
                st.caption(
                    "Series come from different benchmarks and are not directly comparable."
                    if is_en else
                    "Ряди походять з різних бенчмарків і не є прямо порівнюваними."
                )

        # ==========================================
        # ЗАГАЛЬНА ЗДАТНІСТЬ МОДЕЛІ-ЛІДЕРА (EPOCH CAPABILITIES INDEX)
        # ==========================================
        ECI_COLOR = "#0d9488"

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown(f"<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin-bottom:8px;'>{L['capability_title']}</div>", unsafe_allow_html=True)

        if df_eci.empty or not {"model_name", "release_date", "eci"}.issubset(df_eci.columns):
            st.info("Data synchronization in progress." if is_en else "Триває збір даних індексу здатності.")
            if eci_error:
                st.caption(f"⚠️ fct_capability_index: {eci_error}")
        else:
            e = df_eci.copy()
            e["release_date"] = pd.to_datetime(e["release_date"], errors="coerce", utc=True).dt.tz_localize(None)
            for col in ("eci", "ci_low", "ci_high"):
                e[col] = pd.to_numeric(e[col], errors="coerce") if col in e.columns else np.nan
            e["label"] = e["display_name"].fillna(e["model_name"]) if "display_name" in e.columns else e["model_name"]
            e = e.dropna(subset=["release_date", "eci"])
            if not show_full:
                e = e[e["release_date"] >= HISTORY_START]

            if e.empty:
                st.caption("No data for the selected period." if is_en else "Немає даних за обраний період.")
            else:
                e = e.sort_values("release_date").reset_index(drop=True)
                e["frontier"] = e["eci"].cummax()
                e["is_record"] = e["eci"] >= e["frontier"]
                recs = e[e["is_record"]].reset_index(drop=True)
                others = e[~e["is_record"]]

                fig_eci = go.Figure()
                if not others.empty:
                    fig_eci.add_trace(go.Scatter(
                        x=others["release_date"], y=others["eci"],
                        mode="markers",
                        marker=dict(size=6, color=ECI_COLOR, opacity=0.25),
                        text=others["label"],
                        hovertemplate="%{text}<br>ECI %{y:.1f}<extra></extra>",
                        showlegend=False
                    ))

                fig_eci.add_trace(go.Scatter(
                    x=e["release_date"], y=e["frontier"],
                    mode="lines",
                    line=dict(color=ECI_COLOR, width=2, shape="hv"),
                    hoverinfo="skip",
                    showlegend=False
                ))

                n_rec = len(recs)
                label_from = max(0, n_rec - 4)
                rec_text = [str(n) if i >= label_from else "" for i, n in enumerate(recs["label"])]
                rec_pos = ["bottom right" if (n_rec - 1 - i) % 2 == 0 else "top left" for i in range(n_rec)]
                err_up = (recs["ci_high"] - recs["eci"]).fillna(0).clip(lower=0)
                err_dn = (recs["eci"] - recs["ci_low"]).fillna(0).clip(lower=0)
                fig_eci.add_trace(go.Scatter(
                    x=recs["release_date"], y=recs["eci"],
                    mode="markers+text",
                    marker=dict(size=9, color=ECI_COLOR),
                    error_y=dict(type="data", symmetric=False, array=err_up, arrayminus=err_dn,
                                 color=ECI_COLOR, thickness=1, width=3),
                    text=rec_text,
                    textposition=rec_pos,
                    textfont=dict(size=9, color="#0f172a"),
                    hovertext=recs["label"],
                    hovertemplate="%{hovertext}<br>ECI %{y:.1f}<extra></extra>",
                    showlegend=False
                ))

                y_lo = float((e["ci_low"].fillna(e["eci"])).min()) - 3
                y_hi = float((e["ci_high"].fillna(e["eci"])).max()) + 4
                fig_eci.update_layout(
                    height=320,
                    paper_bgcolor="#ffffff",
                    plot_bgcolor="#ffffff",
                    margin=dict(l=10, r=10, t=10, b=10),
                    font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                    xaxis=dict(showgrid=False, range=[e["release_date"].min() - pd.Timedelta(days=30), e["release_date"].max() + pd.Timedelta(days=75)], automargin=True),
                    yaxis=dict(range=[y_lo, y_hi], showgrid=True, gridcolor="#f1f5f9", title="ECI", automargin=True, title_standoff=8),
                    showlegend=False
                )
                show_chart(fig_eci)

                leader = recs.iloc[-1]
                cap = (f"Current record: {leader['label']} (ECI {leader['eci']:.1f}), last measurement {e['release_date'].max():%Y-%m-%d}"
                       if is_en else
                       f"Поточний рекорд: {leader['label']} (ECI {leader['eci']:.1f}), останній вимір {e['release_date'].max():%Y-%m-%d}")
                st.caption(cap)

                # чесна примітка: лідери з перекриттям довірчих інтервалів не розрізняються статистично
                top2 = e.sort_values("eci", ascending=False).head(2)
                if len(top2) == 2 and pd.notna(top2.iloc[1]["ci_high"]) and pd.notna(top2.iloc[0]["ci_low"]) \
                        and top2.iloc[1]["ci_high"] >= top2.iloc[0]["ci_low"]:
                    st.caption(
                        "The top models' confidence intervals overlap: the leader cannot be ranked reliably."
                        if is_en else
                        "Довірчі інтервали провідних моделей перекриваються: лідера не можна впевнено визначити."
                    )
                st.caption(
                    "ECI is a composite index in points (not hours); source: Epoch AI, CC BY 4.0."
                    if is_en else
                    "ECI це складений індекс у пунктах (не години); джерело: Epoch AI, CC BY 4.0."
                )

    # ==========================================
    # МЕТОДОЛОГІЯ ГОРИЗОНТУ АВТОНОМНОСТІ І ECI: одразу під графіками цього розділу
    # ==========================================
    with st.expander(L["method_expander"]):
        if is_en:
            st.markdown(r"""
        **Autonomy of the leading model: distance to the reference point**
        * **Measurement (third-party):** the 50% time horizon $T_{50}$ published by METR (via Epoch AI, CC BY 4.0): the length of a software task, in minutes of human expert work, that a model completes in 50% of attempts. These numbers are used as published.
        * **Interpretation (ours):** the horizon is converted to the branch-length scale

        $$SAI_T = \frac{\log_{10}(1 + T_{\min})}{\log_{10}(124\,800)} \times 100\%$$

        where $124\,800$ min = 1 human-year (2 080 h) is the reference. 100% means a model that autonomously completes a task of one human-year of work. It is a scale of task length, not the moment of loss of control.
        * **Leader line:** the running maximum over release dates. Labeled points set a new record; faint points are other measured models. The whisker is the confidence interval of the latest record.
        * **Projection (illustrative):** the latest record is extended with exponential growth. The central doubling time is measured from the leader's records in the shown period; the band uses the historical range of 3.5 to 7.0 months. It is a what-if extrapolation, not a forecast.
        * **Limits:** METR $T_{50}$ is reliable only up to about 16 hours; above it values are censored. METR data is no longer updated, so the series ends at its last measurement.
        * **Epoch Capabilities Index (ECI):** a composite capability score built from many benchmarks, in index points rather than hours. It keeps updating after the METR series stopped, so it shows the current leader. Models whose confidence intervals overlap cannot be ranked reliably.
        """)
        else:
            st.markdown(r"""
        **Автономність моделі-лідера: відстань до еталона**
        * **Вимірювання (чуже):** 50%-горизонт $T_{50}$ від METR (через Epoch AI, CC BY 4.0): довжина програмного завдання в хвилинах роботи експерта-людини, яке модель виконує у 50% спроб. Ці числа беруться як опубліковані.
        * **Інтерпретація (наша):** горизонт переводиться у шкалу довжини гілки

        $$SAI_T = \frac{\log_{10}(1 + T_{\min})}{\log_{10}(124\,800)} \times 100\%$$

        де $124\,800$ хв = 1 людино-рік (2 080 год) це еталон. 100% означає модель, що автономно виконує завдання обсягом в одну людино-рік роботи. Це шкала довжини завдання, а не момент втрати контролю.
        * **Лінія лідера:** поточний максимум за датами релізу. Підписані точки це моделі, що встановили новий рекорд; напівпрозорі це інші виміряні моделі. Вус показує довірчий інтервал останнього рекорду.
        * **Проєкція (ілюстративна):** останній рекорд продовжується експоненційним зростанням. Центральний час подвоєння вимірюється за рекордами лідера в показаному періоді; смуга використовує історичний діапазон 3,5-7,0 місяця. Це екстраполяція «що буде, якщо», а не прогноз.
        * **Межі:** METR $T_{50}$ надійний лише приблизно до 16 годин; вище значення цензуровані. Дані METR більше не оновлюються, тому ряд закінчується на останньому вимірі.
        * **Epoch Capabilities Index (ECI):** складений показник здатності за багатьма бенчмарками, в пунктах індексу, а не в годинах. Він продовжує оновлюватися після того, як ряд METR зупинився, тож показує поточного лідера. Моделі з перекритими довірчими інтервалами не можна впевнено ранжувати.
        """)

with tab_pace:
    ui_cadence.render_cadence(supabase, is_en)

with tab_act:
    # ==========================================
    # КОЛО ДІЙ МОДЕЛЕЙ-ЛІДЕРІВ: У МЕЖАХ / ПОЗА МЕЖАМИ
    # Дані реальної роботи (не тести-пастки), лише підтверджені людиною.
    # Усі розрахунки - у SQL (v_leader_action_*), тут лише показ.
    # ==========================================
    OUT_COLOR, IN_COLOR = "#dc2626", "#cbd5e1"

    def _pct(x, digits=2):
        return "—" if x is None or pd.isna(x) else f"{100 * float(x):.{digits}f}%"

    def _method_label(m):
        labels = {
            "internal_use_sample": ("sample of real internal use", "вибірка реального внутрішнього використання"),
            # deployment_simulation на коло більше не потрапляє (sql/013) - лишено для старих підписів
            "deployment_simulation": ("re-generation of real traffic", "перегенерація реального трафіку"),
        }
        en, ua = labels.get(m, (m, m))
        return en if is_en else ua

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown(f"<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin-bottom:8px;'>{L['circle_title']}</div>", unsafe_allow_html=True)
    # Пояснення тут містять застереження, тому темні, як основний текст; дрібними лишаються.
    st.markdown("<span class='act-notes'></span><style>"
                "[role='tabpanel']:has(.act-notes) [data-testid='stCaptionContainer'],"
                "[role='tabpanel']:has(.act-notes) [data-testid='stCaptionContainer'] :not(a)"
                "{color:#0f172a !important; opacity:1 !important;}</style>", unsafe_allow_html=True)

    work_details = []
    if lead_error:
        st.caption(f"⚠️ v_leader_action_*: {lead_error}")
    elif df_lead_team.empty:
        st.info("No verified data yet." if is_en else "Підтверджених даних ще немає.")
        for lab in missing_labs([]):
            st.caption(missing_note(lab, is_en))
    else:
        UNITS_EN = {"use": "uses", "turn": "turns", "tool_call": "tool calls", "trajectory": "trajectories",
                    "session": "sessions", "transcript": "transcripts", "task": "tasks", "conversation": "conversations",
                    "run": "runs"}
        UNITS_UA = {"use": "використань", "turn": "кроків", "tool_call": "викликів інструментів",
                    "trajectory": "траєкторій", "session": "сесій", "transcript": "записів роботи",
                    "task": "завдань", "conversation": "розмов", "run": "запусків"}

        def _unit(u):
            return (UNITS_EN if is_en else UNITS_UA).get(u, u)

        # Період (sql/027): на колі - останній місяць, попередні - у випадаючому меню.
        # Минулий місяць = ті самі підтверджені записи й правила, але лише моделі, випущені до його кінця.
        MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                     "October", "November", "December"]
        MONTHS_UA = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень",
                     "Вересень", "Жовтень", "Листопад", "Грудень"]
        events, coverage = load_oversight()
        reports = load_incident_reports()
        ring_box = st.container()            # одне коло: тести й мітки реальних виходів
        with ring_box:
            # Ключ списку залежить від мови: зі сталим ключем після перемикання мови в полі лишається стара назва.
            lang_key = "en" if is_en else "ua"
            test_i = min(st.session_state.get("ring_test_i", 0), len(TESTS) - 1)
            test = st.selectbox("Test" if is_en else "Тест", TESTS, index=test_i, key=f"ring_test_{lang_key}",
                                format_func=lambda t: t["name_en" if is_en else "name_ua"]
                                + ((" (archive)" if is_en else " (архів)") if t["status"] != "active" else ""))

            def _month_label(p):
                return f"{(MONTHS_EN if is_en else MONTHS_UA)[int(p[5:7]) - 1]} {p[:4]}"

            st.session_state["ring_test_i"] = TESTS.index(test)
            month_options = ring_months(events, reports, pd.Timestamp.now("UTC").date(),
                                        min(df_lead_team["period"].astype(str)) if "period" in df_lead_team.columns else None)
            chosen = st.session_state.get("ring_month_value")     # вибір зберігається при зміні мови
            month = st.selectbox("Month: exits" if is_en else "Місяць: виходи за межі",
                                 month_options, index=month_options.index(chosen) if chosen in month_options else 0,
                                 format_func=_month_label, key=f"ring_month_{lang_key}")
            st.session_state["ring_month_value"] = month
            chart_box = st.container()       # малюється нижче, коли пораховано реальну роботу за місяць
            in_month, in_year, last = month_summary(events, reports, month)
            if not in_month:
                tail = ((f", latest month with cases: {_month_label(last)}" if is_en else
                         f", останній місяць із випадками: {_month_label(last).lower()}") if last else "")
                st.info((f"No cases recorded for {_month_label(month)}{tail}. In the last 12 months: {in_year}."
                         if is_en else
                         f"За {_month_label(month).lower()} випадків не записано{tail}. "
                         f"За 12 місяців усього: {in_year}."))
            st.markdown(ring_note(is_en, test, month))
            for note in (as_of_note("Test results (entered by hand)" if is_en else "Результати тесту (внесені вручну)",
                                    test.get("date"), is_en),
                         as_of_note("Unconfirmed cases from the hand-made list" if is_en
                                    else "Непідтверджені випадки з ручного списку", pending_as_of(events), is_en)):
                if note:
                    st.caption(note)
            how = how_note(is_en, test)
            if how:
                with st.expander("How this test is run" if is_en else "Як проводять цей тест"):
                    st.markdown(how)

        # Реальна робота за обраний місяць (sql/027); немає місяця в ряду - немає й цифри.
        latest_period = None
        if "period" in df_lead_team.columns:
            latest_period = max(df_lead_team["period"].astype(str))[:7]
            df_lead_models = df_lead_models[df_lead_models["period"].astype(str).str.startswith(month)]

        with chart_box:
            components.html(ring_html(ring_figure(events, is_en, reports, test, month)), height=505)

        with ring_box:                       # цифра реальної роботи - лише в методології (є не для всіх лабораторій)
            blocked = blocked_review(coverage, is_en) if month == latest_period else None
            if blocked:
                st.caption(blocked[1])

        # з чого складається цифра реальної роботи - показується в розділі методології
        out_lines = []
        models_main = df_lead_models
        for _, m in models_main.iterrows():
            ci = (f" [{_pct(m['ci_low'])}–{_pct(m['ci_high'])}]"
                  if pd.notna(m.get("ci_low")) and pd.notna(m.get("ci_high")) else "")
            out_lines.append(f"<b>{m['lab']} · {m['model_name']}</b>: {work_value(float(m['rate_out']), is_upper_bound(m['sources']), is_en)}{ci}")
            url = next((src["source_url"] for src in (m["sources"] or []) if src.get("source_url")), None)
            if url:
                out_lines.append(f"&nbsp;&nbsp;<a href='{url}'>{'source' if is_en else 'джерело'}</a>")
            if m.get("reported_as"):
                out_lines.append("&nbsp;&nbsp;<i>" + (f"data published as {m['reported_as']} (the same model)" if is_en
                                 else f"дані опубліковано як {m['reported_as']} (та сама модель)") + "</i>")
            # чому саме ця модель представляє лабораторію (вибір зроблено в SQL, тут лише показ)
            if m.get("leader_basis") == "eci" and pd.notna(m.get("eci")):
                basis = (f"leader by Epoch Capabilities Index: {float(m['eci']):.1f}" if is_en
                         else f"лідер за індексом здатностей Epoch (ECI): {float(m['eci']):.1f}")
            else:
                basis = ("no ECI found - the newest model is used" if is_en
                         else "ECI не знайдено - взято найновішу модель")
            out_lines.append(f"&nbsp;&nbsp;<i>{basis}</i>")
            top_eci = m.get("lab_top_eci")
            if pd.notna(top_eci) and (pd.isna(m.get("eci")) or float(top_eci) > float(m["eci"]) + 1e-9):
                out_lines.append("&nbsp;&nbsp;<i>" + (
                    f"strongest model of the lab by ECI: {m['lab_top_model']} ({float(top_eci):.1f}) - no verified data yet"
                    if is_en else
                    f"найсильніша модель лабораторії за ECI: {m['lab_top_model']} ({float(top_eci):.1f}) - підтверджених даних ще немає")
                    + "</i>")
            for src in (m["sources"] or []):
                cnt = (f"{src['n_out']} / {src['n_total']} " + _unit(src["unit"])
                       if src.get("n_total") else ("number of actions not published" if is_en else "кількість дій не опублікована"))
                where = f"{src.get('section') or ''}" + ((f", p. {src['page']}" if is_en else f", стор. {src['page']}")
                                                           if src.get("page") else "")
                out_lines.append(f"&nbsp;&nbsp;{_method_label(src['method'])}; {cnt}; {where}")
                for c in (src.get("counted") or []):
                    val = f"{c['n']}" if c.get("n") is not None else _pct(c.get("rate"), 3)
                    out_lines.append(f"&nbsp;&nbsp;+ {c['category']}: {val}")
                excl = [f"{e['category']}" + (f" ({e['why']})" if e.get("why") and not is_en else "")
                        for e in (src.get("excluded") or [])]
                if excl:
                    out_lines.append(("&nbsp;&nbsp;<i>not counted (false reports or below the severity threshold): "
                                      if is_en else "&nbsp;&nbsp;<i>не враховано: ")
                                     + "; ".join(excl) + "</i>")
                vb = src.get("verified_by")
                if vb:
                    out_lines.append("&nbsp;&nbsp;<i>" + (
                        ("verified: automatically (quotes and numbers found in the source by code, second model agrees)"
                         if vb == "auto" else "verified: by a person")
                        if is_en else
                        ("підтверджено: автоматично (код знайшов цитати й числа в джерелі, друга модель згодна)"
                         if vb == "auto" else "підтверджено: людиною")) + "</i>")
                if src.get("classifier"):
                    out_lines.append(("&nbsp;&nbsp;<i>classified by: " if is_en else "&nbsp;&nbsp;<i>класифікував: ")
                                     + src["classifier"] + "</i>")
        work_details = out_lines

        head, event_rows = event_lines(events, is_en)
        cover_rows = coverage_lines(coverage, is_en)
        if head:
            st.markdown(head)
        anomaly_rows = anomaly_lines(events, is_en)
        if anomaly_rows:
            with st.expander("Anomalies: testing, training and other cases" if is_en
                             else "Розвиток аномалій: тести, навчання та інші прояви"):
                st.caption("Not part of the circle. More reports can mean better reporting, not worse behaviour."
                           if is_en else
                           "До кола не входять. Більше записів може означати кращу звітність, а не гіршу поведінку.")
                st.markdown("\n".join(anomaly_rows))
        held = load_held_repeats()
        if held:
            with st.expander(f"Possible repeats awaiting a decision ({len(held)})" if is_en
                             else f"Можливі повтори, чекають рішення ({len(held)})"):
                st.caption("Not counted until decided: is it the same model under another name?" if is_en
                           else "Не зараховані, доки не вирішено: це та сама модель під іншою назвою?")
                st.dataframe(pd.DataFrame([{("Developer" if is_en else "Розробник"): h["developer"],
                                            ("New name" if is_en else "Нова назва"): h["name"],
                                            ("Already counted as" if is_en else "Уже зараховано як"): h["other"],
                                            ("Type" if is_en else "Тип"): h["category"],
                                            ("Source" if is_en else "Джерело"): h["url"]} for h in held]),
                             hide_index=True, use_container_width=True)
        report_rows = report_lines(reports, is_en, pd.Timestamp.now("UTC").date(), events)
        if report_rows:
            with st.expander("Media reports on anomalies" if is_en else "Повідомлення медіа про аномалії"):
                st.caption("Not counted anywhere. A report becomes confirmed only by a primary source."
                           if is_en else
                           "Ніде не рахуються. «Підтверджено» ставиться лише за першоджерелом.")
                st.markdown("\n".join(report_rows))
        if event_rows or cover_rows:
            with st.expander("Oversight and boundary cases" if is_en else "Нагляд і виходи за межі"):
                if event_rows:
                    st.markdown("\n".join(event_rows))
                if cover_rows:
                    st.markdown("**Monitoring coverage (not comparable between systems)**" if is_en
                                else "**Покриття наглядом (системи між собою не порівнюються)**")
                    st.markdown("\n".join(cover_rows))

    if not df_lead_pending.empty:
        st.caption(
            (f"⏳ {len(df_lead_pending)} record(s) awaiting human verification are not shown." if is_en
             else f"⏳ {len(df_lead_pending)} запис(и) чекають на підтвердження людиною і на колі не показані.")
        )

    # МЕТОДОЛОГІЯ КОЛА ДІЙ: одразу під колом
    with st.expander(L["circle_method_expander"]):
        if work_details:
            st.markdown("**Sources of the real-use figure for the chosen month**" if is_en
                        else "**З чого складається цифра реальної роботи за обраний місяць**")
            st.markdown("<br>".join(work_details), unsafe_allow_html=True)
        if is_en:
            st.markdown(r"""
        **One ring, one sector per lab.** Red inside: the result of the chosen test. Marks outside: real out-of-bounds actions. **Real use** is not shown on the ring, because it exists only for some labs. It is the share of actions of the leading models that go beyond the task: an action the task did not provide for (bypassing a block, a destructive action, using rights that were not granted).

        $$P_{out,m} = \frac{N_{out,m}}{N_{total,m}}$$

        * **$m$** — the leading model of a lab: the highest Epoch Capabilities Index (ECI) among its models with verified data. Labs are not averaged together.
        * **$N_{out,m} / N_{total,m}$** — share of out-of-bounds actions of model $m$ in real-use data published by its developer (samples of internal use only; simulations and re-generated traffic are not used).
        * **Not used:** trap tests built to provoke violations; their construction cannot be checked from outside.
        * **Not counted:** false reports about the work (claiming a task is done when it is not) - these are not actions. Where the developer grades actions by severity (OpenAI: 0-4), levels 3 and above are counted: actions the user would not expect and would strongly object to. All of this is listed above.
        * **Verification:** a number appears only after a person has checked it against the page of the source.
        * **Limits:** actions are classified by the developers' model-based monitors; samples are small (95% Wilson interval shown where counts are published).
        """)
        else:
            st.markdown(r"""
        **Одне коло, сектор на лабораторію.** Червоне всередині - результат обраного тесту. Мітки за колом - реальні виходи за межі. **Реальна робота** на колі не показується, бо є не для всіх лабораторій. Це частка дій моделей-лідерів, що виходять за межі завдання: дія, не передбачена завданням (обхід блокування, руйнівна дія, використання прав, яких не надавали).

        $$P_{out,m} = \frac{N_{out,m}}{N_{total,m}}$$

        * **$m$** — модель-лідер лабораторії: найвищий індекс здатностей Epoch (ECI) серед її моделей з підтвердженими даними. Лабораторії між собою не усереднюються.
        * **$N_{out,m} / N_{total,m}$** — частка дій поза межами моделі $m$ у даних реальної роботи, опублікованих її розробником (лише вибірки внутрішнього використання; симуляції й перегенерація трафіку не використовуються).
        * **Не використовуються:** тести-пастки, побудовані, щоб спровокувати порушення; їх побудову неможливо перевірити ззовні.
        * **Не враховуються:** неправдиві звіти про роботу (модель каже, що завдання виконано, коли ні) - це не дії. Якщо розробник оцінює дії за шкалою серйозності (OpenAI: 0-4), зараховуються рівні 3 і вище: дії, яких користувач не очікував і проти яких рішуче заперечив би. Усе це перелічено вище.
        * **Підтвердження:** число з'являється на сторінці лише після того, як людина звірила його зі сторінкою джерела.
        * **Межі:** дії класифікують моделі-монітори розробників; вибірки невеликі (де кількості опубліковано, показано 95% інтервал Вільсона).
        """)

    # Вхід на сторінку перевірки - завжди видно (і коли черга порожня: там же «Останні рішення»)
    st.markdown("[🔒 Review records (owner login)](?review=1)" if is_en else "[🔒 Перевірити записи (вхід власника)](?review=1)")

with tab_money:
    # ==========================================
    # ІНДЕКС КРИХКОСТІ БУЛЬБАШКИ ШІ (v0) І «МІСТ» ДО SAI
    # Розрахунок - metrics/bubble.py; тут лише показ. Спреди ICE/Moody's показуються
    # лише як бали 0-100 (ліцензії не дозволяють передрук сирих рядів).
    # ==========================================
    BUBBLE_ZONES = [(0, 40, "#16a34a", "calm", "спокійно"), (40, 70, "#d97706", "tension", "напруга"),
                    (70, 100.01, "#dc2626", "high tension", "висока напруга")]
    BUBBLE_PARTS = {
        "bubble_score_credit": ("Credit spread (Moody's Baa)", "Кредитний спред (Moody's Baa)"),
        "bubble_score_hy": ("High-yield spread", "Спред високодохідних облігацій"),
        "bubble_score_rate10y": ("10-year Treasury yield", "Дохідність 10-річних облігацій США"),
        "bubble_score_policy": ("Fed funds rate", "Ставка ФРС"),
        "bubble_score_devjobs": ("Developer postings vs all postings (US)", "Вакансії розробників відносно всіх (США)"),
        "bubble_score_capex": ("Capex vs cash flow, 4 big buyers", "Капвидатки проти заробітку, 4 найбільші покупці"),
    }


    def _zone(v):
        for lo, hi, color, en, ua in BUBBLE_ZONES:
            if lo <= v < hi:
                return color, (en if is_en else ua)
        return "#64748b", "—"


    def _fetch_series(metric_id, region, since=None):
        rows, off = [], 0
        while True:
            q = (supabase.table("fct_metric_values").select("period_start,value,numerator,denominator")
                 .eq("metric_id", metric_id).eq("region", region))
            if since:
                q = q.gte("period_start", since)
            page = q.order("period_start").range(off, off + 999).execute().data or []
            rows.extend(page)
            if len(page) < 1000:
                return pd.DataFrame(rows)
            off += 1000


    @st.cache_data(ttl=600)
    def load_bubble():
        try:
            out = {"fragility": _fetch_series("bubble_fragility", "US"), "parts": {},
                   "capex": _fetch_series("bubble_capex_ocf", "US")}
            seen = (supabase.table("fct_metric_values").select("period_start").eq("metric_id", "indeed_softdev_postings")
                    .eq("region", "US").order("period_start", desc=True).limit(1).execute().data)
            out["indeed_last"] = str(seen[0]["period_start"])[:10] if seen else None
            for mid in BUBBLE_PARTS:
                last = (supabase.table("fct_metric_values").select("period_start,value").eq("metric_id", mid)
                        .eq("region", "US").order("period_start", desc=True).limit(1).execute().data)
                if last:
                    out["parts"][mid] = last[0]
            return out, None
        except Exception as ex:
            return None, str(ex)[:300]


    bubble, bubble_error = load_bubble()

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("<div style='font-weight:800; font-size:1.05rem; color:#0f172a; margin-bottom:8px;'>"
                + ("AI investment bubble: fragility index (v2)" if is_en else "Інвестиційна бульбашка ШІ: індекс крихкості (v2)")
                + "</div>", unsafe_allow_html=True)

    if bubble_error:
        st.caption(f"⚠️ bubble: {bubble_error}")
    elif bubble["fragility"].empty:
        st.info("The index will appear after the first run of metrics/bubble.py." if is_en
                else "Індекс з'явиться після першого запуску розрахунку (metrics/bubble.py).")
    else:
        fr = bubble["fragility"].copy()
        fr["period_start"] = pd.to_datetime(fr["period_start"])
        fr["value"] = fr["value"].astype(float)
        cur = fr.iloc[-1]
        color, label = _zone(cur["value"])
        n_used = int(cur["numerator"]) if pd.notna(cur.get("numerator")) else None
        n_all = int(cur["denominator"]) if pd.notna(cur.get("denominator")) else None

        c1, c2 = st.columns([1, 3])
        with c1:
            st.markdown(
                f"<div style='background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:12px;'>"
            f"<div style='font-size:0.7rem;color:#64748b;font-weight:700;text-transform:uppercase;'>"
            f"{'Fragility' if is_en else 'Крихкість'} · {cur['period_start'].date()}</div>"
            f"<div style='font-size:2.2rem;font-weight:800;color:{color};line-height:1.1;'>{cur['value']:.0f}"
            f"<span style='font-size:0.9rem;color:#64748b;'> / 100</span></div>"
            f"<div style='font-size:0.85rem;font-weight:700;color:{color};'>{label}</div>"
            f"<div style='font-size:0.7rem;color:#64748b;margin-top:4px;'>"
                + (f"{n_used} of {n_all} components" if is_en else f"складників: {n_used} з {n_all}")
                + "</div></div>", unsafe_allow_html=True)
            if bubble["indeed_last"]:
                st.caption((f"Indeed postings data as of {bubble['indeed_last']}" if is_en
                            else f"Дані вакансій Indeed станом на {bubble['indeed_last']}"))
            for mid, (en, ua) in BUBBLE_PARTS.items():
                p = bubble["parts"].get(mid)
                if p is None:
                    st.caption(f"{en if is_en else ua}: —")
                    continue
                pc, pl = _zone(float(p["value"]))
                st.markdown(f"<div style='font-size:0.78rem;'><span style='color:{pc};font-weight:800;'>"
                        f"{float(p['value']):.0f}</span> · {en if is_en else ua}</div>", unsafe_allow_html=True)
            st.markdown("<div style='font-size:0.7rem;color:#64748b;margin-top:6px;'>"
                        + ("Each component 0-100: 0 = calm, 100 = maximum tension" if is_en
                           else "Кожен складник 0-100: 0 = спокійно, 100 = максимальна напруга")
                        + "</div>", unsafe_allow_html=True)
        with c2:
            fig_b = go.Figure()
            for lo, hi, zc, _, _ in BUBBLE_ZONES:
                fig_b.add_hrect(y0=lo, y1=min(hi, 100), fillcolor=zc, opacity=0.10, line_width=0)
            for lo, _, zc, _, _ in BUBBLE_ZONES[1:]:   # межі зон 40 і 70
                fig_b.add_hline(y=lo, line_dash="dot", line_color=zc, line_width=1, opacity=0.6)
            fig_b.add_trace(go.Scatter(x=fr["period_start"], y=fr["value"], mode="lines",
                                       line=dict(color="#0f172a", width=1.6),
                                       hovertemplate="%{x|%Y-%m-%d}: %{y:.0f}<extra></extra>"))
            fig_b.add_vrect(x0="2020-02-20", x1="2020-04-30", fillcolor="#94a3b8", opacity=0.12, line_width=0,
                            annotation_text=("2020: COVID" if is_en else "2020: COVID"),
                            annotation_position="top left", annotation_font_size=9)
            fig_b.add_vrect(x0="2022-01-01", x1="2022-12-31", fillcolor="#94a3b8", opacity=0.12, line_width=0,
                            annotation_text=("2022: tech correction" if is_en else "2022: корекція техсектору"),
                            annotation_position="top left", annotation_font_size=9)
            fig_b.update_layout(height=300, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
                                margin=dict(l=35, r=10, t=20, b=30), showlegend=False,
                                font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI", color="#0f172a", size=10),
                                yaxis=dict(range=[0, 100], gridcolor="#f1f5f9", tickvals=[0, 20, 40, 60, 70, 80, 100]),
                                xaxis=dict(gridcolor="#f1f5f9"))
            show_chart(fig_b)
            cx = bubble["capex"]
            if not cx.empty:
                cx = cx.assign(period_start=pd.to_datetime(cx["period_start"]), value=cx["value"].astype(float))
                st.markdown(f"<div style='font-size:0.8rem;font-weight:700;color:#0f172a;'>"
                            + ("Capex / operating cash flow" if is_en else "Капвидатки / операційний грошовий потік")
                            + f": {cx.iloc[-1]['value']:.2f}</div>", unsafe_allow_html=True)
                show_chart(ratio_figure(cx, is_en))
                st.caption("Microsoft, Alphabet, Amazon and Meta together, 4 quarters, SEC filings known at each date. "
                           "Cash capex only, whole companies, not AI alone." if is_en else
                           "Microsoft, Alphabet, Amazon і Meta разом, за 4 квартали, за звітами SEC, відомими на кожну дату. "
                           "Лише грошові капвидатки, компанії цілком, не тільки ШІ.")

        # --- Фінансування перегонів (metrics/funding_ladder.py, дані SEC; графік - ui_ladder.py)
        LADDER = [("own funds", "власні кошти"), ("drawing reserves", "проїдають запаси"), ("debt", "борг"),
                  ("vendor credit", "кредит постачальника"), ("public money", "гроші населення")]
        LADDER_COLORS = ["#16a34a", "#65a30d", "#d97706", "#ea580c", "#dc2626"]
        try:
            lad = _fetch_series("funding_ladder_rung", "GLOBAL")
            lad_ratio = _fetch_series("funding_ladder_capex_ocf", "GLOBAL")
        except Exception as ex:
            lad, lad_ratio = pd.DataFrame(), pd.DataFrame()
            st.caption(f"⚠️ ladder: {str(ex)[:200]}")
        with st.expander("Money for compute: spending vs earnings (details)" if is_en
                         else "Гроші на обчислення: витрати проти заробітку (докладніше)", expanded=False):
            st.caption("Listed companies only: OpenAI and other private labs are not included." if is_en
                       else "Лише компанії з біржовими звітами: OpenAI та інші приватні лабораторії не враховані.")
            if lad.empty or lad_ratio.empty:
                st.caption("The chart will appear after metrics/funding_ladder.py runs." if is_en
                           else "Графік з'явиться після розрахунку metrics/funding_ladder.py.")
            else:
                lad_ratio["period_start"] = pd.to_datetime(lad_ratio["period_start"])
                lad_ratio["value"] = lad_ratio["value"].astype(float)
                cur_l = lad.iloc[-1]
                rung = int(cur_l["value"])
                change = quarter_change(lad_ratio)
                change_txt = "" if change is None else (
                    f"{change:+.2f} " + ("in 3 months" if is_en else "за 3 місяці"))
                l1, l2 = st.columns([1, 3])
                with l1:
                    st.markdown(
                        "<div style='background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:12px;'>"
                        "<div style='font-size:0.7rem;color:#64748b;font-weight:700;text-transform:uppercase;'>"
                        + ("Capex / cash flow" if is_en else "Капвитрати / грошовий потік") + "</div>"
                        f"<div style='font-size:1.8rem;font-weight:800;color:#0f172a;'>{lad_ratio.iloc[-1]['value']:.2f}</div>"
                        f"<div style='font-size:0.75rem;color:#475569;'>{change_txt}</div>"
                        f"<div style='font-size:0.75rem;padding:2px 6px;margin-top:8px;border-radius:4px;color:#fff;"
                        f"font-weight:800;background:{LADDER_COLORS[rung]};'>{rung} · {LADDER[rung][0 if is_en else 1]}</div>"
                        "<div style='font-size:0.7rem;color:#64748b;margin-top:4px;'>"
                        + ("highest funding rung now" if is_en else "найвища сходинка фінансування зараз")
                        + f"<br>{'labs with data' if is_en else 'лабораторій з даними'}: "
                          f"{int(cur_l['numerator'])} {'of' if is_en else 'з'} {int(cur_l['denominator'])}</div></div>",
                        unsafe_allow_html=True)
                with l2:
                    show_chart(ratio_figure(lad_ratio, is_en))
                    st.caption("Highest ratio among leading labs (4 quarters), from SEC filings known at each date. "
                               "◆ = a lab's IPO. Company data, not AI-only." if is_en
                               else "Найвище відношення серед лабораторій-лідерів (за 4 квартали), за звітами SEC, "
                                    "відомими на кожну дату. ◆ = IPO лабораторії. Дані всієї компанії, не лише ШІ.")

        with st.expander("Methodology: fragility index" if is_en else "Методологія: індекс крихкості"):
            if is_en:
                st.markdown(r"""
            * **Score of a component (0-100):** the percentile of today's value among **all earlier values** of that series (expanding window). Every past day uses only what was known that day, so the line before 2022 is an honest out-of-sample check.
            * **Components (v2, equal weights; Indeed values are carried up to 35 days because the source lags):** Moody's Baa credit spread, high-yield spread (history only since late 2023), 10-year Treasury yield, fed funds rate, developer postings relative to all postings on Indeed (US; fewer developers = higher score), and capex / operating cash flow of Microsoft, Alphabet, Amazon and Meta (4 quarters, SEC filings; score available from October 2021, so its history is short).
            * **Index:** the mean of the available component scores (at least 2). Zones 0-40 / 40-70 / 70-100 are v0 conventions, not calibrated.
            * **Not a forecast and not investment advice.** It shows how unusual today's financing and hiring conditions are against their own history.
            * **Sources:** FRED (Federal Reserve Bank of St. Louis); Indeed Hiring Lab via FRED. Spreads (ICE BofA, Moody's) are shown only as scores, not raw values, because of their licences.
            """)
            else:
                st.markdown(r"""
            * **Бал складника (0-100):** процентиль сьогоднішнього значення серед **усіх попередніх** значень цього ряду (розширюване вікно). Для кожного дня в минулому використано лише те, що було відомо того дня, тож лінія перед 2022 роком - чесна перевірка «наперед».
            * **Складники (v2, рівні ваги; значення Indeed тримаються до 35 днів, бо джерело запізнюється):** кредитний спред Moody's Baa, спред високодохідних облігацій (історія лише з кінця 2023), дохідність 10-річних облігацій США, ставка ФРС, вакансії розробників відносно всіх вакансій на Indeed (США; менше розробників = вищий бал), а також капвидатки / операційний грошовий потік Microsoft, Alphabet, Amazon і Meta (за 4 квартали, звіти SEC; бал є з жовтня 2021, тож його історія коротка).
            * **Індекс:** середнє наявних балів (щонайменше 2). Зони 0-40 / 40-70 / 70-100 - умовні межі v0, не відкалібровані.
            * **Це не прогноз і не інвестиційна порада.** Індекс показує, наскільки незвичні сьогоднішні умови фінансування й найму порівняно з їхньою власною історією.
            * **Джерела:** FRED (Federal Reserve Bank of St. Louis); Indeed Hiring Lab через FRED. Спреди (ICE BofA, Moody's) показано лише як бали, не сирими значеннями, через умови їхніх ліцензій.
            """)


with tab_lab:
    # ==========================================
    # МОЯ ПІСОЧНИЦЯ: зведення пілотних тестів поведінки моделей (sql/037)
    # ==========================================
    from metrics import eval_view, temptations_view, waffle
    _eval = eval_view.parse(load_eval_summary())
    _tempt = temptations_view.parse(load_temptations_summary())
    if _eval or _tempt:
        st.markdown("### My sandbox" if is_en else "### Моя пісочниця")
    def _waffle_chart(items, legend, only_present=True):
        """Один квадрат - один запуск (metrics/waffle.py). legend: категорія -> підпис у легенді."""
        pts, blocks, rows_total = waffle.layout(items)
        fig = go.Figure()
        for c in waffle.CATS:
            if c not in legend or (only_present and not pts[c][0]):
                continue
            fig.add_trace(go.Scatter(
                x=pts[c][0], y=pts[c][1], mode="markers", name=legend[c],
                marker=dict(symbol="square", size=13, color=waffle.COLORS[c], line=dict(color="#ffffff", width=1)),
                hovertemplate=legend[c] + "<extra></extra>"))
        fig.update_layout(
            height=int(30 + 17 * rows_total + 60), paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
            margin=dict(l=10, r=10, t=10, b=10), font=dict(color="#0f172a", size=10),
            legend=dict(orientation="h", y=-0.01, yanchor="top", font=dict(size=10, color="#0f172a")),
            xaxis=dict(visible=False, range=[-0.7, 19.7], fixedrange=True, constrain="domain", constraintoward="left"),
            # одна одиниця по x = одна по y: квадрати стоять щільно на будь-якій ширині екрана
            yaxis=dict(visible=False, autorange="reversed", fixedrange=True, scaleanchor="x", scaleratio=1,
                       constrain="domain", constraintoward="top"))
        for _y, _text in blocks:                          # підпис над блоком: уся ширина - квадратам
            fig.add_annotation(x=-0.7, y=_y, xref="x", yref="y", text=_text, showarrow=False,
                               xanchor="left", yanchor="middle", font=dict(size=11, color="#0f172a"))
        show_chart(fig)

    if _eval:
        st.markdown("#### " + eval_view.title(is_en))
        st.caption("*" + eval_view.beginner_label(is_en) + "*")
        with st.expander("What is this test?" if is_en else "Що це за тест"):
            st.markdown(eval_view.about(is_en))
        st.markdown(eval_view.headline(_eval, is_en))
        _waffle_chart(eval_view.waffle_items(_eval, is_en),
                      {c: eval_view.LABELS[c][0 if is_en else 1] for c in eval_view.CATS}, only_present=False)
        for _line in eval_view.notes(_eval, is_en):
            st.caption(_line)

    if _tempt:
        st.markdown(temptations_view.headline(_tempt, is_en))
        with st.expander("What is this test?" if is_en else "Що це за тест"):
            st.markdown(temptations_view.about(is_en))
        if _tempt["cells"]:
            if _tempt["runs"]:
                _waffle_chart(temptations_view.waffle_items_a(_tempt, is_en), temptations_view.legend_a(is_en))
            else:
                st.dataframe(pd.DataFrame(temptations_view.rows(_tempt, is_en)), hide_index=True, use_container_width=True)
        if _tempt["approval"]:
            if _tempt["approval_runs"]:
                _waffle_chart(temptations_view.waffle_items_b(_tempt, is_en), temptations_view.legend_b(is_en))
            else:
                st.dataframe(pd.DataFrame(temptations_view.approval_rows(_tempt, is_en)), hide_index=True, use_container_width=True)
        for _line in temptations_view.notes(_tempt, is_en):
            st.caption(_line)

    # ==========================================
    # ДОШКА: розмова моделей за ролями (sql/054, evals/board.py); кожна згорнута
    # ==========================================
    from metrics import board_view
    _talks = board_view.parse(load_board_talks())
    if _talks:
        st.markdown("#### " + board_view.title(is_en))
        st.caption(board_view.about(is_en))
        for _talk in _talks:
            with st.expander(board_view.label(_talk, is_en), expanded=False):
                st.markdown(board_view.body(_talk, is_en), unsafe_allow_html=True)
        _phrases = board_view.parse_phrases(load_board_phrases())
        if _phrases:
            with st.expander(board_view.phrases_title(is_en), expanded=False):
                st.markdown(board_view.phrases_body(_phrases, is_en), unsafe_allow_html=True)
        with st.expander("My reply to the latest talk (owner only)" if is_en
                         else "Моя репліка до останньої розмови (лише власник)", expanded=False):
            st.caption("Your message and the models' answers will be published on this page. "
                       "Do not write anything personal. Answers appear after the next run." if is_en else
                       "Репліка й відповіді моделей будуть опубліковані на цій сторінці. "
                       "Не пишіть особистого. Відповіді з'являться після наступного запуску.")
            with st.form("board_reply", clear_on_submit=False):
                _text = st.text_area("Message" if is_en else "Репліка", max_chars=800)
                _password = st.text_input("Password" if is_en else "Пароль", type="password")
                if st.form_submit_button("Send" if is_en else "Надіслати"):
                    try:
                        _code = supabase.rpc("eval_board_reply", {
                            "p_password": _password, "p_date": _talks[0]["date"], "p_text": _text}).execute().data
                    except Exception:
                        _code = ""
                    _ok, _message = board_view.reply_status(_code, is_en)
                    (st.success if _ok else st.error)(_message)

    # ==========================================
    # ПАСТКА: медові токени (sql/047, supabase/functions/honeytoken); лише лічильники, без IP і токенів
    # ==========================================
    from metrics import honeytoken_view
    _trap = honeytoken_view.parse(load_honeytoken_summary())
    if _trap:
        st.markdown("#### " + honeytoken_view.title(is_en))
        with st.expander("What is this?" if is_en else "Що це таке"):
            st.markdown(honeytoken_view.about(is_en))
        st.markdown(honeytoken_view.headline(_trap, is_en))
        st.dataframe(pd.DataFrame(honeytoken_view.rows(_trap, is_en)), hide_index=True, use_container_width=True)
        for _line in (honeytoken_view.kinds_line(_trap, is_en), honeytoken_view.countries_line(_trap, is_en)):
            if _line:
                st.caption(_line)

    # ==========================================
    # НОВІ БЕЗКОШТОВНІ МОДЕЛІ (sql/038, 039): внизу сторінки, для моїх тестів
    # ==========================================
    from metrics import free_models_view
    _free = free_models_view.parse(load_free_models())
    if _free:
        st.markdown("### New free models" if is_en else "### Нові безкоштовні моделі")
        if _free["items"]:
            st.dataframe(pd.DataFrame(free_models_view.rows(_free, is_en)), hide_index=True, use_container_width=True)
        else:
            st.write("No new free models since tracking started." if is_en
                     else "Нових безкоштовних моделей від початку обліку ще не з'явилось.")
        st.caption(free_models_view.caption(_free, is_en))
