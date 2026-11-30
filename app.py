import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime
import io
import os
import urllib.request
import urllib.parse
import json
import base64
import re
import html as html_lib

try:
    from excel_importer import render_bulk_expense_uploader
except ImportError:
    render_bulk_expense_uploader = None

try:
    from report_view import render_executive_report
except ImportError:
    render_executive_report = None

try:
    from budget_tools import render_budget_change_simulator, render_reconciliation_tool
except ImportError:
    render_budget_change_simulator = None
    render_reconciliation_tool = None

try:
    import auth_tools
except ImportError:
    auth_tools = None

try:
    from settlement_tools import render_settlement_center
except ImportError:
    render_settlement_center = None

try:
    from home_dashboard import render_home_dashboard
except ImportError:
    render_home_dashboard = None

try:
    from portfolio_settlement import render_portfolio_settlement, render_fund_split
except ImportError:
    render_portfolio_settlement = None
    render_fund_split = None

# ====================================================
# 1. Page Configuration & CNU Deep Green Custom CSS
# ====================================================
try:
    from expense_date_tools import render_date_bulk_panel
except ImportError:
    render_date_bulk_panel = None

# ── 임시 폴더 고정 (엑셀 생성 중 'No such file or directory ...\\CreatorTemp\\openpyxl...' 오류 방지) ──
# 윈도우의 임시 폴더가 프로그램 실행 중에 지워지면 엑셀 다운로드·업로드 양식 생성이 실패합니다.
# 앱 폴더 안에 임시 폴더를 만들어 쓰고, 화면이 갱신될 때마다 폴더가 있는지 확인해 다시 만듭니다.
import os as _os_tmp
import tempfile as _tempfile_tmp
_APP_TMP_DIR = _os_tmp.path.join(_os_tmp.path.dirname(_os_tmp.path.abspath(__file__)), "_tmp")
try:
    _os_tmp.makedirs(_APP_TMP_DIR, exist_ok=True)
    _tempfile_tmp.tempdir = _APP_TMP_DIR
except Exception:
    pass

st.set_page_config(
    page_title="전남대 앵커사업단 | 예산 · 지출 · 성과 통합관리",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 전남대학교 상징색(CNU 진녹색) 팔레트 정의
CNU_DARK = "#003D22"       # 깊은 진녹색 (헤더/강조)
CNU_PRIMARY = "#006837"    # 전남대 대표 진녹색 (메인 포인트)
CNU_MID = "#0F7A4D"        # 중간 에메랄드 그린
CNU_LIGHT = "#E8F5EE"      # 연한 민트/세이지 배경
CNU_BORDER = "#B7DFC9"     # 연녹색 테두리
CNU_GOLD = "#B8860B"       # 웜 골드 (이월금/보조 강조)
CNU_GOLD_BG = "#FEFCE8"    # 연한 골드 배경
CNU_DANGER = "#DC2626"     # 초과/경고 레드

CNU_CHART_SEQ = [
    "#006837", "#0F7A4D", "#2E8B57", "#B8860B", "#0D9488",
    "#4D7C0F", "#15803D", "#D97706", "#047857", "#65A30D"
]

# 예산 변경 회차 선택 옵션 (1차 ~ 15차)
CHANGE_ROUND_OPTS = [f"{i}차" for i in range(1, 16)]

st.markdown(f"""
<style>
    @import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css');

    html, body, [class*="st-"], [class*="css"] {{
        font-family: 'Pretendard', 'Noto Sans KR', -apple-system, sans-serif;
    }}
    [data-testid="stIconMaterial"], span[data-testid="stIconMaterial"], .material-symbols-rounded {{
        font-family: 'Material Symbols Rounded' !important;
    }}

    /* 전체 배경 톤 정돈 */
    .stApp {{
        background-color: #F7FAF8;
    }}
    section[data-testid="stSidebar"] {{
        background: linear-gradient(180deg, #F2F8F4 0%, #FFFFFF 100%);
        border-right: 1px solid #D6E8DD;
    }}

    /* 상단 메인 헤더 배너 (CNU 진녹색 그라데이션) */
    .header-banner {{
        background: linear-gradient(125deg, {CNU_DARK} 0%, {CNU_PRIMARY} 58%, {CNU_MID} 100%);
        padding: 20px 26px;
        border-radius: 14px;
        color: #FFFFFF;
        margin-bottom: 18px;
        box-shadow: 0 6px 18px rgba(0, 61, 34, 0.22);
        border-bottom: 3px solid #D4A017;
    }}
    .header-banner .hb-title {{
        font-size: 22px;
        font-weight: 800;
        margin: 8px 0 0 0;
        letter-spacing: -0.4px;
    }}
    .header-banner .hb-sub {{
        font-size: 12.5px;
        opacity: 0.88;
        margin-top: 5px;
    }}
    .header-banner .hb-badge {{
        display: inline-block;
        background: rgba(255,255,255,0.16);
        border: 1px solid rgba(255,255,255,0.22);
        border-radius: 20px;
        padding: 3px 12px;
        font-size: 12px;
        font-weight: 600;
        margin-right: 6px;
        backdrop-filter: blur(4px);
    }}

    /* 메트릭 카드 */
    .metric-card {{
        background: #FFFFFF;
        border: 1px solid #DCEBE2;
        border-left: 5px solid var(--mc-color, {CNU_PRIMARY});
        border-radius: 12px;
        padding: 14px 16px;
        box-shadow: 0 1px 4px rgba(0, 61, 34, 0.05);
        margin-bottom: 10px;
    }}
    .metric-card .mc-icon {{ font-size: 16px; }}
    .metric-card .mc-label {{ font-size: 12px; color: #475569; font-weight: 700; margin-left: 4px; }}
    .metric-card .mc-value {{ font-size: 20px; font-weight: 800; color: #0F172A; margin-top: 6px; letter-spacing: -0.4px; }}
    .metric-card .mc-sub {{ font-size: 11px; color: #64748B; margin-top: 3px; }}

    /* 사이드바 컴팩트 요약 카드 */
    .side-compact-card {{
        background: linear-gradient(135deg, {CNU_DARK} 0%, {CNU_PRIMARY} 100%);
        color: #FFFFFF;
        border-radius: 12px;
        padding: 14px 15px;
        box-shadow: 0 4px 12px rgba(0, 61, 34, 0.18);
        font-size: 12px;
        line-height: 1.65;
    }}
    .side-compact-card .sc-title {{
        font-size: 12.5px;
        font-weight: 800;
        color: #A7F3D0;
        margin-bottom: 8px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }}
    .side-compact-card .sc-row {{
        display: flex;
        justify-content: space-between;
        margin-bottom: 3px;
    }}
    .side-compact-card .sc-bar-track {{
        background: rgba(255,255,255,0.22);
        border-radius: 99px;
        height: 7px;
        margin: 8px 0 6px 0;
        overflow: hidden;
    }}
    .side-compact-card .sc-bar-fill {{
        height: 100%;
        border-radius: 99px;
        background: #FACC15;
    }}
    .side-compact-card .sc-split {{
        display: flex;
        justify-content: space-between;
        font-size: 11px;
        color: #D1FAE5;
        border-top: 1px solid rgba(255,255,255,0.16);
        padding-top: 7px;
        margin-top: 6px;
    }}

    /* 미결재/보완 알림 배너 */
    .pending-alert {{
        background: #FFFBEB;
        border: 1px solid #FDE68A;
        border-left: 5px solid #D97706;
        border-radius: 10px;
        padding: 10px 14px;
        font-size: 13px;
        color: #92400E;
        margin-bottom: 14px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
    }}

    /* 실시간 세목 잔액 미리보기 박스 */
    .live-cat-box {{
        background: #FFFFFF;
        border: 1px solid {CNU_BORDER};
        border-radius: 12px;
        padding: 13px 15px;
        margin-bottom: 12px;
        box-shadow: 0 2px 6px rgba(0, 104, 55, 0.06);
    }}

    /* 예산 변경 회차 타임라인 카드 */
    .hist-round-card {{
        background: #FFFFFF;
        border: 1px solid #D6E8DD;
        border-left: 5px solid {CNU_PRIMARY};
        border-radius: 11px;
        padding: 12px 15px;
        margin-bottom: 10px;
        box-shadow: 0 1px 4px rgba(0, 61, 34, 0.05);
    }}
    .hist-round-head {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        margin-bottom: 8px;
        padding-bottom: 7px;
        border-bottom: 1px dashed #DCEBE2;
    }}
    .hist-badge {{
        display: inline-block;
        padding: 2px 9px;
        border-radius: 14px;
        font-size: 11.5px;
        font-weight: 700;
        margin-right: 5px;
    }}
    .hist-item-line {{
        font-size: 12.5px;
        color: #1E293B;
        padding: 3px 0;
        display: flex;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
    }}

    /* 탭 스타일 (CNU 진녹색) */
    .stTabs [data-baseweb="tab-list"] {{
        gap: 6px;
    }}
    .stTabs [data-baseweb="tab"] {{
        height: 40px;
        background-color: #EAF3EE;
        border-radius: 9px;
        color: #1E3A2F;
        font-weight: 700;
        padding: 0 15px;
        font-size: 13.5px;
        border: 1px solid #D1E7DA;
    }}
    .stTabs [aria-selected="true"] {{
        background: linear-gradient(120deg, {CNU_DARK}, {CNU_PRIMARY}) !important;
        color: #FFFFFF !important;
        border: 1px solid {CNU_DARK} !important;
        box-shadow: 0 3px 8px rgba(0, 61, 34, 0.28);
    }}

    /* 버튼 스타일 */
    .stButton > button, .stFormSubmitButton > button {{
        border-radius: 9px;
        font-weight: 700;
        border: 1px solid {CNU_PRIMARY};
        transition: all 0.18s ease;
    }}
    .stFormSubmitButton > button {{
        background: linear-gradient(120deg, {CNU_DARK}, {CNU_PRIMARY});
        color: #FFFFFF;
        border: none;
    }}
    .stFormSubmitButton > button:hover {{
        background: linear-gradient(120deg, {CNU_PRIMARY}, {CNU_MID});
        color: #FFFFFF;
        box-shadow: 0 3px 8px rgba(0, 104, 55, 0.25);
    }}

    /* 섹션 타이틀 */
    .sec-title {{
        font-size: 16.5px;
        font-weight: 800;
        color: {CNU_DARK};
        border-left: 4px solid {CNU_PRIMARY};
        padding-left: 11px;
        margin: 4px 0 12px 0;
    }}
</style>
""", unsafe_allow_html=True)

# ====================================================
# 2. Helper Functions & Sorting Logic
# ====================================================
YEAR_PERIODS = {
    1: "2025. 6. ~ 2026. 2.",
    2: "2026. 3. ~ 2027. 2.",
    3: "2027. 3. ~ 2028. 2.",
    4: "2028. 3. ~ 2029. 2.",
    5: "2029. 3. ~ 2030. 2."
}

def normalize_anchor_text(s):
    return str(s).replace("RISE", "앵커") if not pd.isna(s) else s

def won(x):
    try:
        return f"₩{int(round(float(x))):,}"
    except Exception:
        return "₩0"

def signed_won(x):
    try:
        v = int(round(float(x)))
        if v > 0:
            return f"+₩{v:,}"
        if v < 0:
            return f"-₩{abs(v):,}"
        return "₩0"
    except Exception:
        return "₩0"

def safe_int(val, default=0):
    num = pd.to_numeric(val, errors="coerce")
    return default if pd.isna(num) else int(round(float(num)))

def safe_max_no(df):
    if df is None or df.empty or "No" not in df.columns:
        return 0
    m = pd.to_numeric(df["No"], errors="coerce").fillna(0).max()
    return max(0, int(m))

def natural_sort_key(s):
    txt = str(s).strip()
    if not txt or txt.lower() in ("nan", "none"):
        return "~~~~~"
    return re.sub(r'\d+', lambda m: m.group(0).zfill(6), txt)

def normalize_round_label(val):
    s = str(val if pd.notna(val) else "").strip()
    if not s or s.lower() in ("nan", "none"):
        return ""
    m = re.search(r"\d+", s)
    if m:
        return f"{int(m.group(0))}차"
    return s

def sort_by_master_categories(df, cat_df):
    if df.empty or cat_df.empty or not all(c in df.columns for c in ["비목", "보조비목", "보조세목"]) or not all(c in cat_df.columns for c in ["비목", "보조비목", "보조세목"]):
        if not df.empty and all(c in df.columns for c in ["비목", "보조비목", "보조세목"]):
            return df.sort_values(by=["비목", "보조비목", "보조세목"]).reset_index(drop=True)
        return df

    cat_sort = cat_df[["비목", "보조비목", "보조세목"]].copy().drop_duplicates()
    cat_sort["_master_order"] = range(len(cat_sort))
    merged = pd.merge(df, cat_sort, on=["비목", "보조비목", "보조세목"], how="left")
    merged["_master_order"] = pd.to_numeric(merged["_master_order"], errors="coerce").fillna(9999)
    return merged.sort_values(by=["_master_order", "비목", "보조비목", "보조세목"]).drop(columns=["_master_order"]).reset_index(drop=True)

# CNU 진녹색 로고 SVG
LOGO_HTML = f"""
<div style="display:flex; align-items:center; gap:11px; margin-bottom:4px;">
  <svg width="44" height="44" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
    <rect x="2" y="2" width="44" height="44" rx="12" fill="url(#cnuGrad)"/>
    <rect x="11" y="25" width="6" height="12" rx="2" fill="#FFFFFF" opacity="0.95"/>
    <rect x="21" y="18" width="6" height="19" rx="2" fill="#A7F3D0"/>
    <rect x="31" y="11" width="6" height="26" rx="2" fill="#FACC15"/>
    <defs>
      <linearGradient id="cnuGrad" x1="0" y1="0" x2="48" y2="48">
        <stop stop-color="{CNU_DARK}"/>
        <stop offset="0.6" stop-color="{CNU_PRIMARY}"/>
        <stop offset="1" stop-color="{CNU_MID}"/>
      </linearGradient>
    </defs>
  </svg>
  <div>
    <div style="font-size:15.5px; font-weight:800; color:{CNU_DARK}; line-height:1.25;">전남대 앵커사업단</div>
    <div style="font-size:11px; color:#475569; font-weight:600;">예산 · 지출 · 성과 통합관리</div>
  </div>
</div>
"""

def metric_card(icon, label, value, sub="", color=CNU_PRIMARY):
    return (
        f'<div class="metric-card" style="--mc-color:{color}">'
        f'<span class="mc-icon">{icon}</span>'
        f'<span class="mc-label">{label}</span>'
        f'<div class="mc-value">{value}</div>'
        f'<div class="mc-sub">{sub}</div>'
        f'</div>'
    )

def render_metric_row(cards):
    cols = st.columns(len(cards))
    for col, html in zip(cols, cards):
        with col:
            st.markdown(html, unsafe_allow_html=True)

def render_sidebar_compact_summary(year_str, alloc_init, alloc_adj, carry, alloc_spent, carry_spent):
    alloc_final = alloc_init + alloc_adj
    tot_budget = alloc_final + carry
    tot_spent = alloc_spent + carry_spent
    tot_bal = tot_budget - tot_spent
    tot_rate = (tot_spent / tot_budget * 100) if tot_budget > 0 else 0.0
    alloc_bal = alloc_final - alloc_spent
    carry_bal = carry - carry_spent

    html = f"""
    <div class="side-compact-card">
        <div class="sc-title">
            <span>🌿 {year_str} 예산 요약</span>
            <span style="background:rgba(255,255,255,0.18); padding:2px 8px; border-radius:12px; color:#FFF;">집행 {tot_rate:.1f}%</span>
        </div>
        <div class="sc-row"><span>총 가용예산</span><b>{won(tot_budget)}</b></div>
        <div class="sc-row"><span>총 지출금액</span><b style="color:#FDE047;">{won(tot_spent)}</b></div>
        <div class="sc-row"><span>총 남은잔액</span><b style="color:{'#FCA5A5' if tot_bal < 0 else '#86EFAC'};">{won(tot_bal)}</b></div>
        <div class="sc-bar-track"><div class="sc-bar-fill" style="width:{min(tot_rate, 100):.1f}%;"></div></div>
        <div class="sc-split">
            <span>당해잔액: <b>{won(alloc_bal)}</b></span>
            <span>이월잔액: <b>{won(carry_bal)}</b></span>
        </div>
    </div>
    """
    return html.replace("\n", "")

def render_separated_budget_status(alloc_init, alloc_adj, carry, alloc_spent, carry_spent):
    alloc_final = alloc_init + alloc_adj
    tot_budget = alloc_final + carry
    tot_spent = alloc_spent + carry_spent
    tot_bal = tot_budget - tot_spent
    tot_rate = (tot_spent / tot_budget * 100) if tot_budget > 0 else 0.0

    alloc_bal = alloc_final - alloc_spent
    alloc_rate = (alloc_spent / alloc_final * 100) if alloc_final > 0 else 0.0

    carry_bal = carry - carry_spent
    carry_rate = (carry_spent / carry * 100) if carry > 0 else 0.0

    def r_col(r):
        return CNU_DANGER if r > 100 else ("#D97706" if r >= 85 else CNU_PRIMARY)

    adj_str = (
        f"<span style='color:{CNU_DANGER if alloc_adj < 0 else CNU_PRIMARY}; font-size:11.5px; font-weight:700;'>"
        f"({'증' if alloc_adj > 0 else '감'} {won(abs(alloc_adj))})</span>"
        if alloc_adj != 0 else ""
    )

    html = f"""
    <div style="display:flex; gap:12px; margin-bottom:14px; flex-wrap:wrap;">
        <div style="flex:1; min-width:230px; background:#FFFFFF; padding:15px 17px; border-radius:12px; border:1px solid #D6E8DD; border-top:4px solid {CNU_PRIMARY}; box-shadow:0 2px 6px rgba(0,61,34,0.05);">
            <div style="font-size:13.5px; font-weight:800; color:{CNU_DARK}; margin-bottom:10px;">🌿 당해 배정액 현황</div>
            <div style="display:flex; justify-content:space-between; margin-bottom:5px; font-size:12.5px; color:#475569;"><span>최종 배정액</span><span><b style="font-size:13.5px; color:#0F172A;">{won(alloc_final)}</b> {adj_str}</span></div>
            <div style="display:flex; justify-content:space-between; margin-bottom:5px; font-size:12.5px; color:#475569;"><span>당해 지출액</span><b style="color:{CNU_PRIMARY}; font-size:13.5px;">{won(alloc_spent)}</b></div>
            <div style="display:flex; justify-content:space-between; margin-bottom:9px; font-size:12.5px; color:#475569;"><span>당해 잔액</span><b style="color:{CNU_DANGER if alloc_bal < 0 else '#0F172A'}; font-size:14px;">{won(alloc_bal)}</b></div>
            <div style="height:6px; width:100%; background:#E2EFE8; border-radius:4px; overflow:hidden;"><div style="height:100%; width:{min(alloc_rate, 100):.1f}%; background:{r_col(alloc_rate)};"></div></div>
            <div style="text-align:right; font-size:11px; color:#64748B; margin-top:5px;">집행률 <b>{alloc_rate:.1f}%</b></div>
        </div>
        <div style="flex:1; min-width:230px; background:#FFFFFF; padding:15px 17px; border-radius:12px; border:1px solid #EFE3C2; border-top:4px solid {CNU_GOLD}; box-shadow:0 2px 6px rgba(184,134,11,0.06);">
            <div style="font-size:13.5px; font-weight:800; color:#854D0E; margin-bottom:10px;">🏅 전년 이월금 현황</div>
            <div style="display:flex; justify-content:space-between; margin-bottom:5px; font-size:12.5px; color:#475569;"><span>이월 예산</span><b style="font-size:13.5px; color:#0F172A;">{won(carry)}</b></div>
            <div style="display:flex; justify-content:space-between; margin-bottom:5px; font-size:12.5px; color:#475569;"><span>이월 지출액</span><b style="color:{CNU_GOLD}; font-size:13.5px;">{won(carry_spent)}</b></div>
            <div style="display:flex; justify-content:space-between; margin-bottom:9px; font-size:12.5px; color:#475569;"><span>이월 잔액</span><b style="color:{CNU_DANGER if carry_bal < 0 else '#0F172A'}; font-size:14px;">{won(carry_bal)}</b></div>
            <div style="height:6px; width:100%; background:#F5EFE0; border-radius:4px; overflow:hidden;"><div style="height:100%; width:{min(carry_rate, 100):.1f}%; background:{r_col(carry_rate)};"></div></div>
            <div style="text-align:right; font-size:11px; color:#64748B; margin-top:5px;">집행률 <b>{carry_rate:.1f}%</b></div>
        </div>
        <div style="flex:1; min-width:230px; background:linear-gradient(135deg, #EDF8F2 0%, #F7FCF9 100%); padding:15px 17px; border-radius:12px; border:1px solid {CNU_BORDER}; border-top:4px solid {CNU_DARK}; box-shadow:0 2px 8px rgba(0,61,34,0.08);">
            <div style="font-size:13.5px; font-weight:800; color:{CNU_DARK}; margin-bottom:10px;">📊 총 통합 현황</div>
            <div style="display:flex; justify-content:space-between; margin-bottom:5px; font-size:12.5px; color:#1E3A2F;"><span>총 가용예산</span><b style="font-size:13.5px;">{won(tot_budget)}</b></div>
            <div style="display:flex; justify-content:space-between; margin-bottom:5px; font-size:12.5px; color:#1E3A2F;"><span>총 지출금액</span><b style="color:{CNU_PRIMARY}; font-size:13.5px;">{won(tot_spent)}</b></div>
            <div style="display:flex; justify-content:space-between; margin-bottom:9px; font-size:12.5px; color:#1E3A2F;"><span>총 남은잔액</span><b style="color:{CNU_DANGER if tot_bal < 0 else CNU_DARK}; font-size:14.5px;">{won(tot_bal)}</b></div>
            <div style="height:6px; width:100%; background:#CDE6D8; border-radius:4px; overflow:hidden;"><div style="height:100%; width:{min(tot_rate, 100):.1f}%; background:{r_col(tot_rate)};"></div></div>
            <div style="text-align:right; font-size:11px; color:{CNU_PRIMARY}; margin-top:5px;">통합 집행률 <b>{tot_rate:.1f}%</b></div>
        </div>
    </div>
    """
    return html.replace("\n", "")

def style_fig(fig, h=360, showlegend=True):
    fig.update_layout(
        height=h,
        margin=dict(l=10, r=10, t=34, b=10),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Pretendard", size=12, color="#1E293B"),
        showlegend=showlegend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0)
    )
    fig.update_xaxes(gridcolor="#EBF2EE")
    fig.update_yaxes(gridcolor="#EBF2EE")
    return fig

# ====================================================
# 2.5. 예산 변경(1차~15차 직접 지정) 한눈에 보기 현황판 렌더러
# ====================================================
def _clean_reason_text(reason_str):
    s = str(reason_str or "").strip()
    s = re.sub(r"^\[전용(?:감액|증액)\s*[➔⬅→←]\s*[^\]]+\]\s*", "", s)
    return s.strip()

def _classify_round_type(g_df):
    pos_sum = int(g_df[g_df["증감액"] > 0]["증감액"].sum())
    neg_sum = int(g_df[g_df["증감액"] < 0]["증감액"].sum())
    net_sum = pos_sum + neg_sum
    if pos_sum > 0 and neg_sum < 0 and net_sum == 0:
        return "세목전용", "#006837", "#E8F5EE"
    if pos_sum > 0 and neg_sum < 0 and net_sum != 0:
        return "전용+증감", "#B8860B", "#FEFCE8"
    if net_sum > 0:
        return "추경/증액", "#0369A1", "#E0F2FE"
    if net_sum < 0:
        return "예산삭감", "#DC2626", "#FEE2E2"
    return "기타변경", "#475569", "#F1F5F9"

def _get_default_round_index(hist_df):
    """이미 등록된 가장 마지막 회차를 기본값으로 제안"""
    if hist_df is None or hist_df.empty or "변경회차" not in hist_df.columns:
        return 0
    rounds = [normalize_round_label(x) for x in hist_df["변경회차"].dropna().tolist()]
    rounds = [r for r in rounds if r in CHANGE_ROUND_OPTS]
    if not rounds:
        return 0
    last_r = sorted(set(rounds), key=natural_sort_key)[-1]
    return CHANGE_ROUND_OPTS.index(last_r)

def render_budget_history_overview(hist_df, bd_raw_df, scope_key, show_project_col=False):
    if hist_df is None or hist_df.empty:
        st.info("💡 아직 등록된 예산 변경(전용) 이력이 없습니다. 아래에서 회차(1차~15차)를 선택해 예산 전용 또는 변경을 기록하면 현황판이 자동으로 생성됩니다.")
        return

    h_work = hist_df.copy()
    h_work["증감액"] = pd.to_numeric(h_work["증감액"], errors="coerce").fillna(0).astype(int)
    h_work["변경일자"] = h_work["변경일자"].fillna("").astype(str).str.strip()
    h_work["변경사유"] = h_work["변경사유"].fillna("").astype(str).str.strip()
    if "변경회차" not in h_work.columns:
        h_work["변경회차"] = "1차"
    h_work["변경회차"] = h_work["변경회차"].apply(lambda x: normalize_round_label(x) or "1차")

    # 등록된 회차를 숫자순 정렬 (1차 -> 2차 -> ... -> 10차)
    unique_rounds = sorted(h_work["변경회차"].unique().tolist(), key=natural_sort_key)

    # 필터 바
    f_cols = st.columns([1.1, 1.3, 1.4]) if not show_project_col else st.columns([1.2, 1.0, 1.2, 1.2])
    sel_proj_f = []
    if show_project_col:
        with f_cols[0]:
            p_opts = sorted(h_work["과제/사업단명"].dropna().unique().tolist())
            sel_proj_f = st.multiselect("🎯 과제 필터", options=p_opts, default=[], key=f"hv_proj_{scope_key}")
        idx_type, idx_round, idx_kw = 1, 2, 3
    else:
        idx_type, idx_round, idx_kw = 0, 1, 2

    with f_cols[idx_type]:
        sel_type_f = st.selectbox("🏷️ 변경 유형", ["전체 유형", "세목전용", "추경/증액", "예산삭감", "전용+증감"], key=f"hv_type_{scope_key}")
    with f_cols[idx_round]:
        round_opts = ["전체 회차"] + list(reversed(unique_rounds))
        sel_round_f = st.selectbox("📅 변경 회차 선택", round_opts, key=f"hv_round_{scope_key}")
    with f_cols[idx_kw]:
        sel_kw_f = st.text_input("🔎 세목 / 변경사유 검색", placeholder="예: 여비, 결재번호", key=f"hv_kw_{scope_key}")

    f_df = h_work.copy()
    if sel_proj_f:
        f_df = f_df[f_df["과제/사업단명"].isin(sel_proj_f)]
    if sel_round_f != "전체 회차":
        f_df = f_df[f_df["변경회차"] == sel_round_f]
    if sel_kw_f.strip():
        kw = sel_kw_f.strip()
        f_df = f_df[
            f_df["변경사유"].str.contains(kw, case=False, na=False) |
            f_df["비목"].astype(str).str.contains(kw, case=False, na=False) |
            f_df["보조세목"].astype(str).str.contains(kw, case=False, na=False)
        ]

    # 회차별 유형 필터 적용 (1-튜플 안전 처리)
    if sel_type_f != "전체 유형" and not f_df.empty:
        keep_keys = []
        grp_cols = ["변경회차", "과제/사업단명"] if show_project_col else "변경회차"
        for g_key, g_sub in f_df.groupby(grp_cols):
            r_type, _, _ = _classify_round_type(g_sub)
            if r_type == sel_type_f:
                keep_keys.append(g_key)
        if keep_keys:
            if show_project_col:
                f_df = f_df[f_df.set_index(["변경회차", "과제/사업단명"]).index.isin(keep_keys)]
            else:
                f_df = f_df[f_df["변경회차"].isin(keep_keys)]
        else:
            f_df = f_df.iloc[0:0]

    if f_df.empty:
        st.info("선택한 필터 조건에 해당하는 예산 변경 기록이 없습니다.")
        return

    # 1. 상단 4단 요약 카드
    round_cnt = f_df["변경회차"].nunique()
    row_cnt = len(f_df)
    tot_pos = int(f_df[f_df["증감액"] > 0]["증감액"].sum())
    tot_neg = int(f_df[f_df["증감액"] < 0]["증감액"].sum())
    net_sum = tot_pos + tot_neg
    net_sub = "총액 변동 없음 (순수 세목 전용)" if net_sum == 0 else ("순 증액 (추경/추가배정)" if net_sum > 0 else "순 감액 (예산 삭감)")
    net_color = CNU_DARK if net_sum == 0 else (CNU_PRIMARY if net_sum > 0 else CNU_DANGER)

    round_card_val = f"{sel_round_f} / {row_cnt}건" if sel_round_f != "전체 회차" else f"총 {round_cnt}회 / {row_cnt}건"
    render_metric_row([
        metric_card("🗓️", "변경 회차 · 건수", round_card_val, f"최근 변경일: {f_df['변경일자'].max()}", CNU_DARK),
        metric_card("📈", "누적 증액 (+)", f"+{won(tot_pos)}", f"{len(f_df[f_df['증감액'] > 0])}건 증액", CNU_PRIMARY),
        metric_card("📉", "누적 감액 (-)", f"-{won(abs(tot_neg))}", f"{len(f_df[f_df['증감액'] < 0])}건 감액", CNU_DANGER),
        metric_card("⚖️", "순 증감액", signed_won(net_sum), net_sub, net_color),
    ])

    # 2. 세목별 최초 -> 누적증감 -> 최종 대조 데이터 구성
    cat_cols = ["과제/사업단명", "비목", "보조비목", "보조세목"] if show_project_col else ["비목", "보조비목", "보조세목"]
    hist_by_cat = f_df.groupby(cat_cols).agg(
        누적증감액=("증감액", "sum"),
        변경건수=("증감액", "count")
    ).reset_index()

    if bd_raw_df is not None and not bd_raw_df.empty:
        bd_tmp = bd_raw_df.copy()
        if sel_proj_f:
            bd_tmp = bd_tmp[bd_tmp["과제/사업단명"].isin(sel_proj_f)]
        bd_init_sum = bd_tmp.groupby(cat_cols)["최초배정액"].sum().reset_index()
    else:
        bd_init_sum = pd.DataFrame(columns=cat_cols + ["최초배정액"])

    compare_df = pd.merge(hist_by_cat, bd_init_sum, on=cat_cols, how="left").fillna({"최초배정액": 0})
    compare_df["최초배정액"] = pd.to_numeric(compare_df["최초배정액"], errors="coerce").fillna(0).astype(int)
    compare_df["누적증감액"] = pd.to_numeric(compare_df["누적증감액"], errors="coerce").fillna(0).astype(int)
    compare_df["최종배정액"] = compare_df["최초배정액"] + compare_df["누적증감액"]
    compare_df["변동률"] = compare_df.apply(
        lambda r: f"{(r['누적증감액'] / r['최초배정액'] * 100):+.1f}%" if r["최초배정액"] > 0 else ("신규편성" if r["누적증감액"] > 0 else "-"),
        axis=1
    )
    compare_df = sort_by_master_categories(compare_df, st.session_state.get("categories", pd.DataFrame()))

    # 3. 3개 서브 탭
    timeline_label = sel_round_f if sel_round_f != "전체 회차" else f"전체 {round_cnt}회"
    ov_t1, ov_t2, ov_t3 = st.tabs([
        "📊 세목별 증감 차트 & 최초➔최종 대조표",
        f"🕒 회차별 변경 타임라인 ({timeline_label})",
        "📋 회차별 세목 변동 매트릭스 (1차~N차)"
    ])

    with ov_t1:
        c_chart, c_tbl = st.columns([0.95, 1.25])
        with c_chart:
            st.markdown("###### 📊 세목별 누적 증감액 (진녹색=증액 / 레드=감액)")
            chart_src = compare_df[compare_df["누적증감액"] != 0].copy()
            if not chart_src.empty:
                if show_project_col:
                    chart_src["세목라벨"] = chart_src.apply(lambda r: f"{str(r['과제/사업단명'])[:10]} | {r['보조세목']}", axis=1)
                else:
                    chart_src["세목라벨"] = chart_src.apply(lambda r: f"[{r['비목']}] {r['보조세목']}", axis=1)
                chart_src = chart_src.sort_values(by="누적증감액", ascending=True)
                chart_src["색상"] = np.where(chart_src["누적증감액"] >= 0, "증액(+)", "감액(-)")
                fig_diff = px.bar(
                    chart_src, y="세목라벨", x="누적증감액", color="색상", orientation="h",
                    color_discrete_map={"증액(+)": CNU_PRIMARY, "감액(-)": CNU_DANGER},
                    text=chart_src["누적증감액"].apply(signed_won)
                )
                fig_diff.update_traces(textposition="outside", cliponaxis=False, hovertemplate="%{y}<br>누적증감: ₩%{x:,.0f}<extra></extra>")
                fig_diff.add_vline(x=0, line_color="#334155", line_width=1.5)
                st.plotly_chart(style_fig(fig_diff, h=max(300, 34 * len(chart_src) + 90), showlegend=True), use_container_width=True)
            else:
                st.info("세목별 순 누적 증감액이 모두 0원입니다.")

        with c_tbl:
            st.markdown("###### 🔎 변동 세목 '최초 ➔ 누적증감 ➔ 최종' 대조표")
            disp_cols = (["과제/사업단명"] if show_project_col else []) + ["비목", "보조세목", "최초배정액", "누적증감액", "최종배정액", "변동률", "변경건수"]
            st.dataframe(
                safe_get_columns(compare_df, disp_cols),
                use_container_width=True, hide_index=True,
                column_config={
                    "최초배정액": st.column_config.NumberColumn("최초배정", format="₩%,d"),
                    "누적증감액": st.column_config.NumberColumn("누적증감", format="₩%,d"),
                    "최종배정액": st.column_config.NumberColumn("최종배정", format="₩%,d"),
                    "변경건수": st.column_config.NumberColumn("건수", format="%d건")
                }
            )

    with ov_t2:
        st.caption("💡 직접 지정한 **변경회차(1차~15차)** 기준으로 묶어 보여줍니다. 1:1 세목 전용은 `출발세목 ➔ 도착세목` 한 줄로 요약됩니다.")
        grp_keys = ["변경회차", "과제/사업단명"] if show_project_col else "변경회차"

        def _round_sort_key(item):
            k = item[0]
            if isinstance(k, tuple):
                return (natural_sort_key(k[0]), str(k[1]) if len(k) > 1 else "")
            return (natural_sort_key(k), "")

        rounds_sorted = sorted(f_df.groupby(grp_keys), key=_round_sort_key, reverse=True)

        for g_key, g_sub in rounds_sorted:
            r_round = g_key[0] if isinstance(g_key, tuple) else g_key
            r_proj = g_key[1] if (isinstance(g_key, tuple) and len(g_key) > 1) else ""
            r_dates = sorted([d for d in g_sub["변경일자"].dropna().unique().tolist() if d])
            if not r_dates:
                date_label = "-"
            elif len(r_dates) == 1:
                date_label = r_dates[0]
            else:
                date_label = f"{r_dates[0]} ~ {r_dates[-1]}"

            r_type, r_col, r_bg = _classify_round_type(g_sub)
            r_pos = int(g_sub[g_sub["증감액"] > 0]["증감액"].sum())
            r_neg = int(g_sub[g_sub["증감액"] < 0]["증감액"].sum())
            r_net = r_pos + r_neg

            neg_rows = g_sub[g_sub["증감액"] < 0].reset_index(drop=True)
            pos_rows = g_sub[g_sub["증감액"] > 0].reset_index(drop=True)
            used_pos = set()
            lines_html = ""

            for _, nr in neg_rows.iterrows():
                n_amt = abs(int(nr["증감액"]))
                n_reason = _clean_reason_text(nr["변경사유"])
                matched_p_idx = None
                for p_i, pr in pos_rows.iterrows():
                    if p_i in used_pos:
                        continue
                    if int(pr["증감액"]) == n_amt and _clean_reason_text(pr["변경사유"]) == n_reason:
                        matched_p_idx = p_i
                        break
                if matched_p_idx is None:
                    for p_i, pr in pos_rows.iterrows():
                        if p_i not in used_pos and int(pr["증감액"]) == n_amt:
                            matched_p_idx = p_i
                            break

                if matched_p_idx is not None:
                    used_pos.add(matched_p_idx)
                    pr = pos_rows.loc[matched_p_idx]
                    reason_disp = html_lib.escape(n_reason or "세목 간 전용")
                    lines_html += (
                        f'<div class="hist-item-line">'
                        f'<span>🔀 <b>{html_lib.escape(str(nr["보조세목"]))}</b> ➔ <b style="color:{CNU_PRIMARY};">{html_lib.escape(str(pr["보조세목"]))}</b>'
                        f' <span style="color:#64748B;">({reason_disp})</span></span>'
                        f'<span style="font-weight:800; color:{CNU_DARK};">{won(n_amt)}</span>'
                        f'</div>'
                    )
                else:
                    reason_disp = html_lib.escape(n_reason or str(nr["변경사유"]))
                    lines_html += (
                        f'<div class="hist-item-line">'
                        f'<span>📉 <b>[{html_lib.escape(str(nr["비목"]))}] {html_lib.escape(str(nr["보조세목"]))}</b>'
                        f' <span style="color:#64748B;">({reason_disp})</span></span>'
                        f'<span style="font-weight:800; color:{CNU_DANGER};">{signed_won(int(nr["증감액"]))}</span>'
                        f'</div>'
                    )

            for p_i, pr in pos_rows.iterrows():
                if p_i in used_pos:
                    continue
                p_reason = html_lib.escape(_clean_reason_text(pr["변경사유"]) or str(pr["변경사유"]))
                lines_html += (
                    f'<div class="hist-item-line">'
                    f'<span>📈 <b>[{html_lib.escape(str(pr["비목"]))}] {html_lib.escape(str(pr["보조세목"]))}</b>'
                    f' <span style="color:#64748B;">({p_reason})</span></span>'
                    f'<span style="font-weight:800; color:{CNU_PRIMARY};">{signed_won(int(pr["증감액"]))}</span>'
                    f'</div>'
                )

            proj_badge = f'<span class="hist-badge" style="background:#F1F5F9; color:#334155;">{html_lib.escape(r_proj)}</span>' if r_proj else ""
            card_html = (
                f'<div class="hist-round-card" style="border-left-color:{r_col};">'
                f'<div class="hist-round-head">'
                f'<div>'
                f'<span class="hist-badge" style="background:{CNU_DARK}; color:#FFF;">제{html_lib.escape(str(r_round))} 변경</span>'
                f'<span class="hist-badge" style="background:{r_bg}; color:{r_col};">{r_type}</span>'
                f'{proj_badge}'
                f'<span style="font-size:12.5px; font-weight:700; color:#334155;">📅 {html_lib.escape(date_label)}</span>'
                f'</div>'
                f'<div style="font-size:12px; color:#475569;">'
                f'증액 <b style="color:{CNU_PRIMARY};">+{won(r_pos)}</b> · 감액 <b style="color:{CNU_DANGER};">-{won(abs(r_neg))}</b> · 순증감 <b>{signed_won(r_net)}</b>'
                f'</div>'
                f'</div>'
                f'{lines_html}'
                f'</div>'
            )
            st.markdown(card_html, unsafe_allow_html=True)

    with ov_t3:
        st.caption("💡 1차~N차 변경 때마다 각 세목이 얼마나 증감해 최종 배정액이 되었는지 가로 표로 한눈에 비교합니다.")
        present_rounds = sorted(f_df["변경회차"].unique().tolist(), key=natural_sort_key)
        piv = f_df.pivot_table(index=cat_cols, columns="변경회차", values="증감액", aggfunc="sum", fill_value=0).reset_index()
        mat = pd.merge(compare_df[cat_cols + ["최초배정액"]], piv, on=cat_cols, how="right").fillna({"최초배정액": 0})
        mat["최초배정액"] = pd.to_numeric(mat["최초배정액"], errors="coerce").fillna(0).astype(int)

        present_rounds = [c for c in present_rounds if c in mat.columns]
        mat["최종배정액"] = mat["최초배정액"] + mat[present_rounds].sum(axis=1)
        mat = sort_by_master_categories(mat, st.session_state.get("categories", pd.DataFrame()))

        final_cols = (["과제/사업단명"] if show_project_col else []) + ["비목", "보조세목", "최초배정액"] + present_rounds + ["최종배정액"]
        col_cfg = {
            "최초배정액": st.column_config.NumberColumn("최초배정", format="₩%,d"),
            "최종배정액": st.column_config.NumberColumn("최종배정", format="₩%,d"),
        }
        for rc in present_rounds:
            col_cfg[rc] = st.column_config.NumberColumn(f"{rc} 증감", format="₩%,d")

        st.dataframe(safe_get_columns(mat, final_cols), use_container_width=True, hide_index=True, column_config=col_cfg)

# ====================================================
# 3. UI Dropdown & Live Category Balance Helpers
# ====================================================
def get_bimok_list(cur_b=None):
    c_df = st.session_state.get("categories", pd.DataFrame())
    if not c_df.empty and "비목" in c_df.columns:
        opts = [x for x in c_df["비목"].dropna().unique().tolist() if str(x).strip() != ""]
        if opts:
            return opts
    return ["운영비", "인건비", "여비"]

def get_category_options_with_split_budget(b_name, y_str, p_name, only_budgeted=False):
    all_cats = st.session_state.get("categories", pd.DataFrame())
    bd = apply_budget_history(
        st.session_state.get("budget_details", pd.DataFrame()),
        st.session_state.get("budget_history", pd.DataFrame())
    )
    proj_bd = bd[(bd["사업명"] == b_name) & (bd["집행차수"] == y_str) & (bd["과제/사업단명"] == p_name)] if not bd.empty else pd.DataFrame()

    e_df = st.session_state.get("expenses", pd.DataFrame())
    proj_exp = e_df[(e_df["사업명"] == b_name) & (e_df["집행차수"] == y_str) & (e_df["과제/사업단명"] == p_name)] if not e_df.empty else pd.DataFrame()
    if not proj_exp.empty and "재원구분" not in proj_exp.columns:
        proj_exp = proj_exp.copy()
        proj_exp["재원구분"] = "당해 배정액"

    opts, cmap, info_map = [], {}, {}
    cat_pairs, seen = [], set()
    if not all_cats.empty:
        for _, r in all_cats.iterrows():
            key = (str(r["비목"]).strip(), str(r["보조비목"]).strip(), str(r["보조세목"]).strip())
            if key not in seen and key[0]:
                seen.add(key)
                cat_pairs.append(key)
    if not proj_bd.empty:
        for _, r in proj_bd.iterrows():
            key = (str(r["비목"]).strip(), str(r["보조비목"]).strip(), str(r["보조세목"]).strip())
            if key not in seen and key[0]:
                seen.add(key)
                cat_pairs.append(key)

    budgeted_opts, zero_opts = [], []
    for b, bb, bs in cat_pairs:
        match = proj_bd[(proj_bd["비목"] == b) & (proj_bd["보조비목"] == bb) & (proj_bd["보조세목"] == bs)] if not proj_bd.empty else pd.DataFrame()
        if not match.empty:
            c_init = safe_int(match.iloc[0].get("최초배정액", 0))
            c_adj = safe_int(match.iloc[0].get("예산증감액", 0))
            c_alloc = c_init + c_adj
            c_carry = safe_int(match.iloc[0].get("이월금", 0))
        else:
            c_init, c_adj, c_alloc, c_carry = 0, 0, 0, 0

        if not proj_exp.empty:
            ce = proj_exp[(proj_exp["비목"] == b) & (proj_exp["보조비목"] == bb) & (proj_exp["보조세목"] == bs)]
            c_alloc_spent = int(ce[ce["재원구분"] == "당해 배정액"]["지출액"].sum())
            c_carry_spent = int(ce[ce["재원구분"] == "전년 이월금"]["지출액"].sum())
        else:
            c_alloc_spent, c_carry_spent = 0, 0

        c_alloc_bal = c_alloc - c_alloc_spent
        c_carry_bal = c_carry - c_carry_spent
        has_budget = (c_alloc != 0 or c_carry != 0 or c_alloc_spent != 0 or c_carry_spent != 0)

        carry_txt = f" | 이월잔액 {won(c_carry_bal)}" if c_carry > 0 or c_carry_spent > 0 else ""
        label = f"[{b} > {bs}] 당해잔액 {won(c_alloc_bal)}{carry_txt}"

        cmap[label] = (b, bb, bs)
        info_map[label] = {
            "init": c_init, "adj": c_adj, "alloc": c_alloc, "carry": c_carry,
            "alloc_spent": c_alloc_spent, "carry_spent": c_carry_spent,
            "alloc_bal": c_alloc_bal, "carry_bal": c_carry_bal,
            "has_budget": has_budget
        }
        if has_budget:
            budgeted_opts.append(label)
        else:
            zero_opts.append(label)

    opts = budgeted_opts if (only_budgeted and budgeted_opts) else (budgeted_opts + zero_opts)
    return opts, cmap, info_map

def build_project_category_summary(b_name, y_str, p_name):
    bd_b = apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
    proj_bd = bd_b[(bd_b["사업명"] == b_name) & (bd_b["집행차수"] == y_str) & (bd_b["과제/사업단명"] == p_name)].copy() if not bd_b.empty else pd.DataFrame()

    e_df = st.session_state["expenses"]
    proj_exp = e_df[(e_df["사업명"] == b_name) & (e_df["집행차수"] == y_str) & (e_df["과제/사업단명"] == p_name)].copy() if not e_df.empty else pd.DataFrame()
    if not proj_exp.empty and "재원구분" not in proj_exp.columns:
        proj_exp["재원구분"] = "당해 배정액"

    if not proj_exp.empty:
        e_alloc = proj_exp[proj_exp["재원구분"] == "당해 배정액"].groupby(["비목", "보조비목", "보조세목"])["지출액"].sum().reset_index().rename(columns={"지출액": "배정지출액"})
        e_carry = proj_exp[proj_exp["재원구분"] == "전년 이월금"].groupby(["비목", "보조비목", "보조세목"])["지출액"].sum().reset_index().rename(columns={"지출액": "이월지출액"})
    else:
        e_alloc = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "배정지출액"])
        e_carry = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "이월지출액"])

    proj_bd_active = proj_bd[
        (pd.to_numeric(proj_bd["최초배정액"], errors="coerce").fillna(0) != 0) |
        (pd.to_numeric(proj_bd["예산증감액"], errors="coerce").fillna(0) != 0) |
        (pd.to_numeric(proj_bd["이월금"], errors="coerce").fillna(0) > 0)
    ].copy() if not proj_bd.empty else pd.DataFrame()

    proj_bd_sub = safe_get_columns(proj_bd_active, ["비목", "보조비목", "보조세목", "최초배정액", "예산증감액", "이월금", "비고"])
    merged = pd.merge(proj_bd_sub, e_alloc, on=["비목", "보조비목", "보조세목"], how="outer")
    merged = pd.merge(merged, e_carry, on=["비목", "보조비목", "보조세목"], how="outer").fillna({
        "최초배정액": 0, "예산증감액": 0, "이월금": 0, "배정지출액": 0, "이월지출액": 0, "비고": ""
    })

    for col in ["최초배정액", "예산증감액", "이월금", "배정지출액", "이월지출액"]:
        merged[col] = pd.to_numeric(merged[col], errors="coerce").fillna(0).astype(int)

    merged["최종배정액"] = merged["최초배정액"] + merged["예산증감액"]
    merged["당해잔액"] = merged["최종배정액"] - merged["배정지출액"]
    merged["이월잔액"] = merged["이월금"] - merged["이월지출액"]
    merged["세목가용예산"] = merged["최종배정액"] + merged["이월금"]
    merged["총지출액"] = merged["배정지출액"] + merged["이월지출액"]
    merged["총잔액"] = merged["세목가용예산"] - merged["총지출액"]
    merged["집행률(%)"] = np.where(merged["세목가용예산"] > 0, (merged["총지출액"] / merged["세목가용예산"] * 100).round(1), 0.0)
    merged = sort_by_master_categories(merged, st.session_state.get("categories", pd.DataFrame()))
    return merged, proj_bd_active, proj_exp

# ====================================================
# 4. Data Cleaning & Migration (기존 스키마 100% 호환)
# ====================================================
def safe_get_columns(df, required_cols, default_values=None):
    if df is None or not isinstance(df, pd.DataFrame):
        df = pd.DataFrame()
    df = df.copy()
    if default_values is None:
        default_values = {}
    for col in required_cols:
        if col not in df.columns:
            df[col] = default_values.get(
                col,
                0 if ("배정액" in col or "증감액" in col or "이월금" in col or "지출액" in col or col == "No") else ""
            )
    return df[required_cols]

def ensure_business_tag(df, default_business_name, required_cols):
    if df is None or not isinstance(df, pd.DataFrame):
        df = pd.DataFrame()
    df = df.copy()
    if "사업명" not in df.columns:
        df["사업명"] = default_business_name
    else:
        df["사업명"] = df["사업명"].fillna(default_business_name).astype(str).str.strip()
        df["사업명"] = np.where(df["사업명"] == "", default_business_name, df["사업명"])
    df["사업명"] = df["사업명"].map(normalize_anchor_text)
    cols = ["사업명"] + [c for c in required_cols if c != "사업명"]
    return safe_get_columns(df, cols)

def clean_businesses(df):
    default_b = [{"사업코드": "4-3", "사업명": "앵커 사업단 (광주형 미래라이프)", "총괄책임자": "", "사업기간": "2025. 6. ~ 2030. 2.", "비고": "메인 사업"}]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(default_b)
    df = df.copy()
    expected_cols = ["사업코드", "사업명", "총괄책임자", "사업기간", "비고"]
    df = safe_get_columns(df, expected_cols)
    for col in expected_cols:
        df[col] = df[col].fillna("").astype(str).str.strip()
    df["사업명"] = df["사업명"].map(normalize_anchor_text)
    df = df[df["사업명"] != ""]
    if df.empty:
        return pd.DataFrame(default_b)
    df["_sort_key"] = df["사업코드"].apply(natural_sort_key)
    df = df.sort_values(by=["_sort_key", "사업명"]).drop(columns=["_sort_key"]).reset_index(drop=True)
    return df

def clean_budget_projects(df, default_b_name):
    expected_cols = ["사업명", "집행차수", "과제코드", "과제/사업단명", "책임자", "최초배정액", "예산증감액", "이월금", "비고"]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame([
            {"사업명": default_b_name, "집행차수": "1차년도", "과제코드": "4-3-0", "과제/사업단명": "사업단 본과제 (4-3 광주형 미래라이프)", "책임자": "", "최초배정액": 140000000, "예산증감액": 0, "이월금": 0, "비고": ""},
        ])
    df = df.copy()
    if "배정예산액" in df.columns:
        if "최초배정액" not in df.columns:
            df["최초배정액"] = df["배정예산액"]
        if "예산증감액" not in df.columns:
            df["예산증감액"] = 0
        df = df.drop(columns=["배정예산액"], errors="ignore")
    if "배정예산액_1차" in df.columns:
        new_rows = []
        for _, row in df.iterrows():
            for y in range(1, 6):
                alloc = safe_int(row.get(f"배정예산액_{y}차", 0))
                carry = safe_int(row.get(f"이월금_{y}차", 0))
                if alloc > 0 or carry > 0 or y == 1:
                    new_rows.append({
                        "사업명": row.get("사업명", default_b_name), "집행차수": f"{y}차년도", "과제코드": row.get("과제코드", ""),
                        "과제/사업단명": row.get("과제/사업단명", ""), "책임자": row.get("책임자", ""),
                        "최초배정액": alloc, "예산증감액": 0, "이월금": carry, "비고": row.get("비고", "")
                    })
        df = pd.DataFrame(new_rows)

    df = ensure_business_tag(df, default_b_name, expected_cols)
    df["집행차수"] = df["집행차수"].fillna("1차년도").astype(str).str.strip()
    df["과제코드"] = df["과제코드"].fillna("").astype(str).str.strip()
    df["과제/사업단명"] = df["과제/사업단명"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    df["책임자"] = df["책임자"].fillna("").astype(str).str.strip()
    for c in ["최초배정액", "예산증감액", "이월금"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)
    df["비고"] = df["비고"].fillna("").astype(str).str.strip()
    df = df[df["과제/사업단명"] != ""]
    if "과제코드" in df.columns and not df.empty:
        df["_sort_key"] = df["과제코드"].apply(natural_sort_key)
        df = df.sort_values(by=["사업명", "집행차수", "_sort_key"]).drop(columns=["_sort_key"]).reset_index(drop=True)
    return df

def clean_budget_details(df, default_b_name):
    expected_cols = ["사업명", "집행차수", "과제/사업단명", "비목", "보조비목", "보조세목", "최초배정액", "예산증감액", "이월금", "비고"]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame([
            {"사업명": default_b_name, "집행차수": "1차년도", "과제/사업단명": "사업단 본과제 (4-3 광주형 미래라이프)", "비목": "운영비", "보조비목": "일반수용비", "보조세목": "일반수용비(3)", "최초배정액": 50000000, "예산증감액": 0, "이월금": 0, "비고": ""},
        ])
    df = df.copy()
    if "배정예산액" in df.columns:
        if "최초배정액" not in df.columns:
            df["최초배정액"] = df["배정예산액"]
        if "예산증감액" not in df.columns:
            df["예산증감액"] = 0
        df = df.drop(columns=["배정예산액"], errors="ignore")
    if "배정예산액_1차" in df.columns:
        new_rows = []
        for _, row in df.iterrows():
            for y in range(1, 6):
                alloc = safe_int(row.get(f"배정예산액_{y}차", 0))
                carry = safe_int(row.get(f"이월금_{y}차", 0))
                if alloc > 0 or carry > 0 or y == 1:
                    new_rows.append({
                        "사업명": row.get("사업명", default_b_name), "집행차수": f"{y}차년도", "과제/사업단명": row.get("과제/사업단명", ""),
                        "비목": row.get("비목", ""), "보조비목": row.get("보조비목", ""), "보조세목": row.get("보조세목", ""),
                        "최초배정액": alloc, "예산증감액": 0, "이월금": carry, "비고": row.get("비고", "")
                    })
        df = pd.DataFrame(new_rows)

    df = ensure_business_tag(df, default_b_name, expected_cols)
    df["집행차수"] = df["집행차수"].fillna("1차년도").astype(str).str.strip()
    df["과제/사업단명"] = df["과제/사업단명"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    for c in ["비목", "보조비목", "보조세목", "비고"]:
        df[c] = df[c].fillna("").astype(str).str.strip()
    for c in ["최초배정액", "예산증감액", "이월금"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)
    return df[(df["과제/사업단명"] != "") & (df["비목"] != "")].reset_index(drop=True)

def clean_budget_history(df, default_b_name):
    expected_cols = ["No", "사업명", "집행차수", "변경회차", "변경일자", "과제/사업단명", "비목", "보조비목", "보조세목", "증감액", "변경사유"]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(columns=expected_cols)
    df = df.copy()
    if "변경회차" not in df.columns:
        df["변경회차"] = ""
    df = ensure_business_tag(df, default_b_name, expected_cols)
    df["No"] = pd.to_numeric(df.get("No", 0), errors="coerce").fillna(0).astype(int)
    max_no = safe_max_no(df)
    for idx, row in df.iterrows():
        if row["No"] <= 0:
            max_no += 1
            df.loc[idx, "No"] = max_no
    df["집행차수"] = df["집행차수"].fillna("1차년도").astype(str).str.strip()
    df["변경일자"] = df["변경일자"].fillna(str(datetime.now().date())).astype(str).str.strip()
    df["과제/사업단명"] = df["과제/사업단명"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    for c in ["비목", "보조비목", "보조세목", "변경사유"]:
        df[c] = df[c].fillna("").astype(str).str.strip()
    df["증감액"] = pd.to_numeric(df["증감액"], errors="coerce").fillna(0).astype(int)
    df = df[df["과제/사업단명"] != ""].reset_index(drop=True)

    # 변경회차 정규화 및 기존 데이터(미입력) 날짜순 자동 마이그레이션
    df["변경회차"] = df["변경회차"].apply(normalize_round_label)
    empty_mask = df["변경회차"] == ""
    if empty_mask.any():
        for (_, _, _), g_idx in df.groupby(["사업명", "집행차수", "과제/사업단명"]).groups.items():
            sub_dates = sorted(df.loc[g_idx, "변경일자"].dropna().unique().tolist())
            d_map = {d: f"{i+1}차" for i, d in enumerate(sub_dates)}
            for idx in g_idx:
                if df.loc[idx, "변경회차"] == "":
                    df.loc[idx, "변경회차"] = d_map.get(df.loc[idx, "변경일자"], "1차")
    return df

def clean_expenses(df, default_b_name):
    expected_cols = ["No", "집행차수", "재원구분", "지출일자", "사업명", "과제/사업단명", "비목", "보조비목", "보조세목", "지출액", "지출처/적요", "지급상태", "비고"]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(columns=expected_cols)
    df = df.copy()
    if "집행차수" not in df.columns:
        df["집행차수"] = "1차년도"
    if "재원구분" not in df.columns:
        df["재원구분"] = "당해 배정액"
    df = ensure_business_tag(df, default_b_name, expected_cols)
    df["No"] = pd.to_numeric(df.get("No", 0), errors="coerce").fillna(0).astype(int)
    max_no = safe_max_no(df)
    for idx, row in df.iterrows():
        if row["No"] <= 0:
            max_no += 1
            df.loc[idx, "No"] = max_no
    df["집행차수"] = df["집행차수"].replace("", "1차년도").fillna("1차년도").astype(str).str.strip()
    df["재원구분"] = df["재원구분"].replace("", "당해 배정액").fillna("당해 배정액").astype(str).str.strip()
    # 신청·임시저장(지출예정(품의중)) 건은 아직 지출 전이므로 지출일을 비워 둡니다. 그 외 건만 빈 날짜를 오늘로 채웁니다.
    _dt_txt = df["지출일자"].fillna("").astype(str).str.strip().replace({"nan": "", "None": "", "NaT": ""})
    _st_txt = df["지급상태"].fillna("지급완료").astype(str).str.strip()
    df["지출일자"] = _dt_txt.where((_dt_txt != "") | (_st_txt == "지출예정(품의중)"), str(datetime.now().date()))
    df["과제/사업단명"] = df["과제/사업단명"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    for c in ["비목", "보조비목", "보조세목", "지출처/적요", "비고"]:
        df[c] = df[c].fillna("").astype(str).str.strip()
    df["지출액"] = pd.to_numeric(df["지출액"], errors="coerce").fillna(0).astype(int)
    df["지급상태"] = df["지급상태"].fillna("지급완료").astype(str).str.strip()
    return df[df["과제/사업단명"] != ""].reset_index(drop=True)

def clean_categories(df):
    expected_cols = ["비목", "보조비목", "보조세목", "설명"]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame([{"비목": "운영비", "보조비목": "일반수용비", "보조세목": "일반수용비(3)", "설명": "일반 수용비"}])
    df = df.copy()
    df = safe_get_columns(df, expected_cols)
    for c in expected_cols:
        df[c] = df[c].fillna("").astype(str).str.strip()
    return df[(df["비목"] != "") | (df["보조비목"] != "") | (df["보조세목"] != "")].reset_index(drop=True)

def clean_kpi_details(df, default_b_name):
    expected_cols = ["No", "사업명", "집행차수", "단위과제", "지표명", "실적일자", "활동/상세내역", "상세실적값", "실적증빙/비고"]
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(columns=expected_cols)
    df = df.copy()
    df = ensure_business_tag(df, default_b_name, expected_cols)
    df["No"] = pd.to_numeric(df.get("No", 0), errors="coerce").fillna(0).astype(int)
    max_no = safe_max_no(df)
    for idx, row in df.iterrows():
        if row["No"] <= 0:
            max_no += 1
            df.loc[idx, "No"] = max_no
    df["집행차수"] = df["집행차수"].fillna("1차년도").astype(str).str.strip()
    df["단위과제"] = df["단위과제"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    df["지표명"] = df["지표명"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    df["실적일자"] = pd.to_datetime(df["실적일자"], errors="coerce").dt.strftime("%Y-%m-%d").fillna(str(datetime.now().date()))
    df["상세실적값"] = pd.to_numeric(df.get("상세실적값", 0), errors="coerce").fillna(0).astype(float)
    for c in ["활동/상세내역", "실적증빙/비고"]:
        df[c] = df[c].fillna("").astype(str).str.strip()
    return df[df["지표명"] != ""].reset_index(drop=True)

def parse_kpi_excel(filepath="성과지표.xlsx"):
    expected_order = [
        "No", "지표구분", "단위과제", "지표번호", "지표명", "단위", "가중치", "기준값",
        "목푯값_1차", "목푯값_2차", "목푯값_3차", "목푯값_4차", "목푯값_5차",
        "실적값_1차", "실적값_2차", "실적값_3차", "실적값_4차", "실적값_5차",
        "컨소_기준값", "컨소_목푯값_1차", "컨소_목푯값_2차", "컨소_목푯값_3차", "컨소_목푯값_4차", "컨소_목푯값_5차",
        "컨소_실적값_1차", "컨소_실적값_2차", "컨소_실적값_3차", "컨소_실적값_4차", "컨소_실적값_5차", "비고"
    ]
    return pd.DataFrame(columns=expected_order)

def clean_kpis(df):
    expected_order = parse_kpi_excel().columns.tolist()
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return parse_kpi_excel()
    df = df.copy()
    df = safe_get_columns(df, expected_order)
    df["No"] = pd.to_numeric(df["No"], errors="coerce").fillna(0).astype(int)
    max_no = safe_max_no(df)
    for idx, row in df.iterrows():
        if row["No"] <= 0:
            max_no += 1
            df.loc[idx, "No"] = max_no
    df["지표명"] = df["지표명"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    df["단위과제"] = df["단위과제"].fillna("").astype(str).str.strip().map(normalize_anchor_text)
    df["지표구분"] = df["지표구분"].fillna("공통").astype(str).str.strip()
    for col in expected_order:
        if col != "No":
            df[col] = df[col].apply(lambda x: "" if (pd.isna(x) or str(x).strip() in ["nan", "None"]) else str(x).strip())
    unit_order = []
    for u in df["단위과제"].tolist():
        if u and u not in unit_order:
            unit_order.append(u)
    df["지표구분_order"] = df["지표구분"].map(lambda x: 0 if x == "공통" else 1)
    df["단위과제_order"] = df["단위과제"].map(lambda x: unit_order.index(x) if x in unit_order else 999)
    df["지표번호_sort"] = df["지표번호"].apply(natural_sort_key)
    df = df.sort_values(by=["지표구분_order", "단위과제_order", "지표번호_sort", "No"]).reset_index(drop=True)
    df = df.drop(columns=["지표구분_order", "단위과제_order", "지표번호_sort"])
    return df[df["지표명"] != ""].reset_index(drop=True)

def classify_kpi_type(num_str, name_str):
    name_s, num_s = str(name_str).strip(), str(num_str).strip()
    if re.match(r"^(\d+)([-–_.][A-Za-z가-힣0-9]+|[A-Za-z가-힣])$", num_s):
        return "└ 🔹 세부지표"
    if num_s.isdigit():
        return "📌 주지표"
    if name_s.startswith(("A:", "B:", "C:", "D:", "E:", "B1:", "B2:", "B3:")):
        return "└ 🔹 세부지표"
    if name_s and name_s[0].isdigit():
        return "📌 주지표"
    return "└ 🔹 세부지표"

def compute_kpi_achievement(df, year_num=1):
    target_col, actual_col = f"목푯값_{year_num}차", f"실적값_{year_num}차"
    conso_actual_col = f"컨소_실적값_{year_num}차"
    res_df = df.copy()
    for col in res_df.columns:
        if col not in ["No", "달성률(%)"]:
            res_df[col] = res_df[col].apply(lambda x: "" if (pd.isna(x) or str(x).strip() in ["nan", "None"]) else str(x).strip())
    res_df["지표유형"] = [classify_kpi_type(n, m) for n, m in zip(res_df.get("지표번호", ""), res_df.get("지표명", ""))]

    def get_base_kpi_num(num_str):
        m = re.match(r"^(\d+)", str(num_str).strip())
        return m.group(1) if m else str(num_str).strip()

    res_df["_base_num"] = res_df["지표번호"].apply(get_base_kpi_num)
    for (_, _, _), group_indices in res_df.groupby(["지표구분", "단위과제", "_base_num"]).groups.items():
        sub_indices, main_index = [], None
        for idx in group_indices:
            if res_df.loc[idx, "지표유형"] == "📌 주지표":
                if main_index is None:
                    main_index = idx
            else:
                sub_indices.append(idx)
        if main_index is not None and sub_indices:
            sub_w_sum, conso_w_sum = 0.0, 0.0
            has_sub, has_c_sub = False, False
            for s_idx in sub_indices:
                s_row = res_df.loc[s_idx]
                try:
                    w = float(str(s_row["가중치"]).strip())
                except Exception:
                    w = 1.0
                a_str = str(s_row.get(actual_col, "")).replace(",", "").replace("%", "").strip()
                if a_str and a_str not in ["-", "nan", "None"]:
                    try:
                        sub_w_sum += float(a_str) * w
                        has_sub = True
                    except Exception:
                        pass
                if conso_actual_col in res_df.columns:
                    ca_str = str(s_row.get(conso_actual_col, "")).replace(",", "").replace("%", "").strip()
                    if ca_str and ca_str not in ["-", "nan", "None"]:
                        try:
                            conso_w_sum += float(ca_str) * w
                            has_c_sub = True
                        except Exception:
                            pass
            if has_sub:
                val = round(sub_w_sum, 2)
                res_df.loc[main_index, actual_col] = str(int(val)) if val.is_integer() else str(val)
            if has_c_sub and conso_actual_col in res_df.columns:
                c_val = round(conso_w_sum, 2)
                res_df.loc[main_index, conso_actual_col] = str(int(c_val)) if c_val.is_integer() else str(c_val)

    res_df = res_df.drop(columns=["_base_num"])

    def parse_num(val):
        if pd.isna(val) or val == "" or str(val).strip() in ["-", "미입력", "nan", "None"]:
            return np.nan
        try:
            return float(str(val).replace(",", "").replace("%", "").strip())
        except Exception:
            return np.nan

    targets = res_df[target_col].apply(parse_num) if target_col in res_df.columns else pd.Series(np.nan, index=res_df.index)
    actuals = res_df[actual_col].apply(parse_num) if actual_col in res_df.columns else pd.Series(np.nan, index=res_df.index)

    rates, statuses = [], []
    for t, a in zip(targets, actuals):
        if pd.isna(t) or t == 0 or pd.isna(a):
            rates.append(np.nan)
            statuses.append("⚪ 미입력")
        else:
            r = round((a / t) * 100, 1)
            rates.append(r)
            if r >= 100.0:
                statuses.append("🟢 달성")
            elif r >= 80.0:
                statuses.append("🟡 진행중")
            else:
                statuses.append("🔴 미달")

    res_df["달성률(%)"] = rates
    res_df["달성상태"] = statuses
    return res_df

# ====================================================
# 5. Budget Calculation & Validation Engine
# ====================================================
def apply_budget_history(bd_df, hist_df):
    bd = bd_df.copy()
    if "예산증감액" in bd.columns:
        bd = bd.drop(columns=["예산증감액"])
    if hist_df is None or hist_df.empty:
        bd["예산증감액"] = 0
        return bd
    hist_sum = hist_df.groupby(["사업명", "집행차수", "과제/사업단명", "비목", "보조비목", "보조세목"])["증감액"].sum().reset_index()
    bd = pd.merge(bd, hist_sum, on=["사업명", "집행차수", "과제/사업단명", "비목", "보조비목", "보조세목"], how="outer")
    bd["최초배정액"] = bd["최초배정액"].fillna(0).astype(int)
    bd["이월금"] = bd["이월금"].fillna(0).astype(int)
    bd["예산증감액"] = bd["증감액"].fillna(0).astype(int)
    bd["비고"] = bd["비고"].fillna("")
    return bd.drop(columns=["증감액"])

def apply_budget_history_to_projects(p_df, hist_df):
    p = p_df.copy()
    if "예산증감액" in p.columns:
        p = p.drop(columns=["예산증감액"])
    if hist_df is None or hist_df.empty:
        p["예산증감액"] = 0
    else:
        hist_sum = hist_df.groupby(["사업명", "집행차수", "과제/사업단명"])["증감액"].sum().reset_index()
        p = pd.merge(p, hist_sum, on=["사업명", "집행차수", "과제/사업단명"], how="outer")
        p["최초배정액"] = p["최초배정액"].fillna(0).astype(int)
        p["이월금"] = p["이월금"].fillna(0).astype(int)
        p["예산증감액"] = p["증감액"].fillna(0).astype(int)
        for c in ["과제코드", "책임자", "비고"]:
            if c in p.columns:
                p[c] = p[c].fillna("")
        p = p.drop(columns=["증감액"])

    if "과제코드" in p.columns and not p.empty:
        p["_sort_key"] = p["과제코드"].apply(natural_sort_key)
        p = p.sort_values(by=["사업명", "집행차수", "_sort_key"]).drop(columns=["_sort_key"]).reset_index(drop=True)
    return p

def sync_project_budgets_from_details(p_df, bd_df, default_b_name):
    p_df = p_df.copy()
    if bd_df is None or bd_df.empty:
        return p_df
    bd_clean = clean_budget_details(bd_df, default_b_name)
    if bd_clean.empty:
        return p_df
    cat_sums = bd_clean.groupby(["사업명", "집행차수", "과제/사업단명"])[["최초배정액", "이월금"]].sum().reset_index()
    for _, row in cat_sums.iterrows():
        b_name, y_str, p_name = row["사업명"], row["집행차수"], row["과제/사업단명"]
        p_idx = p_df[(p_df["사업명"] == b_name) & (p_df["집행차수"] == y_str) & (p_df["과제/사업단명"] == p_name)].index
        if not p_idx.empty:
            if row["최초배정액"] > 0:
                p_df.loc[p_idx[0], "최초배정액"] = int(row["최초배정액"])
            if row["이월금"] > 0:
                p_df.loc[p_idx[0], "이월금"] = int(row["이월금"])
        else:
            new_p = {"사업명": b_name, "집행차수": y_str, "과제/사업단명": p_name, "최초배정액": int(row["최초배정액"]), "이월금": int(row["이월금"])}
            p_df = pd.concat([p_df, pd.DataFrame([new_p])], ignore_index=True)

    if "과제코드" in p_df.columns and not p_df.empty:
        p_df["_sort_key"] = p_df["과제코드"].apply(natural_sort_key)
        p_df = p_df.sort_values(by=["사업명", "집행차수", "_sort_key"]).drop(columns=["_sort_key"]).reset_index(drop=True)
    return p_df

def auto_calculate_carryovers(p_df, bd_df, e_df, cur_b, h_df):
    p_df, bd_df = p_df.copy(), bd_df.copy()
    e_b_df = e_df[e_df["사업명"] == cur_b].copy() if not e_df.empty else pd.DataFrame()
    if not e_b_df.empty and "재원구분" not in e_b_df.columns:
        e_b_df["재원구분"] = "당해 배정액"

    bd_calc = apply_budget_history(bd_df, h_df)
    p_calc = apply_budget_history_to_projects(p_df, h_df)

    for y in range(2, 6):
        prev_y_str, curr_y_str = f"{y-1}차년도", f"{y}차년도"

        prev_p = p_calc[(p_calc["사업명"] == cur_b) & (p_calc["집행차수"] == prev_y_str)]
        for _, r in prev_p.iterrows():
            p_name = r["과제/사업단명"]
            p_exp = e_b_df[(e_b_df["과제/사업단명"] == p_name) & (e_b_df["집행차수"] == prev_y_str)] if not e_b_df.empty else pd.DataFrame()
            prev_alloc = safe_int(r.get("최초배정액", 0)) + safe_int(r.get("예산증감액", 0))
            prev_carry = safe_int(r.get("이월금", 0))
            prev_alloc_spent = int(p_exp[p_exp["재원구분"] == "당해 배정액"]["지출액"].sum()) if not p_exp.empty else 0
            prev_carry_spent = int(p_exp[p_exp["재원구분"] == "전년 이월금"]["지출액"].sum()) if not p_exp.empty else 0
            total_carryover = max(0, prev_alloc - prev_alloc_spent) + max(0, prev_carry - prev_carry_spent)

            if total_carryover > 0:
                curr_p_idx = p_df[(p_df["사업명"] == cur_b) & (p_df["집행차수"] == curr_y_str) & (p_df["과제/사업단명"] == p_name)].index
                if not curr_p_idx.empty:
                    p_df.loc[curr_p_idx[0], "이월금"] = total_carryover
                else:
                    new_p = {"사업명": cur_b, "집행차수": curr_y_str, "과제/사업단명": p_name, "과제코드": r.get("과제코드", ""), "책임자": r.get("책임자", ""), "최초배정액": 0, "이월금": total_carryover, "비고": ""}
                    p_df = pd.concat([p_df, pd.DataFrame([new_p])], ignore_index=True)

        prev_bd = bd_calc[(bd_calc["사업명"] == cur_b) & (bd_calc["집행차수"] == prev_y_str)]
        for _, r in prev_bd.iterrows():
            p_name, bimok, bbimok, bsemok = r["과제/사업단명"], r["비목"], r["보조비목"], r["보조세목"]
            cat_exp = e_b_df[(e_b_df["과제/사업단명"] == p_name) & (e_b_df["집행차수"] == prev_y_str) & (e_b_df["비목"] == bimok) & (e_b_df["보조비목"] == bbimok) & (e_b_df["보조세목"] == bsemok)] if not e_b_df.empty else pd.DataFrame()
            prev_alloc = safe_int(r.get("최초배정액", 0)) + safe_int(r.get("예산증감액", 0))
            prev_carry = safe_int(r.get("이월금", 0))
            prev_alloc_spent = int(cat_exp[cat_exp["재원구분"] == "당해 배정액"]["지출액"].sum()) if not cat_exp.empty else 0
            prev_carry_spent = int(cat_exp[cat_exp["재원구분"] == "전년 이월금"]["지출액"].sum()) if not cat_exp.empty else 0
            total_carryover = max(0, prev_alloc - prev_alloc_spent) + max(0, prev_carry - prev_carry_spent)

            if total_carryover > 0:
                curr_bd_idx = bd_df[(bd_df["사업명"] == cur_b) & (bd_df["집행차수"] == curr_y_str) & (bd_df["과제/사업단명"] == p_name) & (bd_df["비목"] == bimok) & (bd_df["보조비목"] == bbimok) & (bd_df["보조세목"] == bsemok)].index
                if not curr_bd_idx.empty:
                    bd_df.loc[curr_bd_idx[0], "이월금"] = total_carryover
                else:
                    new_bd = {"사업명": cur_b, "집행차수": curr_y_str, "과제/사업단명": p_name, "비목": bimok, "보조비목": bbimok, "보조세목": bsemok, "최초배정액": 0, "이월금": total_carryover, "비고": ""}
                    bd_df = pd.concat([bd_df, pd.DataFrame([new_bd])], ignore_index=True)

    if "과제코드" in p_df.columns and not p_df.empty:
        p_df["_sort_key"] = p_df["과제코드"].apply(natural_sort_key)
        p_df = p_df.sort_values(by=["사업명", "집행차수", "_sort_key"]).drop(columns=["_sort_key"]).reset_index(drop=True)
    return p_df, bd_df

def check_single_expense_budget_limit(b_name, proj_name, fund_source, amount, current_exp_df, current_p_df, current_bd_df, active_year, bimok=None, bojo_bimok=None, bojo_semok=None):
    if amount <= 0:
        return False, "🚫 지출 금액은 0원보다 큰 값을 입력해 주세요."
    y_str = f"{active_year}차년도"
    p_match = current_p_df[(current_p_df["사업명"] == b_name) & (current_p_df["과제/사업단명"] == proj_name) & (current_p_df["집행차수"] == y_str)]
    if p_match.empty:
        return False, "해당 차년도의 과제를 찾을 수 없습니다."

    p_alloc = safe_int(p_match.iloc[0].get("최초배정액", 0)) + safe_int(p_match.iloc[0].get("예산증감액", 0))
    p_carry = safe_int(p_match.iloc[0].get("이월금", 0))
    p_budget = p_carry if fund_source == "전년 이월금" else p_alloc

    p_exp = current_exp_df[(current_exp_df["사업명"] == b_name) & (current_exp_df["과제/사업단명"] == proj_name) & (current_exp_df["집행차수"] == y_str) & (current_exp_df["재원구분"] == fund_source)]
    p_spent = int(p_exp["지출액"].sum()) if not p_exp.empty else 0
    p_balance = p_budget - p_spent
    fund_label = "전년 이월금" if fund_source == "전년 이월금" else "당해 최종배정액"

    if amount > p_balance:
        return False, f"🚫 [과제 {fund_label} 초과] 지출액({won(amount)})이 과제의 {y_str} {fund_label} 잔액({won(p_balance)})을 초과합니다."

    if bimok and bojo_bimok and bojo_semok and not current_bd_df.empty:
        proj_bd_all = current_bd_df[(current_bd_df["사업명"] == b_name) & (current_bd_df["과제/사업단명"] == proj_name) & (current_bd_df["집행차수"] == y_str)]
        if not proj_bd_all.empty:
            cat_match = proj_bd_all[(proj_bd_all["비목"] == bimok) & (proj_bd_all["보조비목"] == bojo_bimok) & (proj_bd_all["보조세목"] == bojo_semok)]
            if not cat_match.empty:
                c_alloc = safe_int(cat_match.iloc[0].get("최초배정액", 0)) + safe_int(cat_match.iloc[0].get("예산증감액", 0))
                c_carry = safe_int(cat_match.iloc[0].get("이월금", 0))
            else:
                c_alloc, c_carry = 0, 0

            c_budget = c_carry if fund_source == "전년 이월금" else c_alloc
            cat_exp = p_exp[(p_exp["비목"] == bimok) & (p_exp["보조비목"] == bojo_bimok) & (p_exp["보조세목"] == bojo_semok)] if not p_exp.empty else pd.DataFrame()
            c_spent = int(cat_exp["지출액"].sum()) if not cat_exp.empty else 0
            c_balance = c_budget - c_spent
            if amount > c_balance:
                return False, f"🚫 [세목 {fund_label} 초과] [{bimok} > {bojo_semok}]의 {y_str} {fund_label} 잔액({won(c_balance)})이 부족합니다. (예산: {won(c_budget)}, 기지출: {won(c_spent)})"
    return True, ""

def validate_all_expenses_against_budgets(cand_expenses_df, current_p_df, current_bd_df):
    errors = []
    if cand_expenses_df is None or cand_expenses_df.empty:
        return True, []
    cand_df = cand_expenses_df.copy()
    cand_df["지출액"] = pd.to_numeric(cand_df["지출액"], errors="coerce").fillna(0).astype(int)

    proj_spent = cand_df.groupby(["사업명", "과제/사업단명", "집행차수", "재원구분"])["지출액"].sum().reset_index()
    for _, row in proj_spent.iterrows():
        b_name, p_name, y_str, f_src, t_spent = row["사업명"], row["과제/사업단명"], row["집행차수"], row["재원구분"], row["지출액"]
        p_match = current_p_df[(current_p_df["사업명"] == b_name) & (current_p_df["과제/사업단명"] == p_name) & (current_p_df["집행차수"] == y_str)]
        if not p_match.empty:
            p_alloc = safe_int(p_match.iloc[0].get("최초배정액", 0)) + safe_int(p_match.iloc[0].get("예산증감액", 0))
            p_budget = safe_int(p_match.iloc[0].get("이월금", 0)) if f_src == "전년 이월금" else p_alloc
            if t_spent > p_budget:
                errors.append(f"• [{b_name}] {p_name} ({y_str} / {f_src}): 가용 {won(p_budget)} < 지출 {won(t_spent)} ({won(t_spent - p_budget)} 초과)")

    if not current_bd_df.empty:
        cat_spent = cand_df.groupby(["사업명", "과제/사업단명", "집행차수", "재원구분", "비목", "보조비목", "보조세목"])["지출액"].sum().reset_index()
        for _, row in cat_spent.iterrows():
            b_name, p_name, y_str, f_src = row["사업명"], row["과제/사업단명"], row["집행차수"], row["재원구분"]
            bimok_n, bb_name, bs_name, c_spent = row["비목"], row["보조비목"], row["보조세목"], row["지출액"]
            proj_bd_all = current_bd_df[(current_bd_df["사업명"] == b_name) & (current_bd_df["과제/사업단명"] == p_name) & (current_bd_df["집행차수"] == y_str)]
            if not proj_bd_all.empty:
                bd_match = proj_bd_all[(proj_bd_all["비목"] == bimok_n) & (proj_bd_all["보조비목"] == bb_name) & (proj_bd_all["보조세목"] == bs_name)]
                c_alloc = (safe_int(bd_match.iloc[0].get("최초배정액", 0)) + safe_int(bd_match.iloc[0].get("예산증감액", 0))) if not bd_match.empty else 0
                c_carry = safe_int(bd_match.iloc[0].get("이월금", 0)) if not bd_match.empty else 0
                c_budget = c_carry if f_src == "전년 이월금" else c_alloc
                if c_spent > c_budget:
                    errors.append(f"• [{b_name}] {p_name} ({y_str} / {f_src}) [{bimok_n} > {bs_name}]: 세목 가용 {won(c_budget)} < 지출 {won(c_spent)} ({won(c_spent - c_budget)} 초과)")
    return (False, errors) if errors else (True, [])

# --- GitHub Sync Engine ---
def push_file_to_github_api(token, repo, path, content_str, commit_message="Auto-sync budget data"):
    if not token or not repo:
        return False, "GitHub Token or Repo name is empty."
    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json", "User-Agent": "Streamlit-Budget-App"}
    sha = None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers, method="GET")) as response:
            if response.status == 200:
                sha = json.loads(response.read().decode("utf-8")).get("sha")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return False, f"HTTP Error {e.code}: {e.reason}"
    except Exception as e:
        return False, str(e)
    content_b64 = base64.b64encode(content_str.encode("utf-8-sig")).decode("utf-8")
    payload = {"message": commit_message, "content": content_b64}
    if sha:
        payload["sha"] = sha
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="PUT")) as response:
            if response.status in [200, 201]:
                return True, "Successfully committed to GitHub!"
            return False, f"Unexpected status: {response.status}"
    except Exception as e:
        return False, str(e)

def _csv_for_sync(fname, key):
    """GitHub 에는 화면 속 데이터가 아니라 '저장된 파일'(여러 사용자의 저장분이 합쳐진 것)을 올립니다."""
    try:
        if os.path.exists(fname):
            with open(fname, "r", encoding="utf-8-sig") as fh:
                return fh.read()
    except Exception:
        pass
    return st.session_state[key].to_csv(index=False, encoding="utf-8-sig")


def sync_all_to_github():
    try:
        gh_token = st.secrets.get("GITHUB_TOKEN") or st.secrets.get("github", {}).get("TOKEN")
        gh_repo = st.secrets.get("GITHUB_REPO") or st.secrets.get("github", {}).get("REPO")
    except Exception:
        return False, "❌ .streamlit/secrets.toml 파일이 없거나 올바르게 설정되지 않았습니다."
    if not gh_token or not gh_repo:
        return False, "깃허브 토큰 또는 저장소 이름이 설정되지 않았습니다."
    files_to_sync = {
        "businesses.csv": _csv_for_sync("businesses.csv", "businesses"),
        "budget_projects.csv": _csv_for_sync("budget_projects.csv", "budget_projects"),
        "categories.csv": _csv_for_sync("categories.csv", "categories"),
        "expenses.csv": _csv_for_sync("expenses.csv", "expenses"),
        "budget_details.csv": _csv_for_sync("budget_details.csv", "budget_details"),
        "kpis.csv": _csv_for_sync("kpis.csv", "kpis"),
        "kpi_details.csv": _csv_for_sync("kpi_details.csv", "kpi_details"),
        "budget_history.csv": _csv_for_sync("budget_history.csv", "budget_history")
    }
    failed_files = []
    for filename, csv_str in files_to_sync.items():
        ok, msg = push_file_to_github_api(gh_token, gh_repo, filename, csv_str, commit_message=f"Auto-update {filename} [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]")
        if not ok:
            failed_files.append(f"{filename}: {msg}")
    if failed_files:
        return False, "\n".join(failed_files)
    return True, "모든 CSV 데이터가 깃허브 저장소로 성공적으로 동기화되었습니다!"

# ====================================================
# 6. Data Loader & State Initialization
# ====================================================
def load_data():
    b_df = clean_businesses(pd.read_csv("businesses.csv") if os.path.exists("businesses.csv") else pd.DataFrame())
    default_b_name = b_df.iloc[0]["사업명"]
    p_clean = clean_budget_projects(pd.read_csv("budget_projects.csv") if os.path.exists("budget_projects.csv") else pd.DataFrame(), default_b_name)
    c_clean = clean_categories(pd.read_csv("categories.csv") if os.path.exists("categories.csv") else pd.DataFrame())
    e_clean = clean_expenses(pd.read_csv("expenses.csv") if os.path.exists("expenses.csv") else pd.DataFrame(), default_b_name)
    bd_clean = clean_budget_details(pd.read_csv("budget_details.csv") if os.path.exists("budget_details.csv") else pd.DataFrame(), default_b_name)
    k_clean = clean_kpis(pd.read_csv("kpis.csv") if os.path.exists("kpis.csv") else pd.DataFrame())
    kd_clean = clean_kpi_details(pd.read_csv("kpi_details.csv") if os.path.exists("kpi_details.csv") else pd.DataFrame(), default_b_name)
    h_clean = clean_budget_history(pd.read_csv("budget_history.csv") if os.path.exists("budget_history.csv") else pd.DataFrame(), default_b_name)
    p_synced = sync_project_budgets_from_details(p_clean, bd_clean, default_b_name)
    return b_df, p_synced, c_clean, e_clean, bd_clean, k_clean, kd_clean, h_clean

# ---- 로그인 확인 (로그인 전에는 데이터를 읽지 않습니다) ----
if auth_tools is None:
    st.error("⚠️ 같은 폴더에 `auth_tools.py` 파일이 없습니다. 파일을 넣은 뒤 새로고침해 주세요.")
    st.stop()
auth_tools.require_login()

if "businesses" not in st.session_state or "budget_projects" not in st.session_state:
    b, p, c, e, bd, k, kd, h = load_data()
    st.session_state["businesses"] = b
    st.session_state["budget_projects"] = p
    st.session_state["categories"] = c
    st.session_state["expenses"] = e
    st.session_state["budget_details"] = bd
    st.session_state["kpis"] = k
    st.session_state["kpi_details"] = kd
    st.session_state["budget_history"] = h
    auth_tools.scope_session_data(st.session_state)   # 담당자는 배정된 사업 데이터만 남김

def get_default_b_name():
    b_df = st.session_state.get("businesses", pd.DataFrame())
    if not b_df.empty and "사업명" in b_df.columns:
        return b_df.iloc[0]["사업명"]
    return "앵커 사업단 (광주형 미래라이프)"

# 기존 세션에 변경회차 컬럼이 없을 경우 자동 보완
if "budget_history" in st.session_state and not st.session_state["budget_history"].empty and "변경회차" not in st.session_state["budget_history"].columns:
    st.session_state["budget_history"] = clean_budget_history(st.session_state["budget_history"], get_default_b_name())

NAV_OPTIONS = [
    "🏠 홈 · 한눈에 보기",
    "📊 통합 대시보드",
    "💼 과제별 예산·지출 워크스페이스",
    "📝 전체 지출 장부 & 등록",
    "💰 과제 및 예산 총괄 관리",
    "📑 보고용 집행 요약 리포트",
    "🧾 정산 점검 · 마감",
    "🏢 전체 사업 정산 현황",
    "🎯 성과지표 관리",
    "⚙️ 기준표 · 백업/복원",
    "👥 사용자 · 권한 관리",
]
NAV_OPTIONS = auth_tools.filter_menus(NAV_OPTIONS)   # 담당자에게는 관리자 전용 메뉴를 숨김

if "selected_business" not in st.session_state:
    st.session_state["selected_business"] = get_default_b_name()
st.session_state["selected_business"] = normalize_anchor_text(st.session_state["selected_business"])

if "menu_selection" not in st.session_state or st.session_state["menu_selection"] not in NAV_OPTIONS:
    st.session_state["menu_selection"] = NAV_OPTIONS[0]

cur_b = st.session_state["selected_business"]
if "selected_project_nav" not in st.session_state:
    p_df = st.session_state["budget_projects"]
    p_names = p_df[p_df["사업명"] == cur_b]["과제/사업단명"].tolist() if (not p_df.empty and "사업명" in p_df.columns) else []
    st.session_state["selected_project_nav"] = p_names[0] if p_names else "선택 가능 과제 없음"

if "auto_github_sync" not in st.session_state:
    st.session_state["auto_github_sync"] = False
if "last_saved" not in st.session_state:
    st.session_state["last_saved"] = "-"
if "last_github_sync" not in st.session_state:
    st.session_state["last_github_sync"] = "-"

def _save_and_sync_all_impl(toast_msg="💾 저장이 완료되었습니다."):
    def_b = get_default_b_name()
    st.session_state["businesses"] = clean_businesses(st.session_state["businesses"])
    st.session_state["budget_projects"] = clean_budget_projects(st.session_state["budget_projects"], def_b)
    st.session_state["categories"] = clean_categories(st.session_state["categories"])
    st.session_state["expenses"] = clean_expenses(st.session_state["expenses"], def_b)
    st.session_state["budget_details"] = clean_budget_details(st.session_state["budget_details"], def_b)
    st.session_state["kpis"] = clean_kpis(st.session_state["kpis"])
    st.session_state["kpi_details"] = clean_kpi_details(st.session_state["kpi_details"], def_b)
    st.session_state["budget_history"] = clean_budget_history(st.session_state["budget_history"], def_b)
    st.session_state["budget_projects"] = sync_project_budgets_from_details(st.session_state["budget_projects"], st.session_state["budget_details"], def_b)

    try:
        for fname, key in [
            ("businesses.csv", "businesses"), ("budget_projects.csv", "budget_projects"),
            ("categories.csv", "categories"), ("expenses.csv", "expenses"),
            ("budget_details.csv", "budget_details"), ("kpis.csv", "kpis"),
            ("kpi_details.csv", "kpi_details"), ("budget_history.csv", "budget_history")
        ]:
            st.session_state[key].to_csv(fname, index=False, encoding="utf-8-sig")
        st.session_state["last_saved"] = datetime.now().strftime("%m/%d %H:%M:%S")
    except Exception:
        pass
    if st.session_state.get("auto_github_sync", False):
        try:
            ok, _ = sync_all_to_github()
            if ok:
                st.session_state["last_github_sync"] = datetime.now().strftime("%m/%d %H:%M:%S")
        except Exception:
            pass
    try:
        st.toast(toast_msg, icon="✅")
    except Exception:
        pass

def save_and_sync_all(toast_msg="💾 저장이 완료되었습니다."):
    """저장 직전에 다른 사용자의 저장 내용을 합치고, 저장 뒤에는 내 화면 범위로 되돌립니다."""
    auth_tools.begin_save(st.session_state, toast_msg)
    try:
        _save_and_sync_all_impl(toast_msg)
    finally:
        auth_tools.end_save(st.session_state)


# ====================================================
# 7. Sidebar (Slim CNU Deep Green Navigation)
# ====================================================
with st.sidebar:
    st.markdown(LOGO_HTML, unsafe_allow_html=True)
    st.divider()
    auth_tools.render_account_box()

    selected_year_str = st.selectbox("📅 관리 차수 (1~5차년도)", ["1차년도", "2차년도", "3차년도", "4차년도", "5차년도"], index=0, key="global_year_select")
    active_year = int(selected_year_str.replace("차년도", ""))
    st.caption(f"🗓️ {YEAR_PERIODS.get(active_year, '')}")

    b_df_sidebar = st.session_state["businesses"].copy()
    if not b_df_sidebar.empty:
        b_df_sidebar["_sort_key"] = b_df_sidebar["사업코드"].fillna("").astype(str).apply(natural_sort_key)
        b_df_sidebar = b_df_sidebar.sort_values(by=["_sort_key", "사업명"]).drop(columns=["_sort_key"]).reset_index(drop=True)
        b_list = b_df_sidebar["사업명"].tolist()
        code_map = dict(zip(b_df_sidebar["사업명"], b_df_sidebar["사업코드"].fillna("").astype(str).str.strip()))
    else:
        b_list = [get_default_b_name()]
        code_map = {}

    cur_b_idx = b_list.index(cur_b) if cur_b in b_list else 0
    selected_b = st.selectbox(
        "🏢 관리 사업 선택",
        b_list,
        index=cur_b_idx,
        format_func=lambda name: f"[{code_map[name]}] {name}" if code_map.get(name) else name,
        key="sidebar_business_selectbox"
    )
    st.session_state["selected_business"] = selected_b
    cur_b = selected_b

    st.divider()

    current_idx = NAV_OPTIONS.index(st.session_state["menu_selection"]) if st.session_state["menu_selection"] in NAV_OPTIONS else 0
    menu = st.radio("📌 메뉴 이동", NAV_OPTIONS, index=current_idx, key="menu_radio_input")
    st.session_state["menu_selection"] = menu

    st.divider()

    cur_p_df = apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"])
    cur_e_df = st.session_state["expenses"]
    b_p_df = cur_p_df[(cur_p_df["사업명"] == cur_b) & (cur_p_df["집행차수"] == selected_year_str)].copy() if not cur_p_df.empty else pd.DataFrame()
    b_e_df = cur_e_df[(cur_e_df["사업명"] == cur_b) & (cur_e_df["집행차수"] == selected_year_str)].copy() if not cur_e_df.empty else pd.DataFrame()
    if not b_e_df.empty and "재원구분" not in b_e_df.columns:
        b_e_df["재원구분"] = "당해 배정액"

    t_init = int(b_p_df["최초배정액"].sum()) if not b_p_df.empty else 0
    t_adj = int(b_p_df["예산증감액"].sum()) if not b_p_df.empty else 0
    t_carry = int(b_p_df["이월금"].sum()) if not b_p_df.empty else 0
    t_alloc_spent = int(b_e_df[b_e_df["재원구분"] == "당해 배정액"]["지출액"].sum()) if not b_e_df.empty else 0
    t_carry_spent = int(b_e_df[b_e_df["재원구분"] == "전년 이월금"]["지출액"].sum()) if not b_e_df.empty else 0

    st.markdown(render_sidebar_compact_summary(selected_year_str, t_init, t_adj, t_carry, t_alloc_spent, t_carry_spent), unsafe_allow_html=True)
    st.write("")

    with st.expander("⚙️ 사업 추가·수정 및 연도 복사", expanded=False):
        sb_t1, sb_t2 = st.tabs(["🏢 사업 관리", "🔄 연도 복사"])
        with sb_t1:
            if auth_tools.is_admin():
                b_sub1, b_sub2, b_sub3 = st.tabs(["➕추가", "✏️수정", "🗑️삭제"])
                with b_sub1:
                    with st.form("form_add_business", clear_on_submit=True):
                        nb_code = st.text_input("사업 코드 (예: 4-1)")
                        nb_name = st.text_input("사업명")
                        nb_leader = st.text_input("총괄 책임자")
                        nb_period = st.text_input("사업 기간", value="2025. 6. ~ 2030. 2.")
                        nb_note = st.text_input("비고")
                        if st.form_submit_button("사업 등록", use_container_width=True):
                            if not nb_name:
                                st.error("사업명을 입력해 주세요.")
                            else:
                                new_b_row = {"사업코드": nb_code, "사업명": nb_name, "총괄책임자": nb_leader, "사업기간": nb_period, "비고": nb_note}
                                st.session_state["businesses"] = pd.concat([st.session_state["businesses"], pd.DataFrame([new_b_row])], ignore_index=True)
                                st.session_state["selected_business"] = nb_name
                                save_and_sync_all(f"✅ '{nb_name}' 사업이 등록되었습니다!")
                                st.rerun()
                with b_sub2:
                    b_info_match = b_df_sidebar[b_df_sidebar["사업명"] == selected_b]
                    if not b_info_match.empty:
                        cur_b_row = b_info_match.iloc[0]
                        with st.form("form_edit_business"):
                            eb_code = st.text_input("사업 코드", value=str(cur_b_row.get("사업코드", "")))
                            eb_name = st.text_input("사업명", value=selected_b)
                            eb_leader = st.text_input("총괄 책임자", value=str(cur_b_row.get("총괄책임자", "")))
                            eb_period = st.text_input("사업 기간", value=str(cur_b_row.get("사업기간", "")))
                            eb_note = st.text_input("비고", value=str(cur_b_row.get("비고", "")))
                            if st.form_submit_button("수정 저장", use_container_width=True):
                                main_b = st.session_state["businesses"].copy()
                                b_idx = main_b[main_b["사업명"] == selected_b].index
                                if not b_idx.empty:
                                    main_b.loc[b_idx[0], ["사업코드", "사업명", "총괄책임자", "사업기간", "비고"]] = [eb_code, eb_name, eb_leader, eb_period, eb_note]
                                    if eb_name != selected_b:
                                        for state_key in ["budget_projects", "expenses", "budget_details", "budget_history", "kpi_details"]:
                                            df_k = st.session_state[state_key].copy()
                                            if not df_k.empty and "사업명" in df_k.columns:
                                                df_k.loc[df_k["사업명"] == selected_b, "사업명"] = eb_name
                                                st.session_state[state_key] = df_k
                                        st.session_state["selected_business"] = eb_name
                                        auth_tools.on_business_renamed(selected_b, eb_name)
                                    st.session_state["businesses"] = main_b
                                    save_and_sync_all("✅ 사업 정보가 수정되었습니다!")
                                    st.rerun()
                with b_sub3:
                    del_child_data = st.checkbox("하위 과제/예산/지출 함께 삭제", value=True)
                    del_confirm_b = st.checkbox("삭제 확인 (필수)", key="chk_del_business_confirm")
                    if st.button("🔴 선택 사업 삭제", disabled=not del_confirm_b, use_container_width=True):
                        st.session_state["businesses"] = st.session_state["businesses"][st.session_state["businesses"]["사업명"] != selected_b]
                        if del_child_data:
                            for state_key in ["budget_projects", "expenses", "budget_details", "budget_history", "kpi_details"]:
                                df_k = st.session_state[state_key]
                                if not df_k.empty and "사업명" in df_k.columns:
                                    st.session_state[state_key] = df_k[df_k["사업명"] != selected_b]
                        st.session_state["selected_business"] = get_default_b_name()
                        save_and_sync_all(f"🗑️ '{selected_b}' 사업이 삭제되었습니다.")
                        st.rerun()
            else:
                st.info("사업 추가·수정·삭제는 관리자만 할 수 있습니다.")

        with sb_t2:
            if active_year < 5:
                st.caption(f"{active_year}차년도 과제/세목/KPI 목표를 {active_year+1}차년도로 안전 복사합니다.")
                copy_confirm = st.checkbox("복사 안내 확인", key="chk_copy_data")
                if st.button(f"🚀 {active_year+1}차로 복사", disabled=not copy_confirm, use_container_width=True):
                    bp = st.session_state["budget_projects"].copy()
                    bp_cur = bp[(bp["사업명"] == cur_b) & (bp["집행차수"] == f"{active_year}차년도")]
                    bp_nxt = bp[(bp["사업명"] == cur_b) & (bp["집행차수"] == f"{active_year+1}차년도")]
                    existing_p = bp_nxt["과제/사업단명"].tolist()
                    new_bp = []
                    for _, r in bp_cur.iterrows():
                        if r["과제/사업단명"] not in existing_p:
                            nr = r.to_dict()
                            nr.update({"집행차수": f"{active_year+1}차년도", "예산증감액": 0, "이월금": 0})
                            new_bp.append(nr)
                    if new_bp:
                        st.session_state["budget_projects"] = pd.concat([bp, pd.DataFrame(new_bp)], ignore_index=True)

                    bd = st.session_state["budget_details"].copy()
                    bd_cur = bd[(bd["사업명"] == cur_b) & (bd["집행차수"] == f"{active_year}차년도")]
                    bd_nxt = bd[(bd["사업명"] == cur_b) & (bd["집행차수"] == f"{active_year+1}차년도")]
                    new_bd = []
                    for _, r in bd_cur.iterrows():
                        match = bd_nxt[(bd_nxt["과제/사업단명"] == r["과제/사업단명"]) & (bd_nxt["비목"] == r["비목"]) & (bd_nxt["보조비목"] == r["보조비목"]) & (bd_nxt["보조세목"] == r["보조세목"])]
                        if match.empty:
                            nr = r.to_dict()
                            nr.update({"집행차수": f"{active_year+1}차년도", "예산증감액": 0, "이월금": 0})
                            new_bd.append(nr)
                    if new_bd:
                        st.session_state["budget_details"] = pd.concat([bd, pd.DataFrame(new_bd)], ignore_index=True)

                    kpis = st.session_state["kpis"].copy()
                    if not kpis.empty and f"목푯값_{active_year}차" in kpis.columns:
                        kpis[f"목푯값_{active_year+1}차"] = np.where((kpis[f"목푯값_{active_year+1}차"] == "") | kpis[f"목푯값_{active_year+1}차"].isna(), kpis[f"목푯값_{active_year}차"], kpis[f"목푯값_{active_year+1}차"])
                        st.session_state["kpis"] = kpis
                    save_and_sync_all(f"✅ {active_year}차년도 데이터가 {active_year+1}차년도로 복사되었습니다!")
                    st.rerun()
            else:
                st.info("최종 차수(5차년도)입니다.")

    with st.expander("☁️ 저장 & GitHub 동기화", expanded=False):
        if auth_tools.is_admin():
            st.toggle("저장 시 GitHub 자동 동기화", key="auto_github_sync")
            if st.button("🔄 지금 GitHub 수동 동기화", use_container_width=True):
                with st.spinner("GitHub 동기화 중..."):
                    ok, msg = sync_all_to_github()
                if ok:
                    st.session_state["last_github_sync"] = datetime.now().strftime("%m/%d %H:%M:%S")
                    st.success(msg)
                else:
                    st.error(msg)
        st.caption(f"💾 로컬 저장: {st.session_state['last_saved']}")
        st.caption(f"☁️ GitHub: {st.session_state['last_github_sync']}")

# ====================================================
# Main Header Banner
# ====================================================
st.markdown(f"""
<div class="header-banner">
    <span class="hb-badge">🏛️ 전남대학교 앵커사업단</span>
    <span class="hb-badge">🏢 {cur_b}</span>
    <span class="hb-badge">📅 {selected_year_str} ({YEAR_PERIODS.get(active_year, '')})</span>
    <div class="hb-title">🌿 공모과제 예산 · 지출 · 성과 통합관리 시스템</div>
    <div class="hb-sub">세목별 당해·이월 잔액 실시간 연동 | 회차별(1~15차) 예산 변경 현황판 | 산단·e나라도움 엑셀 일괄 업로드 | 보고용 리포트</div>
</div>
""", unsafe_allow_html=True)

# 공통 선택 옵션 준비
c_master = st.session_state.get("categories", pd.DataFrame())
all_bojo_bimoks = c_master["보조비목"].dropna().unique().tolist() if not c_master.empty and "보조비목" in c_master.columns else ["일반수용비"]
all_bojo_semoks = c_master["보조세목"].dropna().unique().tolist() if not c_master.empty and "보조세목" in c_master.columns else ["일반수용비(3)"]

# ----------------------------------------------------
# PAGE 1: 📊 통합 대시보드
# ----------------------------------------------------
if st.session_state["menu_selection"] == "📊 통합 대시보드":
    st.markdown(f'<div class="sec-title">📊 [{cur_b}] {selected_year_str} 예산 · 집행 통합 대시보드</div>', unsafe_allow_html=True)
    st.markdown(render_separated_budget_status(t_init, t_adj, t_carry, t_alloc_spent, t_carry_spent), unsafe_allow_html=True)

    if not b_e_df.empty:
        pending_df = b_e_df[b_e_df["지급상태"].isin(["결재대기", "보완요청"])]
        if not pending_df.empty:
            p_wait = len(pending_df[pending_df["지급상태"] == "결재대기"])
            p_fix = len(pending_df[pending_df["지급상태"] == "보완요청"])
            p_amt = int(pending_df["지출액"].sum())
            st.markdown(
                f'<div class="pending-alert">'
                f'<div>⚠️ <b>확인 필요 지출 건:</b> 결재대기 <b>{p_wait}건</b> · 보완요청 <b>{p_fix}건</b> (합계 <b>{won(p_amt)}</b>)</div>'
                f'<div style="font-size:12px;">[📝 전체 지출 장부 & 등록] 메뉴에서 지급상태를 바로 필터링·수정할 수 있습니다.</div>'
                f'</div>',
                unsafe_allow_html=True
            )

    exp_by_proj = b_e_df.groupby("과제/사업단명")["지출액"].sum().reset_index() if not b_e_df.empty else pd.DataFrame(columns=["과제/사업단명", "지출액"])
    dash_df = pd.merge(b_p_df, exp_by_proj, on="과제/사업단명", how="left").fillna({"지출액": 0})
    for c in ["최초배정액", "예산증감액", "이월금", "지출액"]:
        if c not in dash_df.columns:
            dash_df[c] = 0
        dash_df[c] = pd.to_numeric(dash_df[c], errors="coerce").fillna(0).astype(int)

    dash_df["최종배정액"] = dash_df["최초배정액"] + dash_df["예산증감액"]
    dash_df["총가용예산"] = dash_df["최종배정액"] + dash_df["이월금"]
    dash_df["잔액"] = dash_df["총가용예산"] - dash_df["지출액"]
    dash_df["집행률(%)"] = np.where(dash_df["총가용예산"] > 0, (dash_df["지출액"] / dash_df["총가용예산"] * 100).round(1), 0.0)
    dash_df["상태"] = dash_df["집행률(%)"].apply(lambda r: "🔴 초과집행" if r > 100 else ("🟡 집행임박" if r >= 85 else "🟢 정상"))

    if not dash_df.empty and "과제코드" in dash_df.columns:
        dash_df["_sort_key"] = dash_df["과제코드"].apply(natural_sort_key)
        dash_df = dash_df.sort_values(by="_sort_key").drop(columns=["_sort_key"]).reset_index(drop=True)

    col_l, col_r = st.columns([1.2, 0.8])
    with col_l:
        st.markdown(f"#### 🏢 세부 과제별 {selected_year_str} 집행 현황")
        st.dataframe(
            safe_get_columns(dash_df, ["과제코드", "과제/사업단명", "책임자", "최종배정액", "이월금", "총가용예산", "지출액", "잔액", "집행률(%)", "상태"]),
            use_container_width=True, hide_index=True,
            column_config={
                "최종배정액": st.column_config.NumberColumn("최종배정", format="₩%,d"),
                "이월금": st.column_config.NumberColumn("이월금", format="₩%,d"),
                "총가용예산": st.column_config.NumberColumn("총 가용예산", format="₩%,d"),
                "지출액": st.column_config.NumberColumn("지출액", format="₩%,d"),
                "잔액": st.column_config.NumberColumn("잔액", format="₩%,d"),
                "집행률(%)": st.column_config.ProgressColumn("집행률", format="%.1f%%", min_value=0, max_value=100)
            }
        )

        p_list_dash = dash_df["과제/사업단명"].tolist() if not dash_df.empty else []
        if p_list_dash:
            c_sel, c_go = st.columns([2.6, 1])
            with c_sel:
                jump_p_name = st.selectbox("바로 관리할 과제 선택", options=p_list_dash, key="dash_jump_selectbox", label_visibility="collapsed")
            with c_go:
                if st.button("💼 워크스페이스 이동", use_container_width=True):
                    st.session_state["selected_project_nav"] = jump_p_name
                    st.session_state["menu_selection"] = "💼 과제별 예산·지출 워크스페이스"
                    st.rerun()

    with col_r:
        chart_t1, chart_t2 = st.tabs(["📊 과제별 예산 vs 지출", "📅 월별 집행 추이"])
        with chart_t1:
            if not dash_df.empty:
                fig = px.bar(
                    dash_df, y="과제코드", x=["총가용예산", "지출액"], barmode="group", orientation="h",
                    labels={"value": "금액(원)", "variable": "구분", "과제코드": "과제코드"},
                    color_discrete_map={"총가용예산": CNU_DARK, "지출액": "#10B981"}
                )
                fig.update_traces(hovertemplate="%{y}<br>₩%{x:,.0f}<extra></extra>")
                st.plotly_chart(style_fig(fig, h=370), use_container_width=True)
            else:
                st.info("등록된 과제가 없습니다.")
        with chart_t2:
            if not b_e_df.empty:
                m_df = b_e_df.copy()
                m_df["년월"] = pd.to_datetime(m_df["지출일자"], errors="coerce").dt.strftime("%Y-%m")
                m_df = m_df.dropna(subset=["년월"])
                if not m_df.empty:
                    m_agg = m_df.groupby("년월")["지출액"].sum().reset_index().sort_values("년월")
                    m_agg["누적지출"] = m_agg["지출액"].cumsum()
                    fig_m = go.Figure()
                    fig_m.add_trace(go.Bar(x=m_agg["년월"], y=m_agg["지출액"], name="월별 지출", marker_color=CNU_PRIMARY, hovertemplate="%{x}<br>월 지출: ₩%{y:,.0f}<extra></extra>"))
                    fig_m.add_trace(go.Scatter(x=m_agg["년월"], y=m_agg["누적지출"], name="누적 지출", mode="lines+markers", line=dict(color=CNU_GOLD, width=2.5), hovertemplate="%{x}<br>누적: ₩%{y:,.0f}<extra></extra>"))
                    st.plotly_chart(style_fig(fig_m, h=370), use_container_width=True)
                else:
                    st.info("유효한 날짜의 지출 내역이 없습니다.")
            else:
                st.info("지출 데이터가 없습니다.")

    st.divider()
    st.markdown(f"#### 🏷️ [{cur_b}] 비목 · 보조세목별 {selected_year_str} 통합 집행 현황")

    bd_b_df = apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
    bd_b_df = bd_b_df[(bd_b_df["사업명"] == cur_b) & (bd_b_df["집행차수"] == selected_year_str)].copy() if not bd_b_df.empty else pd.DataFrame()

    if not bd_b_df.empty:
        bd_b_df["세목_가용예산"] = bd_b_df["최초배정액"].fillna(0).astype(int) + bd_b_df["예산증감액"].fillna(0).astype(int) + bd_b_df["이월금"].fillna(0).astype(int)
        global_bd_sum = bd_b_df.groupby(["비목", "보조비목", "보조세목"])["세목_가용예산"].sum().reset_index()
    else:
        global_bd_sum = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "세목_가용예산"])

    global_exp_sum = b_e_df.groupby(["비목", "보조비목", "보조세목"])["지출액"].sum().reset_index() if not b_e_df.empty else pd.DataFrame(columns=["비목", "보조비목", "보조세목", "지출액"])
    global_cat_merged = pd.merge(global_bd_sum, global_exp_sum, on=["비목", "보조비목", "보조세목"], how="outer").fillna({"세목_가용예산": 0, "지출액": 0})
    global_cat_merged["세목_가용예산"] = pd.to_numeric(global_cat_merged["세목_가용예산"], errors="coerce").fillna(0).astype(int)
    global_cat_merged["지출액"] = pd.to_numeric(global_cat_merged["지출액"], errors="coerce").fillna(0).astype(int)
    global_cat_merged["잔액"] = global_cat_merged["세목_가용예산"] - global_cat_merged["지출액"]
    global_cat_merged["집행률(%)"] = np.where(global_cat_merged["세목_가용예산"] > 0, (global_cat_merged["지출액"] / global_cat_merged["세목_가용예산"] * 100).round(1), 0.0)
    global_cat_merged = sort_by_master_categories(global_cat_merged, c_master)

    col_cat_t, col_cat_c = st.columns([1.15, 0.85])
    with col_cat_t:
        st.dataframe(
            safe_get_columns(global_cat_merged, ["비목", "보조비목", "보조세목", "세목_가용예산", "지출액", "잔액", "집행률(%)"]),
            use_container_width=True, hide_index=True,
            column_config={
                "세목_가용예산": st.column_config.NumberColumn("총 가용예산", format="₩%,d"),
                "지출액": st.column_config.NumberColumn("총 지출액", format="₩%,d"),
                "잔액": st.column_config.NumberColumn("잔액", format="₩%,d"),
                "집행률(%)": st.column_config.ProgressColumn("집행률", format="%.1f%%", min_value=0, max_value=100)
            }
        )
    with col_cat_c:
        viz_tab1, viz_tab2 = st.tabs(["🍩 비목별 지출 비중", "🗺️ 지출 트리맵"])
        with viz_tab1:
            if not global_cat_merged.empty and global_cat_merged["지출액"].sum() > 0:
                fig_pie = px.pie(global_cat_merged, values="지출액", names="비목", hole=0.56, color_discrete_sequence=CNU_CHART_SEQ)
                fig_pie.update_traces(textposition="inside", textinfo="percent+label")
                fig_pie.add_annotation(text=f"총 지출<br><b>{won(global_cat_merged['지출액'].sum())}</b>", showarrow=False, font=dict(size=13, color=CNU_DARK))
                st.plotly_chart(style_fig(fig_pie, h=330, showlegend=False), use_container_width=True)
            else:
                st.info("지출 데이터가 없습니다.")
        with viz_tab2:
            if not b_e_df.empty and b_e_df["지출액"].sum() > 0:
                tree_src = b_e_df.copy()
                for c in ["비목", "보조비목", "과제/사업단명"]:
                    tree_src[c] = tree_src[c].replace("", "(미지정)").fillna("(미지정)")
                fig_tree = px.treemap(tree_src, path=["비목", "보조비목", "과제/사업단명"], values="지출액", color="지출액", color_continuous_scale="Greens")
                fig_tree.update_traces(hovertemplate="%{label}<br>₩%{value:,.0f}<extra></extra>")
                st.plotly_chart(style_fig(fig_tree, h=330, showlegend=False), use_container_width=True)
            else:
                st.info("지출 데이터가 없습니다.")

# ----------------------------------------------------
# PAGE 2: 💼 과제별 예산·지출 워크스페이스
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "💼 과제별 예산·지출 워크스페이스":
    st.markdown(f'<div class="sec-title">💼 [{cur_b}] 과제별 예산 · 전용 · 지출 통합 워크스페이스</div>', unsafe_allow_html=True)

    proj_names = b_p_df["과제/사업단명"].tolist() if not b_p_df.empty else []
    if not proj_names:
        st.warning(f"⚠️ {selected_year_str}에 등록된 과제가 없습니다. [💰 과제 및 예산 총괄 관리] 메뉴에서 과제를 먼저 추가해 주세요.")
    else:
        default_idx = proj_names.index(st.session_state["selected_project_nav"]) if st.session_state["selected_project_nav"] in proj_names else 0
        top_c1, top_c2 = st.columns([2.2, 1.2])
        with top_c1:
            selected_proj = st.selectbox("🎯 관리할 과제 / 사업단 선택", proj_names, index=default_idx, key="detail_proj_selectbox")
            st.session_state["selected_project_nav"] = selected_proj

        proj_info = b_p_df[b_p_df["과제/사업단명"] == selected_proj].iloc[0]
        proj_code = str(proj_info.get("과제코드", ""))
        proj_leader = str(proj_info.get("책임자", ""))
        proj_note = str(proj_info.get("비고", ""))
        proj_init = safe_int(proj_info.get("최초배정액", 0))
        proj_adj = safe_int(proj_info.get("예산증감액", 0))
        proj_carry = safe_int(proj_info.get("이월금", 0))

        merged_cat_proj, proj_bd_active, proj_exp = build_project_category_summary(cur_b, selected_year_str, selected_proj)
        exp_alloc_spent = int(proj_exp[proj_exp["재원구분"] == "당해 배정액"]["지출액"].sum()) if not proj_exp.empty else 0
        exp_carry_spent = int(proj_exp[proj_exp["재원구분"] == "전년 이월금"]["지출액"].sum()) if not proj_exp.empty else 0

        with top_c2:
            st.markdown(
                f"<div style='background:#FFFFFF; border:1px solid #D6E8DD; border-radius:10px; padding:10px 14px; margin-top:24px; font-size:12.5px; color:#334155;'>"
                f"<b>코드:</b> {proj_code or '-'} &nbsp;|&nbsp; <b>책임자:</b> {proj_leader or '미지정'}<br>"
                f"<span style='color:#64748B; font-size:11.5px;'>메모: {proj_note or '없음'}</span></div>",
                unsafe_allow_html=True
            )

        st.markdown(render_separated_budget_status(proj_init, proj_adj, proj_carry, exp_alloc_spent, exp_carry_spent), unsafe_allow_html=True)

        ws_tab1, ws_tab2, ws_tab3, ws_tab4 = st.tabs([
            "⚡ 잔액 확인 & 빠른 지출 등록",
            "📝 지출 내역 조회 · 수정",
            "🔄 예산 전용(From➔To) & 변경 현황판",
            "⚙️ 세목 편성 & 과제 설정"
        ])

        # ── WS TAB 1: 좌측 실시간 세목 잔액표 + 우측 원클릭 지출 등록 ──
        with ws_tab1:
            col_ws_l, col_ws_r = st.columns([1.25, 0.95], gap="large")
            with col_ws_l:
                st.markdown(f"##### 📊 세목별 실시간 잔액 현황 ({selected_year_str})")
                if not merged_cat_proj.empty:
                    st.dataframe(
                        safe_get_columns(merged_cat_proj, ["비목", "보조세목", "최종배정액", "배정지출액", "당해잔액", "이월금", "이월잔액", "집행률(%)"]),
                        use_container_width=True, hide_index=True, height=340,
                        column_config={
                            "최종배정액": st.column_config.NumberColumn("당해예산", format="₩%,d"),
                            "배정지출액": st.column_config.NumberColumn("당해지출", format="₩%,d"),
                            "당해잔액": st.column_config.NumberColumn("당해잔액", format="₩%,d"),
                            "이월금": st.column_config.NumberColumn("이월예산", format="₩%,d"),
                            "이월잔액": st.column_config.NumberColumn("이월잔액", format="₩%,d"),
                            "집행률(%)": st.column_config.ProgressColumn("집행률", format="%.1f%%", min_value=0, max_value=100)
                        }
                    )
                else:
                    st.info("편성된 세목 예산이 없습니다. [⚙️ 세목 편성 & 과제 설정] 탭에서 세목별 최초배정액을 입력해 주세요.")

                st.markdown("##### 🕒 이 과제 최근 지출 5건")
                if not proj_exp.empty:
                    recent_5 = proj_exp.sort_values(by=["지출일자", "No"], ascending=[False, False]).head(5)
                    st.dataframe(
                        safe_get_columns(recent_5, ["지출일자", "재원구분", "보조세목", "지출액", "지출처/적요", "지급상태"]),
                        use_container_width=True, hide_index=True,
                        column_config={"지출액": st.column_config.NumberColumn("지출액", format="₩%,d")}
                    )
                else:
                    st.caption("아직 등록된 지출 내역이 없습니다.")

            with col_ws_r:
                st.markdown("##### ➕ 빠른 지출 등록 (재원별 잔액 실시간 확인)")
                only_bd_chk = st.checkbox("예산이 편성된 세목만 보기 (추천)", value=True, key=f"ws_only_bd_{selected_proj}")
                exp_opts, exp_cmap, exp_info = get_category_options_with_split_budget(cur_b, selected_year_str, selected_proj, only_budgeted=only_bd_chk)

                if exp_opts:
                    sel_exp_cat = st.selectbox("🏷️ 비목 > 보조세목 선택", options=exp_opts, key=f"ws_sel_cat_{selected_proj}")
                    sel_fund = st.radio("💳 재원 구분", ["당해 배정액", "전년 이월금"], horizontal=True, key=f"ws_sel_fund_{selected_proj}")

                    c_stat = exp_info[sel_exp_cat]
                    cur_avail = c_stat["carry_bal"] if sel_fund == "전년 이월금" else c_stat["alloc_bal"]
                    cur_tot = c_stat["carry"] if sel_fund == "전년 이월금" else c_stat["alloc"]
                    cur_used = c_stat["carry_spent"] if sel_fund == "전년 이월금" else c_stat["alloc_spent"]

                    st.markdown(
                        f'<div class="live-cat-box">'
                        f'<div style="font-size:12px; color:#475569; font-weight:700;">선택 세목 [{sel_fund}] 실시간 가용 현황</div>'
                        f'<div style="display:flex; justify-content:space-between; margin-top:6px; font-size:13px;">'
                        f'<span>배정: <b>{won(cur_tot)}</b></span>'
                        f'<span>기지출: <b>{won(cur_used)}</b></span>'
                        f'<span>잔액: <b style="color:{CNU_DANGER if cur_avail <= 0 else CNU_PRIMARY}; font-size:15px;">{won(cur_avail)}</b></span>'
                        f'</div></div>',
                        unsafe_allow_html=True
                    )

                    with st.form(key=f"ws_quick_exp_form_{selected_proj}", clear_on_submit=True):
                        qf1, qf2 = st.columns(2)
                        with qf1:
                            e_date = st.date_input("지출일자", datetime.now())
                            e_amount = st.number_input("지출 금액 (원)", min_value=0, step=10000, value=0)
                        with qf2:
                            e_status = st.selectbox("지급 상태", ["지급완료", "결재대기", "보완요청", "지출예정(품의중)", "지급취소"])
                            e_notes = st.text_input("비고 (증빙)", placeholder="예: 법인카드 / e나라도움")
                        e_details = st.text_input("지출처 / 적요 내용", placeholder="예: 11월 실무협의회 회의비 결제")

                        if st.form_submit_button("🚀 지출 즉시 등록", use_container_width=True):
                            b_val, bb_val, bs_val = exp_cmap[sel_exp_cat]
                            is_valid, err_msg = check_single_expense_budget_limit(
                                cur_b, selected_proj, sel_fund, int(e_amount),
                                st.session_state["expenses"],
                                apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"]),
                                apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"]),
                                active_year, bimok=b_val, bojo_bimok=bb_val, bojo_semok=bs_val
                            )
                            if not is_valid:
                                st.error(err_msg)
                            else:
                                main_e = st.session_state["expenses"].copy()
                                max_no = safe_max_no(main_e)
                                new_row = {
                                    "No": max_no + 1, "집행차수": selected_year_str, "재원구분": sel_fund,
                                    "지출일자": str(e_date), "사업명": cur_b, "과제/사업단명": selected_proj,
                                    "비목": b_val, "보조비목": bb_val, "보조세목": bs_val,
                                    "지출액": int(e_amount), "지출처/적요": e_details, "지급상태": e_status, "비고": e_notes
                                }
                                st.session_state["expenses"] = pd.concat([main_e, pd.DataFrame([new_row])], ignore_index=True)
                                save_and_sync_all(f"✅ {won(e_amount)} 지출이 등록되었습니다!")
                                st.rerun()
                else:
                    st.info("등록 가능한 세목이 없습니다. 세목 기준표 또는 세목 예산을 먼저 설정해 주세요.")

        # ── WS TAB 2: 과제 내 지출 내역 필터링 및 편집 ──
        with ws_tab2:
            st.markdown(f"##### 📝 '{selected_proj}' {selected_year_str} 지출 내역 조회 및 수정")
            pf1, pf2, pf3, pf4 = st.columns([1, 1, 1, 1.3])
            with pf1:
                p_f_fund = st.selectbox("재원 구분", ["전체", "당해 배정액", "전년 이월금"], key=f"pf_fund_{selected_proj}")
            with pf2:
                p_f_stat = st.multiselect("지급 상태", ["지급완료", "결재대기", "보완요청", "지출예정(품의중)", "지급취소"], default=[], key=f"pf_stat_{selected_proj}")
            with pf3:
                p_f_bimok = st.multiselect("비목 필터", get_bimok_list(), default=[], key=f"pf_bimok_{selected_proj}")
            with pf4:
                p_f_kw = st.text_input("🔎 적요/비고 검색", placeholder="검색어 입력", key=f"pf_kw_{selected_proj}")

            f_proj_exp = proj_exp.copy()
            if p_f_fund != "전체":
                f_proj_exp = f_proj_exp[f_proj_exp["재원구분"] == p_f_fund]
            if p_f_stat:
                f_proj_exp = f_proj_exp[f_proj_exp["지급상태"].isin(p_f_stat)]
            if p_f_bimok:
                f_proj_exp = f_proj_exp[f_proj_exp["비목"].isin(p_f_bimok)]
            if p_f_kw:
                f_proj_exp = f_proj_exp[
                    f_proj_exp["지출처/적요"].astype(str).str.contains(p_f_kw, case=False, na=False) |
                    f_proj_exp["비고"].astype(str).str.contains(p_f_kw, case=False, na=False)
                ]

            sub_sum = int(pd.to_numeric(f_proj_exp["지출액"], errors="coerce").fillna(0).sum()) if not f_proj_exp.empty else 0
            st.caption(f"조회 결과: **{len(f_proj_exp)}건** | 합계 **{won(sub_sum)}** (행을 선택한 뒤 Delete 키로 삭제 후 저장 가능)")

            view_proj_exp = safe_get_columns(
                f_proj_exp.sort_values(by=["지출일자", "No"], ascending=[False, False]) if not f_proj_exp.empty else f_proj_exp,
                ["No", "재원구분", "지출일자", "비목", "보조비목", "보조세목", "지출액", "지출처/적요", "지급상태", "비고"]
            ).reset_index(drop=True)
            displayed_exp_nos_p2 = [int(x) for x in pd.to_numeric(view_proj_exp["No"], errors="coerce").dropna().tolist()]

            edited_exp_p2 = st.data_editor(
                view_proj_exp, num_rows="dynamic", use_container_width=True, hide_index=True,
                column_config={
                    "No": None,
                    "재원구분": st.column_config.SelectboxColumn("재원구분", options=["당해 배정액", "전년 이월금"]),
                    "지출액": st.column_config.NumberColumn("지출액(원)", min_value=0, step=1000, format="₩%,d"),
                    "비목": st.column_config.SelectboxColumn("비목", options=get_bimok_list()),
                    "보조비목": st.column_config.SelectboxColumn("보조비목", options=all_bojo_bimoks),
                    "보조세목": st.column_config.SelectboxColumn("보조세목", options=all_bojo_semoks),
                    "지급상태": st.column_config.SelectboxColumn("지급상태", options=["지급완료", "결재대기", "보완요청", "지출예정(품의중)", "지급취소"])
                },
                key=f"editor_{cur_b}_{selected_proj}_{active_year}_{p_f_fund}_{len(p_f_stat)}_{len(p_f_bimok)}_{p_f_kw}"
            )

            if st.button(f"💾 수정된 지출 내역 저장", key="btn_save_proj_exp"):
                main_e = st.session_state["expenses"].copy()
                edited_no_series = pd.to_numeric(edited_exp_p2.get("No", pd.Series(dtype=float)), errors="coerce")
                remaining_nos = set(int(x) for x in edited_no_series.dropna().tolist())
                deleted_nos = [n for n in displayed_exp_nos_p2 if n not in remaining_nos]
                if deleted_nos:
                    main_e = main_e[~main_e["No"].isin(deleted_nos)].reset_index(drop=True)

                edited_exp_copy = edited_exp_p2.copy()
                edited_exp_copy["사업명"] = cur_b
                edited_exp_copy["과제/사업단명"] = selected_proj
                edited_exp_copy["집행차수"] = selected_year_str
                edited_clean_exp = clean_expenses(edited_exp_copy, cur_b)

                max_no = safe_max_no(main_e)
                for idx, row in edited_clean_exp.iterrows():
                    if row["No"] <= 0 or (row["No"] in main_e["No"].values and not (view_proj_exp["No"] == row["No"]).any()):
                        max_no += 1
                        edited_clean_exp.loc[idx, "No"] = max_no

                if displayed_exp_nos_p2:
                    main_e = main_e[~main_e["No"].isin(displayed_exp_nos_p2)]
                cand_main_e = pd.concat([main_e, edited_clean_exp], ignore_index=True)

                is_valid, errs = validate_all_expenses_against_budgets(
                    cand_main_e,
                    apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"]),
                    apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
                )
                if not is_valid:
                    st.error("🚫 **[지출 초과 오류]** 수정하신 지출 내역이 예산을 초과하여 저장할 수 없습니다!\n\n" + "\n".join(errs))
                else:
                    st.session_state["expenses"] = clean_expenses(cand_main_e, cur_b)
                    save_and_sync_all("✅ 지출 내역이 성공적으로 저장되었습니다!")
                    st.rerun()

        # ── WS TAB 3: 예산 변경 한눈에 보기 현황판 + 회차 선택 전용 입력 + 원본 편집 ──
        with ws_tab3:
            st.markdown(f"##### 🔄 '{selected_proj}' {selected_year_str} 예산 변경(전용) 현황판")

            h_df = st.session_state["budget_history"]
            proj_hist = h_df[(h_df["사업명"] == cur_b) & (h_df["과제/사업단명"] == selected_proj) & (h_df["집행차수"] == selected_year_str)].copy() if not h_df.empty else pd.DataFrame()
            bd_raw_all = st.session_state["budget_details"]
            proj_bd_raw = bd_raw_all[(bd_raw_all["사업명"] == cur_b) & (bd_raw_all["과제/사업단명"] == selected_proj) & (bd_raw_all["집행차수"] == selected_year_str)].copy() if not bd_raw_all.empty else pd.DataFrame()

            # 1) 한눈에 보는 현황판
            render_budget_history_overview(proj_hist, proj_bd_raw, scope_key=f"p2_{cur_b}_{selected_proj}_{active_year}", show_project_col=False)

            st.divider()

            # 2) 신규 예산 전용 / 변경 입력 (변경회차 1차~15차 직접 선택)
            def_round_idx = _get_default_round_index(proj_hist)
            existing_rounds_txt = ", ".join(sorted(proj_hist["변경회차"].dropna().unique().tolist(), key=natural_sort_key)) if (not proj_hist.empty and "변경회차" in proj_hist.columns) else "없음"

            with st.expander(f"➕ 신규 예산 전용(From ➔ To) 또는 증감 등록하기 (현재 등록 회차: {existing_rounds_txt})", expanded=proj_hist.empty):
                h_mode = st.radio(
                    "변경 방식 선택",
                    ["🔀 세목 간 원클릭 전용 (출처 ➔ 대상 동시 처리)", "➕/➖ 단일 세목 증감 (추경·삭감·외부조정)"],
                    horizontal=True,
                    key=f"h_mode_{selected_proj}"
                )

                all_cat_opts, all_cat_cmap, all_cat_info = get_category_options_with_split_budget(cur_b, selected_year_str, selected_proj, only_budgeted=False)
                bud_cat_opts, bud_cat_cmap, bud_cat_info = get_category_options_with_split_budget(cur_b, selected_year_str, selected_proj, only_budgeted=True)

                if not all_cat_opts:
                    st.info("등록된 세목 기준표가 없습니다. [⚙️ 기준표 · 백업/복원]에서 세목을 먼저 등록해 주세요.")
                elif "원클릭 전용" in h_mode:
                    st.caption("💡 **변경회차(1차~15차)**를 직접 선택해 주세요. 서로 다른 날짜에 입력해도 같은 회차로 선택하면 타임라인에서 한 번에 묶여 표시됩니다.")
                    src_opts = bud_cat_opts if bud_cat_opts else all_cat_opts
                    with st.form(key=f"form_transfer_{selected_proj}", clear_on_submit=True):
                        tc1, tc2 = st.columns(2)
                        with tc1:
                            src_cat = st.selectbox("📤 감액할 세목 (어디서 빼올까요?)", options=src_opts)
                        with tc2:
                            dst_cat = st.selectbox("📥 증액할 세목 (어디로 보낼까요?)", options=all_cat_opts)

                        tc_r, tc3, tc4, tc5 = st.columns([0.85, 1.0, 1.15, 2.0])
                        with tc_r:
                            t_round = st.selectbox("🏷️ 변경회차", options=CHANGE_ROUND_OPTS, index=def_round_idx)
                        with tc3:
                            t_date = st.date_input("전용(결재) 일자", datetime.now())
                        with tc4:
                            t_amount = st.number_input("전용 금액 (원, 양수)", min_value=0, step=100000, value=0)
                        with tc5:
                            t_reason = st.text_input("전용 사유 / 결재문서 번호", placeholder="예: 여비 부족으로 일반수용비에서 전용 (결재 26-014)")

                        if st.form_submit_button("🔀 세목 간 예산 전용 실행", use_container_width=True):
                            src_key = all_cat_cmap[src_cat]
                            dst_key = all_cat_cmap[dst_cat]
                            src_avail = all_cat_info[src_cat]["alloc_bal"]

                            if t_amount <= 0:
                                st.error("전용 금액은 0원보다 큰 값을 입력해 주세요.")
                            elif src_key == dst_key:
                                st.error("감액 세목과 증액 세목이 같습니다. 서로 다른 세목을 선택해 주세요.")
                            elif t_amount > src_avail:
                                st.error(f"🚫 출처 세목의 현재 당해 가용잔액({won(src_avail)})보다 큰 금액({won(t_amount)})은 전용할 수 없습니다.")
                            else:
                                main_h = st.session_state["budget_history"].copy()
                                max_h_no = safe_max_no(main_h)
                                reason_base = t_reason.strip() if t_reason.strip() else "세목 간 예산 전용"
                                row_out = {
                                    "No": max_h_no + 1, "사업명": cur_b, "집행차수": selected_year_str,
                                    "변경회차": t_round, "변경일자": str(t_date), "과제/사업단명": selected_proj,
                                    "비목": src_key[0], "보조비목": src_key[1], "보조세목": src_key[2],
                                    "증감액": -int(t_amount), "변경사유": f"[전용감액 ➔ {dst_key[2]}] {reason_base}"
                                }
                                row_in = {
                                    "No": max_h_no + 2, "사업명": cur_b, "집행차수": selected_year_str,
                                    "변경회차": t_round, "변경일자": str(t_date), "과제/사업단명": selected_proj,
                                    "비목": dst_key[0], "보조비목": dst_key[1], "보조세목": dst_key[2],
                                    "증감액": int(t_amount), "변경사유": f"[전용증액 ⬅ {src_key[2]}] {reason_base}"
                                }
                                st.session_state["budget_history"] = pd.concat([main_h, pd.DataFrame([row_out, row_in])], ignore_index=True)
                                save_and_sync_all(f"✅ [{t_round}] {won(t_amount)} 세목 간 전용이 완료되었습니다! ({src_key[2]} ➔ {dst_key[2]})")
                                st.rerun()
                else:
                    st.caption("💡 추경 증액(+), 예산 삭감(-) 등 단일 세목에 대한 증감 내역을 회차별로 기록합니다.")
                    with st.form(key=f"form_single_adj_{selected_proj}", clear_on_submit=True):
                        sel_hist_cat = st.selectbox("변경할 세목 선택", options=all_cat_opts)
                        hc_r, hc1, hc2, hc3 = st.columns([0.85, 1.0, 1.15, 2.0])
                        with hc_r:
                            h_round = st.selectbox("🏷️ 변경회차", options=CHANGE_ROUND_OPTS, index=def_round_idx)
                        with hc1:
                            h_date = st.date_input("변경(결재) 일자", datetime.now())
                        with hc2:
                            h_amount = st.number_input("증감액 (원, 삭감은 -)", step=100000, value=0)
                        with hc3:
                            h_reason = st.text_input("변경 사유", placeholder="예: 2차 추경 예산 추가 배정")

                        if st.form_submit_button("🚀 단일 예산 변경 기록", use_container_width=True):
                            if h_amount == 0:
                                st.error("증감액을 0원 외의 값으로 입력해 주세요.")
                            else:
                                b_val, bb_val, bs_val = all_cat_cmap[sel_hist_cat]
                                if h_amount < 0 and abs(h_amount) > all_cat_info[sel_hist_cat]["alloc_bal"]:
                                    st.error(f"🚫 삭감액({won(abs(h_amount))})이 현재 당해 가용잔액({won(all_cat_info[sel_hist_cat]['alloc_bal'])})을 초과합니다.")
                                else:
                                    main_h = st.session_state["budget_history"].copy()
                                    max_h_no = safe_max_no(main_h)
                                    new_h = {
                                        "No": max_h_no + 1, "사업명": cur_b, "집행차수": selected_year_str,
                                        "변경회차": h_round, "변경일자": str(h_date), "과제/사업단명": selected_proj,
                                        "비목": b_val, "보조비목": bb_val, "보조세목": bs_val,
                                        "증감액": int(h_amount), "변경사유": h_reason
                                    }
                                    st.session_state["budget_history"] = pd.concat([main_h, pd.DataFrame([new_h])], ignore_index=True)
                                    save_and_sync_all(f"✅ [{h_round}] 예산 변경 이력이 반영되었습니다!")
                                    st.rerun()

            with st.expander("🧪 예산 변경 사전 검증기 (시뮬레이터 — 다중 세목 일괄 검증 후 확정)", expanded=False):
                if render_budget_change_simulator is None:
                    st.error("⚠️ 같은 폴더에 `budget_tools.py` 파일이 없습니다.")
                else:
                    render_budget_change_simulator(
                        cur_b=cur_b,
                        selected_year_str=selected_year_str,
                        selected_proj=selected_proj,
                        change_round_opts=CHANGE_ROUND_OPTS,
                        default_round_idx=def_round_idx,
                        apply_bd_hist_fn=apply_budget_history,
                        sort_by_master_fn=sort_by_master_categories,
                        safe_max_no_fn=safe_max_no,
                        save_and_sync_fn=save_and_sync_all,
                        won_fn=won
                    )


            # 3) 원본 장부 직접 수정/삭제 (변경회차 직접 수정 가능)
            with st.expander(f"✏️ 이력 원본 직접 수정 / 삭제 (총 {len(proj_hist)}건)", expanded=False):
                view_hist = safe_get_columns(
                    proj_hist.sort_values(by=["변경일자", "No"], ascending=[False, False]) if not proj_hist.empty else proj_hist,
                    ["No", "변경회차", "변경일자", "비목", "보조비목", "보조세목", "증감액", "변경사유"]
                ).reset_index(drop=True)
                disp_h_nos = [int(x) for x in pd.to_numeric(view_hist["No"], errors="coerce").dropna().tolist()]

                edited_hist = st.data_editor(
                    view_hist, num_rows="dynamic", use_container_width=True, hide_index=True,
                    column_config={
                        "No": None,
                        "변경회차": st.column_config.SelectboxColumn("변경회차", options=CHANGE_ROUND_OPTS, default="1차"),
                        "비목": st.column_config.SelectboxColumn("비목", options=get_bimok_list()),
                        "보조비목": st.column_config.SelectboxColumn("보조비목", options=all_bojo_bimoks),
                        "보조세목": st.column_config.SelectboxColumn("보조세목", options=all_bojo_semoks),
                        "증감액": st.column_config.NumberColumn("증감액(원) (+/-)", format="₩%,d", step=10000),
                        "변경사유": st.column_config.TextColumn("변경 사유")
                    },
                    key=f"editor_hist_{cur_b}_{selected_proj}_{active_year}"
                )
                if st.button("💾 변경 이력 장부 저장", key="btn_save_hist"):
                    main_h = st.session_state["budget_history"].copy()
                    edited_h_nos = pd.to_numeric(edited_hist.get("No", pd.Series(dtype=float)), errors="coerce")
                    rem_h_nos = set(int(x) for x in edited_h_nos.dropna().tolist())
                    del_h_nos = [n for n in disp_h_nos if n not in rem_h_nos]
                    if del_h_nos:
                        main_h = main_h[~main_h["No"].isin(del_h_nos)].reset_index(drop=True)

                    edited_hist_copy = edited_hist.copy()
                    edited_hist_copy["사업명"] = cur_b
                    edited_hist_copy["과제/사업단명"] = selected_proj
                    edited_hist_copy["집행차수"] = selected_year_str
                    edited_h_clean = clean_budget_history(edited_hist_copy, cur_b)

                    m_no = safe_max_no(main_h)
                    for idx, row in edited_h_clean.iterrows():
                        if row["No"] <= 0 or (row["No"] in main_h["No"].values and not (view_hist["No"] == row["No"]).any()):
                            m_no += 1
                            edited_h_clean.loc[idx, "No"] = m_no

                    mask = (main_h["사업명"] == cur_b) & (main_h["과제/사업단명"] == selected_proj) & (main_h["집행차수"] == selected_year_str)
                    st.session_state["budget_history"] = clean_budget_history(pd.concat([main_h[~mask], edited_h_clean], ignore_index=True), cur_b)
                    save_and_sync_all("✅ 예산 변경 이력 장부가 저장되었습니다!")
                    st.session_state.pop(f"editor_hist_{cur_b}_{selected_proj}_{active_year}", None)
                    st.rerun()

        # ── WS TAB 4: 세목 편성(최초배정/이월) 및 과제 기본정보 ──
        with ws_tab4:
            st.markdown(f"##### ✏️ '{selected_proj}' {selected_year_str} 세목별 최초배정액 · 이월금 편집")
            st.caption("💡 최초배정액과 이월금만 편집합니다. 예산 증감(전용)은 [🔄 예산 전용 & 변경 현황판] 탭에서 자동 집계됩니다.")

            editable_bd = safe_get_columns(proj_bd_active, ["비목", "보조비목", "보조세목", "최초배정액", "예산증감액", "이월금", "비고"]).reset_index(drop=True)
            editable_bd = sort_by_master_categories(editable_bd, c_master)

            edited_bd_proj = st.data_editor(
                editable_bd, num_rows="dynamic", use_container_width=True, hide_index=True,
                disabled=["예산증감액"],
                column_config={
                    "비목": st.column_config.SelectboxColumn("비목", options=get_bimok_list()),
                    "보조비목": st.column_config.SelectboxColumn("보조비목", options=all_bojo_bimoks),
                    "보조세목": st.column_config.SelectboxColumn("보조세목", options=all_bojo_semoks),
                    "최초배정액": st.column_config.NumberColumn("최초배정액(원)", format="₩%,d", min_value=0, step=100000, default=0),
                    "예산증감액": st.column_config.NumberColumn("예산증감액 🔒자동", format="₩%,d"),
                    "이월금": st.column_config.NumberColumn("전년이월금(원)", format="₩%,d", min_value=0, step=100000, default=0),
                    "비고": st.column_config.TextColumn("비고 메모")
                },
                key=f"editor_cat_bd_{cur_b}_{selected_proj}_{active_year}"
            )

            c_btn1, c_btn2 = st.columns([1, 1])
            with c_btn1:
                if st.button(f"💾 {selected_year_str} 세목 예산 저장", use_container_width=True):
                    main_bd = st.session_state["budget_details"].copy()
                    view_keys = set(editable_bd["비목"].fillna("") + "|" + editable_bd["보조비목"].fillna("") + "|" + editable_bd["보조세목"].fillna(""))
                    edited_keys = set(edited_bd_proj["비목"].fillna("") + "|" + edited_bd_proj["보조비목"].fillna("") + "|" + edited_bd_proj["보조세목"].fillna(""))
                    deleted_keys = view_keys - edited_keys

                    mask_proj = (main_bd["사업명"] == cur_b) & (main_bd["집행차수"] == selected_year_str) & (main_bd["과제/사업단명"] == selected_proj)
                    for m_idx, m_row in main_bd[mask_proj].iterrows():
                        k = f"{str(m_row.get('비목','')).strip()}|{str(m_row.get('보조비목','')).strip()}|{str(m_row.get('보조세목','')).strip()}"
                        if k in deleted_keys:
                            main_bd.loc[m_idx, ["최초배정액", "이월금"]] = [0, 0]

                    for _, row in edited_bd_proj.iterrows():
                        bimok_val, bb_val, bs_val = str(row.get("비목", "")).strip(), str(row.get("보조비목", "")).strip(), str(row.get("보조세목", "")).strip()
                        if not bimok_val:
                            continue
                        match = main_bd[(main_bd["사업명"] == cur_b) & (main_bd["집행차수"] == selected_year_str) & (main_bd["과제/사업단명"] == selected_proj) & (main_bd["비목"] == bimok_val) & (main_bd["보조비목"] == bb_val) & (main_bd["보조세목"] == bs_val)]
                        new_init = safe_int(row.get("최초배정액", 0))
                        new_carry = safe_int(row.get("이월금", 0))

                        if not match.empty:
                            m_idx = match.index[0]
                            main_bd.loc[m_idx, ["최초배정액", "이월금", "비고"]] = [new_init, new_carry, str(row.get("비고", "")).strip()]
                        else:
                            main_bd = pd.concat([main_bd, pd.DataFrame([{
                                "사업명": cur_b, "집행차수": selected_year_str, "과제/사업단명": selected_proj,
                                "비목": bimok_val, "보조비목": bb_val, "보조세목": bs_val,
                                "최초배정액": new_init, "이월금": new_carry, "비고": str(row.get("비고", "")).strip()
                            }])], ignore_index=True)

                    st.session_state["budget_details"] = clean_budget_details(main_bd, cur_b)
                    save_and_sync_all(f"✅ '{selected_proj}' 세목 예산이 저장되었습니다!")
                    st.session_state.pop(f"editor_cat_bd_{cur_b}_{selected_proj}_{active_year}", None)
                    st.rerun()
            with c_btn2:
                if st.button("🔄 전년도 잔액 ➔ 이월금 자동 계산 반영", use_container_width=True):
                    p_df, bd_df = auto_calculate_carryovers(st.session_state["budget_projects"], st.session_state["budget_details"], st.session_state["expenses"], cur_b, st.session_state["budget_history"])
                    st.session_state["budget_projects"], st.session_state["budget_details"] = p_df, bd_df
                    save_and_sync_all("✅ 전년도 예산 잔액이 이월금으로 자동 반영되었습니다!")
                    st.rerun()

            st.divider()
            with st.expander("⚙️ 과제 기본 정보 (코드 / 과제명 / 책임자 / 메모) 수정", expanded=False):
                with st.form(key=f"form_edit_proj_info_{selected_proj}"):
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        new_code = st.text_input("과제 코드", value=proj_code)
                        new_name = st.text_input("과제 / 사업단명", value=selected_proj)
                    with ec2:
                        new_leader = st.text_input("과제 책임자", value=proj_leader)
                        new_note = st.text_input("비고 메모", value=proj_note)
                    if st.form_submit_button("💾 과제 기본정보 저장"):
                        main_p = st.session_state["budget_projects"].copy()
                        idx = main_p[(main_p["사업명"] == cur_b) & (main_p["집행차수"] == selected_year_str) & (main_p["과제/사업단명"] == selected_proj)].index
                        if not idx.empty:
                            main_p.loc[idx[0], ["과제코드", "과제/사업단명", "책임자", "비고"]] = [new_code, new_name, new_leader, new_note]
                            if new_name != selected_proj:
                                for state_key in ["expenses", "budget_details", "budget_history"]:
                                    df_k = st.session_state[state_key].copy()
                                    if not df_k.empty and "과제/사업단명" in df_k.columns:
                                        df_k.loc[(df_k["사업명"] == cur_b) & (df_k["집행차수"] == selected_year_str) & (df_k["과제/사업단명"] == selected_proj), "과제/사업단명"] = new_name
                                        st.session_state[state_key] = df_k
                                st.session_state["selected_project_nav"] = new_name
                            st.session_state["budget_projects"] = main_p
                            save_and_sync_all("✅ 과제 기본 정보가 수정되었습니다!")
                            st.rerun()

# ----------------------------------------------------
# PAGE 3: 📝 전체 지출 장부 & 등록 (+ 엑셀 일괄 업로드)
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "📝 전체 지출 장부 & 등록":
    st.markdown(f'<div class="sec-title">📝 [{cur_b}] 전체 지출 장부 통합 조회 · 수정 · 등록</div>', unsafe_allow_html=True)
    tab_exp_list, tab_exp_add, tab_exp_bulk, tab_exp_recon = st.tabs([
        "📋 전체 지출 장부 (검색 · 필터 · 일괄수정)",
        "➕ 과제 선택 후 빠른 지출 등록",
        "📤 산단 · e나라도움 엑셀 일괄 업로드",
        "🔍 산단 · e나라도움 장부 자동 대조"
    ])
    proj_list = b_p_df["과제/사업단명"].tolist() if not b_p_df.empty else []
    with tab_exp_recon:
        if render_reconciliation_tool is None:
            st.error("⚠️ 같은 폴더에 `budget_tools.py` 파일이 없습니다.")
        else:
            render_reconciliation_tool(
                cur_b=cur_b,
                selected_year_str=selected_year_str,
                proj_list=proj_list,
                won_fn=won
            )
    proj_list = b_p_df["과제/사업단명"].tolist() if not b_p_df.empty else []

    with tab_exp_list:
        e_b_df_all = st.session_state["expenses"][st.session_state["expenses"]["사업명"] == cur_b].copy() if not st.session_state["expenses"].empty else pd.DataFrame()
        if not e_b_df_all.empty:
            if "집행차수" not in e_b_df_all.columns:
                e_b_df_all["집행차수"] = "1차년도"
            if "재원구분" not in e_b_df_all.columns:
                e_b_df_all["재원구분"] = "당해 배정액"

        f0, f1, f2, f3, f4 = st.columns([0.9, 1.3, 0.9, 1.0, 1.2])
        year_opts = ["전체 차수", "1차년도", "2차년도", "3차년도", "4차년도", "5차년도"]
        with f0:
            filter_year = st.selectbox("집행차수", options=year_opts, index=year_opts.index(selected_year_str))
        with f1:
            filter_proj = st.multiselect("과제/사업단", options=proj_list, default=[])
        with f2:
            filter_fund = st.selectbox("재원구분", options=["전체", "당해 배정액", "전년 이월금"])
        with f3:
            filter_status = st.multiselect("지급상태", options=["지급완료", "결재대기", "보완요청", "지출예정(품의중)", "지급취소"], default=[])
        with f4:
            search_kw = st.text_input("🔎 적요/비고 검색", placeholder="예: 회의비, 강사료")

        view_exp_df = e_b_df_all.copy()
        if not view_exp_df.empty:
            if filter_year != "전체 차수":
                view_exp_df = view_exp_df[view_exp_df["집행차수"] == filter_year]
            if filter_proj:
                view_exp_df = view_exp_df[view_exp_df["과제/사업단명"].isin(filter_proj)]
            if filter_fund != "전체":
                view_exp_df = view_exp_df[view_exp_df["재원구분"] == filter_fund]
            if filter_status:
                view_exp_df = view_exp_df[view_exp_df["지급상태"].isin(filter_status)]
            if search_kw:
                view_exp_df = view_exp_df[
                    view_exp_df["지출처/적요"].astype(str).str.contains(search_kw, case=False, na=False) |
                    view_exp_df["비고"].astype(str).str.contains(search_kw, case=False, na=False)
                ]

        f_total = int(pd.to_numeric(view_exp_df["지출액"], errors="coerce").fillna(0).sum()) if not view_exp_df.empty else 0
        f_alloc = int(view_exp_df[view_exp_df["재원구분"] == "당해 배정액"]["지출액"].sum()) if not view_exp_df.empty else 0
        f_carry = int(view_exp_df[view_exp_df["재원구분"] == "전년 이월금"]["지출액"].sum()) if not view_exp_df.empty else 0
        f_pending = len(view_exp_df[view_exp_df["지급상태"].isin(["결재대기", "보완요청"])]) if not view_exp_df.empty else 0

        render_metric_row([
            metric_card("📋", "검색 결과 건수", f"{len(view_exp_df)} 건", f"결재대기/보완 {f_pending}건", CNU_DARK),
            metric_card("💰", "검색 합계액", won(f_total), "필터 조건 기준", CNU_PRIMARY),
            metric_card("🌿", "당해 배정 지출", won(f_alloc), "", CNU_MID),
            metric_card("🏅", "전년 이월 지출", won(f_carry), "", CNU_GOLD),
        ])

        view_exp_df = safe_get_columns(
            view_exp_df.sort_values(by=["지출일자", "No"], ascending=[False, False]) if not view_exp_df.empty else view_exp_df,
            ["No", "집행차수", "재원구분", "지출일자", "과제/사업단명", "비목", "보조비목", "보조세목", "지출액", "지출처/적요", "지급상태", "비고"]
        ).reset_index(drop=True)
        displayed_exp_nos = [int(x) for x in pd.to_numeric(view_exp_df["No"], errors="coerce").dropna().tolist()]

        edited_exp_df = st.data_editor(
            view_exp_df, num_rows="dynamic", use_container_width=True, hide_index=True, height=430,
            column_config={
                "No": None,
                "집행차수": st.column_config.SelectboxColumn("집행차수", options=["1차년도", "2차년도", "3차년도", "4차년도", "5차년도"]),
                "재원구분": st.column_config.SelectboxColumn("재원구분", options=["당해 배정액", "전년 이월금"]),
                "지출액": st.column_config.NumberColumn("지출액(원)", format="₩%,d", min_value=0, step=1000),
                "과제/사업단명": st.column_config.SelectboxColumn("과제/사업단명", options=proj_list),
                "비목": st.column_config.SelectboxColumn("비목", options=get_bimok_list()),
                "보조비목": st.column_config.SelectboxColumn("보조비목", options=all_bojo_bimoks),
                "보조세목": st.column_config.SelectboxColumn("보조세목", options=all_bojo_semoks),
                "지급상태": st.column_config.SelectboxColumn("지급상태", options=["지급완료", "결재대기", "보완요청", "지출예정(품의중)", "지급취소"])
            },
            key=f"exp_editor_main_{cur_b}_{filter_year}_{filter_fund}_{len(filter_proj)}_{len(filter_status)}_{search_kw}"
        )

        if st.button("💾 전체 지출 장부 변경사항 저장", key="btn_save_all_exp"):
            main_e = st.session_state["expenses"].copy()
            edited_no_series = pd.to_numeric(edited_exp_df.get("No", pd.Series(dtype=float)), errors="coerce")
            remaining_nos = set(int(x) for x in edited_no_series.dropna().tolist())
            deleted_nos = [n for n in displayed_exp_nos if n not in remaining_nos]
            if deleted_nos:
                main_e = main_e[~main_e["No"].isin(deleted_nos)].reset_index(drop=True)

            edited_exp_copy = edited_exp_df.copy()
            edited_exp_copy["사업명"] = cur_b
            edited_clean_e = clean_expenses(edited_exp_copy, cur_b)

            max_no = safe_max_no(main_e)
            for idx, row in edited_clean_e.iterrows():
                if row["No"] <= 0 or (row["No"] in main_e["No"].values and not (view_exp_df["No"] == row["No"]).any()):
                    max_no += 1
                    edited_clean_e.loc[idx, "No"] = max_no

            if displayed_exp_nos:
                main_e = main_e[~main_e["No"].isin(displayed_exp_nos)]
            cand_main_e = pd.concat([main_e, edited_clean_e], ignore_index=True)

            is_valid, errs = validate_all_expenses_against_budgets(
                cand_main_e,
                apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"]),
                apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
            )
            if not is_valid:
                st.error("🚫 **[지출 초과 오류]** 수정하신 지출 내역이 재원 한도를 초과합니다!\n\n" + "\n".join(errs))
            else:
                st.session_state["expenses"] = clean_expenses(cand_main_e, cur_b)
                save_and_sync_all("✅ 전체 지출 내역이 성공적으로 업데이트되었습니다!")
                st.rerun()

        if render_date_bulk_panel is not None:
            render_date_bulk_panel(
                cur_b, view_exp_df, clean_expenses,
                lambda _cand: validate_all_expenses_against_budgets(
                    _cand,
                    apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"]),
                    apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])),
                save_and_sync_all)

    with tab_exp_add:
        if not proj_list:
            st.warning(f"{selected_year_str}에 등록된 과제가 없습니다.")
        else:
            c_p1, c_p2 = st.columns([2, 1])
            with c_p1:
                e_proj = st.selectbox("🎯 지출 대상 과제/사업단 선택", proj_list, key="main_input_eproj")
            with c_p2:
                only_bd_m = st.checkbox("편성 세목만 보기", value=True, key="main_only_bd_chk")

            p_df = apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"])
            bd_df = apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
            p_match = p_df[(p_df["사업명"] == cur_b) & (p_df["집행차수"] == selected_year_str) & (p_df["과제/사업단명"] == e_proj)]
            p_init = safe_int(p_match.iloc[0]["최초배정액"]) if not p_match.empty else 0
            p_adj = safe_int(p_match.iloc[0]["예산증감액"]) if not p_match.empty else 0
            p_carry = safe_int(p_match.iloc[0]["이월금"]) if not p_match.empty else 0
            p_exp = b_e_df[b_e_df["과제/사업단명"] == e_proj] if not b_e_df.empty else pd.DataFrame()
            p_alloc_spent = int(p_exp[p_exp["재원구분"] == "당해 배정액"]["지출액"].sum()) if not p_exp.empty else 0
            p_carry_spent = int(p_exp[p_exp["재원구분"] == "전년 이월금"]["지출액"].sum()) if not p_exp.empty else 0

            st.markdown(render_separated_budget_status(p_init, p_adj, p_carry, p_alloc_spent, p_carry_spent), unsafe_allow_html=True)

            exp_opts, exp_cmap, exp_info = get_category_options_with_split_budget(cur_b, selected_year_str, e_proj, only_budgeted=only_bd_m)
            if exp_opts:
                sc1, sc2 = st.columns([2.2, 1])
                with sc1:
                    sel_exp_cat = st.selectbox("🏷️ 비목 > 보조세목 선택", options=exp_opts, key="main_sel_cat")
                with sc2:
                    e_fund = st.radio("💳 재원 구분", ["당해 배정액", "전년 이월금"], horizontal=True, key="main_sel_fund")

                cs = exp_info[sel_exp_cat]
                cur_avail = cs["carry_bal"] if e_fund == "전년 이월금" else cs["alloc_bal"]
                st.info(f"선택 세목 [{e_fund}] 현재 가용 잔액: **{won(cur_avail)}** (당해잔액 {won(cs['alloc_bal'])} / 이월잔액 {won(cs['carry_bal'])})")

                with st.form("add_expense_form_main", clear_on_submit=True):
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        e_date = st.date_input("지출 일자", datetime.now())
                        e_amount = st.number_input("지출 금액 (원)", min_value=0, step=10000, value=0)
                    with col2:
                        e_status = st.selectbox("지급 상태", ["지급완료", "결재대기", "보완요청", "지출예정(품의중)", "지급취소"])
                        e_details = st.text_input("지출처 / 적요 내용", placeholder="예: 실무협의회 회의비 결제")
                    with col3:
                        e_notes = st.text_input("비고 (증빙 구분 등)", placeholder="예: 법인카드 / e나라도움")
                    if st.form_submit_button(f"🚀 {selected_year_str} 지출 등록", use_container_width=True):
                        b_val, bb_val, bs_val = exp_cmap[sel_exp_cat]
                        is_valid, err_msg = check_single_expense_budget_limit(
                            cur_b, e_proj, e_fund, int(e_amount), st.session_state["expenses"],
                            p_df, bd_df, active_year, bimok=b_val, bojo_bimok=bb_val, bojo_semok=bs_val
                        )
                        if not is_valid:
                            st.error(err_msg)
                        else:
                            main_e = st.session_state["expenses"].copy()
                            max_no = safe_max_no(main_e)
                            new_row = {
                                "No": max_no + 1, "집행차수": selected_year_str, "재원구분": e_fund,
                                "지출일자": str(e_date), "사업명": cur_b, "과제/사업단명": e_proj,
                                "비목": b_val, "보조비목": bb_val, "보조세목": bs_val,
                                "지출액": int(e_amount), "지출처/적요": e_details, "지급상태": e_status, "비고": e_notes
                            }
                            st.session_state["expenses"] = pd.concat([main_e, pd.DataFrame([new_row])], ignore_index=True)
                            save_and_sync_all("✅ 지출 내역이 등록되었습니다!")
                            st.rerun()

    with tab_exp_bulk:
        if render_bulk_expense_uploader is None:
            st.error("⚠️ 같은 폴더에 `excel_importer.py` 파일이 없습니다. `excel_importer.py`를 같은 폴더에 저장한 뒤 새로고침해 주세요.")
        else:
            render_bulk_expense_uploader(
                cur_b=cur_b,
                selected_year_str=selected_year_str,
                proj_list=proj_list,
                all_bojo_bimoks=all_bojo_bimoks,
                all_bojo_semoks=all_bojo_semoks,
                get_bimok_list_fn=get_bimok_list,
                clean_expenses_fn=clean_expenses,
                validate_fn=validate_all_expenses_against_budgets,
                apply_proj_hist_fn=apply_budget_history_to_projects,
                apply_bd_hist_fn=apply_budget_history,
                save_and_sync_fn=save_and_sync_all,
                won_fn=won
            )

# ----------------------------------------------------
# PAGE 4: 💰 과제 및 예산 총괄 관리
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "💰 과제 및 예산 총괄 관리":
    st.markdown(f'<div class="sec-title">💰 [{cur_b}] {selected_year_str} 과제 등록 및 예산 총괄 관리</div>', unsafe_allow_html=True)

    tab1, tab2, tab3, tab4 = st.tabs(["➕ 신규 과제 등록", f"✏️ {selected_year_str} 총괄 예산 편집", "🔄 전체 예산 변경 현황판", "🗑️ 과제 삭제"])
    p_b_raw = st.session_state["budget_projects"][(st.session_state["budget_projects"]["사업명"] == cur_b) & (st.session_state["budget_projects"]["집행차수"] == selected_year_str)].copy() if not st.session_state["budget_projects"].empty else pd.DataFrame()
    p_b_calc = b_p_df.copy()

    with tab1:
        with st.form("add_project_form", clear_on_submit=True):
            col_a, col_b, col_c = st.columns(3)
            with col_a:
                p_code = st.text_input("과제 코드 (예: 4-3-1)")
                p_name = st.text_input("과제 / 사업단명")
            with col_b:
                p_leader = st.text_input("과제 책임자")
                p_alloc = st.number_input(f"{selected_year_str} 최초 배정액 (원)", min_value=0, step=1000000, value=10000000)
            with col_c:
                p_carry = st.number_input(f"{selected_year_str} 전년 이월금 (원)", min_value=0, step=1000000, value=0)
                p_note = st.text_input("비고 / 메모")
            if st.form_submit_button("🚀 신규 과제 등록 완료", use_container_width=True):
                if not p_name:
                    st.error("과제/사업단명을 입력해 주세요.")
                else:
                    new_proj = {"사업명": cur_b, "집행차수": selected_year_str, "과제코드": p_code, "과제/사업단명": p_name, "책임자": p_leader, "최초배정액": p_alloc, "예산증감액": 0, "이월금": p_carry, "비고": p_note}
                    st.session_state["budget_projects"] = pd.concat([st.session_state["budget_projects"], pd.DataFrame([new_proj])], ignore_index=True)
                    save_and_sync_all(f"✅ '{p_name}' 과제가 등록되었습니다!")
                    st.rerun()

    with tab2:
        st.caption("💡 세목 예산(`budget_details`)이 편성된 과제는 저장 시 세목 합계가 과제 총액에 자동 동기화됩니다. 세목 단위 예산 수정은 [💼 과제별 예산·지출 워크스페이스]에서 진행해 주세요.")
        view_p_editable = safe_get_columns(p_b_calc, ["과제코드", "과제/사업단명", "책임자", "최초배정액", "예산증감액", "이월금", "비고"]).reset_index(drop=True)
        if not view_p_editable.empty:
            view_p_editable["_sort_key"] = view_p_editable["과제코드"].apply(natural_sort_key)
            view_p_editable = view_p_editable.sort_values(by="_sort_key").drop(columns=["_sort_key"]).reset_index(drop=True)

        edited_proj_df = st.data_editor(
            view_p_editable, num_rows="dynamic", use_container_width=True, hide_index=True,
            disabled=["예산증감액"],
            column_config={
                "최초배정액": st.column_config.NumberColumn("최초 배정액(원)", format="₩%,d", min_value=0, step=100000),
                "예산증감액": st.column_config.NumberColumn("예산 증감액 🔒자동", format="₩%,d"),
                "이월금": st.column_config.NumberColumn("이월금(원)", format="₩%,d", min_value=0, step=100000),
            },
            key=f"proj_editor_page3_{cur_b}_{active_year}"
        )

        c_b1, c_b2 = st.columns(2)
        with c_b1:
            if st.button(f"💾 {selected_year_str} 과제 총괄 예산 저장", use_container_width=True):
                main_p = st.session_state["budget_projects"].copy()
                view_names = set(view_p_editable["과제/사업단명"].dropna().tolist())
                edited_names = set(edited_proj_df["과제/사업단명"].dropna().tolist())
                deleted_names = view_names - edited_names

                if deleted_names:
                    main_p = main_p[~((main_p["사업명"] == cur_b) & (main_p["집행차수"] == selected_year_str) & (main_p["과제/사업단명"].isin(deleted_names)))]
                    for state_key in ["budget_details", "expenses", "budget_history"]:
                        mdf = st.session_state[state_key].copy()
                        if not mdf.empty and "과제/사업단명" in mdf.columns:
                            st.session_state[state_key] = mdf[~((mdf["사업명"] == cur_b) & (mdf["집행차수"] == selected_year_str) & (mdf["과제/사업단명"].isin(deleted_names)))]

                for _, row in edited_proj_df.iterrows():
                    p_name_val = str(row.get("과제/사업단명", "")).strip()
                    if not p_name_val:
                        continue
                    match = main_p[(main_p["사업명"] == cur_b) & (main_p["집행차수"] == selected_year_str) & (main_p["과제/사업단명"] == p_name_val)]
                    new_init = safe_int(row.get("최초배정액", 0))
                    new_carry = safe_int(row.get("이월금", 0))
                    if not match.empty:
                        m_idx = match.index[0]
                        main_p.loc[m_idx, ["과제코드", "책임자", "최초배정액", "이월금", "비고"]] = [str(row.get("과제코드", "")), str(row.get("책임자", "")), new_init, new_carry, str(row.get("비고", ""))]
                    else:
                        new_row = {"사업명": cur_b, "집행차수": selected_year_str, "과제/사업단명": p_name_val, "과제코드": str(row.get("과제코드", "")), "책임자": str(row.get("책임자", "")), "최초배정액": new_init, "예산증감액": 0, "이월금": new_carry, "비고": str(row.get("비고", ""))}
                        main_p = pd.concat([main_p, pd.DataFrame([new_row])], ignore_index=True)

                st.session_state["budget_projects"] = clean_budget_projects(main_p, cur_b)
                save_and_sync_all("✅ 과제 예산 정보가 업데이트되었습니다!")
                st.session_state.pop(f"proj_editor_page3_{cur_b}_{active_year}", None)
                st.rerun()
        with c_b2:
            if st.button("🔄 전년도 잔액 ➔ 이월금 일괄 자동 계산", use_container_width=True):
                p_df, bd_df = auto_calculate_carryovers(st.session_state["budget_projects"], st.session_state["budget_details"], st.session_state["expenses"], cur_b, st.session_state["budget_history"])
                st.session_state["budget_projects"], st.session_state["budget_details"] = p_df, bd_df
                save_and_sync_all("✅ 전년도 예산 잔액이 이월금으로 자동 반영되었습니다!")
                st.rerun()

    with tab3:
        st.markdown(f"##### 🔄 [{cur_b}] {selected_year_str} 전체 과제 예산 변경(전용) 통합 현황판")
        h_df = st.session_state["budget_history"]
        b_hist = h_df[(h_df["사업명"] == cur_b) & (h_df["집행차수"] == selected_year_str)].copy() if not h_df.empty else pd.DataFrame()
        bd_raw_all = st.session_state["budget_details"]
        b_bd_raw = bd_raw_all[(bd_raw_all["사업명"] == cur_b) & (bd_raw_all["집행차수"] == selected_year_str)].copy() if not bd_raw_all.empty else pd.DataFrame()

        render_budget_history_overview(b_hist, b_bd_raw, scope_key=f"p4_{cur_b}_{active_year}", show_project_col=True)

        st.divider()
        with st.expander(f"✏️ 전체 예산 변경 이력 원본 직접 수정 / 삭제 (총 {len(b_hist)}건)", expanded=False):
            view_hist_all = safe_get_columns(
                b_hist.sort_values(by=["변경일자", "No"], ascending=[False, False]) if not b_hist.empty else b_hist,
                ["No", "변경회차", "과제/사업단명", "변경일자", "비목", "보조비목", "보조세목", "증감액", "변경사유"]
            ).reset_index(drop=True)
            disp_h_nos_all = [int(x) for x in pd.to_numeric(view_hist_all["No"], errors="coerce").dropna().tolist()]
            proj_opts_all = p_b_calc["과제/사업단명"].tolist() if not p_b_calc.empty else []

            edited_hist_all = st.data_editor(
                view_hist_all, num_rows="dynamic", use_container_width=True, hide_index=True,
                column_config={
                    "No": None,
                    "변경회차": st.column_config.SelectboxColumn("변경회차", options=CHANGE_ROUND_OPTS, default="1차"),
                    "과제/사업단명": st.column_config.SelectboxColumn("과제/사업단명", options=proj_opts_all),
                    "비목": st.column_config.SelectboxColumn("비목", options=get_bimok_list()),
                    "보조비목": st.column_config.SelectboxColumn("보조비목", options=all_bojo_bimoks),
                    "보조세목": st.column_config.SelectboxColumn("보조세목", options=all_bojo_semoks),
                    "증감액": st.column_config.NumberColumn("증감액(원) (+/-)", format="₩%,d", step=10000),
                    "변경사유": st.column_config.TextColumn("변경 사유")
                },
                key=f"editor_hist_all_{cur_b}_{active_year}"
            )
            if st.button("💾 전체 변경 이력 저장", key="btn_save_hist_all"):
                main_h = st.session_state["budget_history"].copy()
                edited_h_nos = pd.to_numeric(edited_hist_all.get("No", pd.Series(dtype=float)), errors="coerce")
                rem_h_nos = set(int(x) for x in edited_h_nos.dropna().tolist())
                del_h_nos = [n for n in disp_h_nos_all if n not in rem_h_nos]
                if del_h_nos:
                    main_h = main_h[~main_h["No"].isin(del_h_nos)].reset_index(drop=True)

                edited_hist_all_copy = edited_hist_all.copy()
                edited_hist_all_copy["사업명"] = cur_b
                edited_hist_all_copy["집행차수"] = selected_year_str
                edited_h_clean = clean_budget_history(edited_hist_all_copy, cur_b)

                m_no = safe_max_no(main_h)
                for idx, row in edited_h_clean.iterrows():
                    if row["No"] <= 0 or (row["No"] in main_h["No"].values and not (view_hist_all["No"] == row["No"]).any()):
                        m_no += 1
                        edited_h_clean.loc[idx, "No"] = m_no

                mask = (main_h["사업명"] == cur_b) & (main_h["집행차수"] == selected_year_str)
                st.session_state["budget_history"] = clean_budget_history(pd.concat([main_h[~mask], edited_h_clean], ignore_index=True), cur_b)
                save_and_sync_all("✅ 전체 예산 변경 이력이 저장되었습니다!")
                st.session_state.pop(f"editor_hist_all_{cur_b}_{active_year}", None)
                st.rerun()

    with tab4:
        p_opts = p_b_raw["과제/사업단명"].tolist() if not p_b_raw.empty else []
        if not p_opts:
            st.info("삭제할 과제가 없습니다.")
        else:
            del_target = st.selectbox("삭제할 과제 선택", p_opts, key="del_tab_select_p3")
            del_exp_flag = st.checkbox(f"해당 과제의 {selected_year_str} 세목 예산·변경이력·지출 내역 함께 삭제", value=True, key="del_tab_check_p3")
            del_confirm_p3 = st.checkbox("삭제 내용을 확인했습니다. (필수)", key="chk_del_proj_p3")
            if st.button(f"🔴 '{del_target}' 삭제 실행", disabled=not del_confirm_p3):
                main_p = st.session_state["budget_projects"]
                st.session_state["budget_projects"] = main_p[~((main_p["사업명"] == cur_b) & (main_p["집행차수"] == selected_year_str) & (main_p["과제/사업단명"] == del_target))]
                if del_exp_flag:
                    for key in ["expenses", "budget_details", "budget_history"]:
                        df_k = st.session_state[key]
                        st.session_state[key] = df_k[~((df_k["사업명"] == cur_b) & (df_k["집행차수"] == selected_year_str) & (df_k["과제/사업단명"] == del_target))]
                save_and_sync_all(f"🗑️ '{del_target}' 과제가 삭제되었습니다.")
                st.rerun()

# ----------------------------------------------------
# PAGE 4.5: 📑 보고용 집행 요약 리포트
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "📑 보고용 집행 요약 리포트":
    if render_executive_report is None:
        st.error("⚠️ 같은 폴더에 `report_view.py` 파일이 없습니다. `report_view.py`를 저장한 뒤 새로고침해 주세요.")
    else:
        render_executive_report(
            cur_b=cur_b,
            selected_year_str=selected_year_str,
            active_year=active_year,
            year_periods=YEAR_PERIODS,
            b_p_df=b_p_df,
            b_e_df=b_e_df,
            apply_bd_hist_fn=apply_budget_history,
            sort_by_master_fn=sort_by_master_categories,
            natural_sort_fn=natural_sort_key,
            safe_cols_fn=safe_get_columns,
            won_fn=won
        )

# ----------------------------------------------------
# PAGE 5: 🎯 성과지표 관리
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "🎯 성과지표 관리":
    st.markdown('<div class="sec-title">🎯 앵커 사업 성과지표(KPI) 통합 관리</div>', unsafe_allow_html=True)

    kpi_df = st.session_state["kpis"].copy()
    f_col1, f_col2 = st.columns([2, 1.2])
    with f_col1:
        unit_filter = st.selectbox("🏢 단위과제 필터", ["전체 단위과제"] + (kpi_df["단위과제"].unique().tolist() if not kpi_df.empty and "단위과제" in kpi_df.columns else []))
    with f_col2:
        gubun_filter = st.selectbox("🏷️ 지표 구분 필터", ["전체", "공통", "자율"])

    filtered_kpis = compute_kpi_achievement(kpi_df, active_year)
    if gubun_filter != "전체":
        filtered_kpis = filtered_kpis[filtered_kpis["지표구분"] == gubun_filter]
    if unit_filter != "전체 단위과제":
        filtered_kpis = filtered_kpis[filtered_kpis["단위과제"] == unit_filter]

    tot_cnt = len(filtered_kpis)
    valid_rates = filtered_kpis["달성률(%)"].dropna()
    avg_rate = round(valid_rates.mean(), 1) if not valid_rates.empty else 0.0

    render_metric_row([
        metric_card("📊", f"{selected_year_str} 평균 달성률", f"{avg_rate:.1f}%" if not valid_rates.empty else "미집계", f"총 {tot_cnt}개 지표", CNU_DARK),
        metric_card("🟢", "목표 달성 완료", f"{len(filtered_kpis[filtered_kpis['달성상태'] == '🟢 달성'])} 개", "100% 이상", CNU_PRIMARY),
        metric_card("🟡", "진행중", f"{len(filtered_kpis[filtered_kpis['달성상태'] == '🟡 진행중'])} 개", "80~99%", CNU_GOLD),
        metric_card("🔴", "목표 미달", f"{len(filtered_kpis[filtered_kpis['달성상태'] == '🔴 미달'])} 개", "80% 미만", CNU_DANGER),
        metric_card("⚪", "실적 미입력", f"{len(filtered_kpis[filtered_kpis['달성상태'] == '⚪ 미입력'])} 개", "", "#94A3B8"),
    ])

    st.divider()
    col_chart_l, col_chart_r = st.columns([1.35, 0.65])
    with col_chart_l:
        chart_tab1, chart_tab2 = st.tabs(["🎯 지표별 달성률", "📊 단위과제 평균 비교"])
        with chart_tab1:
            plot_src = filtered_kpis[filtered_kpis["달성률(%)"].notna()].copy()
            if not plot_src.empty:
                plot_src["지표라벨"] = plot_src.apply(lambda r: f"[{str(r['지표번호'])}] {str(r['지표명'])[:20]}{'…' if len(str(r['지표명'])) > 20 else ''}", axis=1)
                dup_mask = plot_src["지표라벨"].duplicated(keep=False)
                plot_src.loc[dup_mask, "지표라벨"] = plot_src.loc[dup_mask].apply(lambda r: f"{r['지표라벨']} (No.{int(r['No'])})", axis=1)
                plot_src["단위과제_약칭"] = plot_src["단위과제"].apply(lambda x: str(x)[:16] + "…" if len(str(x)) > 16 else str(x))
                fig_kpi_detail = px.bar(plot_src, y="지표라벨", x="달성률(%)", color="단위과제_약칭", orientation="h", text="달성률(%)", color_discrete_sequence=CNU_CHART_SEQ)
                fig_kpi_detail.update_traces(texttemplate="%{text:.1f}%", textposition="outside", cliponaxis=False)
                fig_kpi_detail.update_yaxes(categoryorder="array", categoryarray=plot_src["지표라벨"].tolist()[::-1])
                fig_kpi_detail.add_vline(x=100, line_dash="dash", line_color=CNU_DANGER, line_width=2, annotation_text="목표 100%", annotation_position="top")
                st.plotly_chart(style_fig(fig_kpi_detail, h=max(340, 28 * len(plot_src) + 120)), use_container_width=True)
            else:
                st.info(f"{selected_year_str}에 등록된 실적값이 아직 없습니다.")
        with chart_tab2:
            if not filtered_kpis.empty and "단위과제" in filtered_kpis.columns:
                unit_agg = filtered_kpis.groupby("단위과제", sort=False)["달성률(%)"].mean().reset_index()
                unit_agg["평균달성률(%)"] = unit_agg["달성률(%)"].fillna(0).round(1)
                unit_agg["단위과제_약칭"] = unit_agg["단위과제"].apply(lambda x: str(x)[:22] + "…" if len(str(x)) > 22 else str(x))
                if not unit_agg.empty and unit_agg["평균달성률(%)"].sum() > 0:
                    fig_kpi_bar = px.bar(unit_agg, x="단위과제_약칭", y="평균달성률(%)", text="평균달성률(%)", color="단위과제_약칭", color_discrete_sequence=CNU_CHART_SEQ)
                    fig_kpi_bar.update_traces(texttemplate="%{text:.1f}%", textposition="outside", cliponaxis=False)
                    fig_kpi_bar.add_hline(y=100, line_dash="dash", line_color=CNU_DANGER, line_width=2, annotation_text="목표 100%", annotation_position="top left")
                    st.plotly_chart(style_fig(fig_kpi_bar, h=360, showlegend=False), use_container_width=True)
                else:
                    st.info("집계된 달성률이 없습니다.")
    with col_chart_r:
        st.markdown(f"#### 🍰 {selected_year_str} 달성 분포")
        status_df = filtered_kpis["달성상태"].value_counts().reset_index()
        status_df.columns = ["달성상태", "수량"]
        fig_pie_status = px.pie(status_df, values="수량", names="달성상태", hole=0.52, color="달성상태", color_discrete_map={"🟢 달성": CNU_PRIMARY, "🟡 진행중": CNU_GOLD, "🔴 미달": CNU_DANGER, "⚪ 미입력": "#CBD5E1"})
        st.plotly_chart(style_fig(fig_pie_status, h=340), use_container_width=True)

    st.divider()
    kpi_tab1, kpi_tab2 = st.tabs(["📝 지표 총괄 목표 및 실적 입력", "🔍 지표별 상세 활동(증빙) 내역 관리"])

    with kpi_tab1:
        target_c, actual_c, conso_target_c, conso_actual_c = f"목푯값_{active_year}차", f"실적값_{active_year}차", f"컨소_목푯값_{active_year}차", f"컨소_실적값_{active_year}차"
        disp_cols = [c for c in ["No", "지표유형", "지표구분", "단위과제", "지표번호", "지표명", "단위", "가중치", "기준값", target_c, actual_c, "달성률(%)", "달성상태", "컨소_기준값", conso_target_c, conso_actual_c, "비고"] if c in filtered_kpis.columns]
        view_kpis = filtered_kpis[disp_cols].copy().reset_index(drop=True)
        displayed_kpi_nos = [int(x) for x in pd.to_numeric(view_kpis["No"], errors="coerce").dropna().tolist()]
        for c in view_kpis.columns:
            if c not in ["No", "달성률(%)"]:
                view_kpis[c] = view_kpis[c].apply(lambda x: "" if (pd.isna(x) or str(x).strip() in ["nan", "None"]) else str(x).strip())

        edited_kpi_df = st.data_editor(
            view_kpis, num_rows="dynamic", use_container_width=True, hide_index=True,
            column_config={"No": None, "지표유형": st.column_config.TextColumn("지표유형", disabled=True), "달성률(%)": st.column_config.NumberColumn("달성률(%)", format="%.1f%%", disabled=True), "달성상태": st.column_config.TextColumn("달성상태", disabled=True)},
            key=f"editor_kpis_v4_{active_year}_{gubun_filter}_{unit_filter}"
        )
        if st.button(f"💾 {selected_year_str} 성과지표 저장", key="btn_save_kpis_v4"):
            main_kpis = st.session_state["kpis"].copy()
            edited_no_series = pd.to_numeric(edited_kpi_df.get("No", pd.Series(dtype=float)), errors="coerce")
            remaining_nos = set(int(x) for x in edited_no_series.dropna().tolist())
            deleted_nos = [n for n in displayed_kpi_nos if n not in remaining_nos]
            if deleted_nos:
                main_kpis = main_kpis[~main_kpis["No"].isin(deleted_nos)].reset_index(drop=True)

            editable_cols = [c for c in edited_kpi_df.columns if c not in ["No", "지표유형", "달성률(%)", "달성상태"]]
            next_kpi_no = safe_max_no(main_kpis)
            for _, row in edited_kpi_df.iterrows():
                no_val = pd.to_numeric(pd.Series([row.get("No")]), errors="coerce").iloc[0]
                if pd.notna(no_val) and int(no_val) in main_kpis["No"].values:
                    match_idx = main_kpis[main_kpis["No"] == int(no_val)].index
                    if not match_idx.empty:
                        for col in editable_cols:
                            if col in main_kpis.columns:
                                main_kpis.loc[match_idx[0], col] = row[col]
                else:
                    if str(row.get("지표명", "")).strip() in ["", "nan", "None"]:
                        continue
                    next_kpi_no += 1
                    new_row = {c: row.get(c, "") for c in editable_cols if c in main_kpis.columns}
                    new_row["No"] = next_kpi_no
                    main_kpis = pd.concat([main_kpis, pd.DataFrame([new_row])], ignore_index=True)

            cleaned_kpis = clean_kpis(main_kpis)
            rolled = compute_kpi_achievement(cleaned_kpis, active_year)
            for sync_col in [actual_c, conso_actual_c]:
                if sync_col in rolled.columns and sync_col in cleaned_kpis.columns:
                    cleaned_kpis[sync_col] = cleaned_kpis["No"].map(dict(zip(rolled["No"], rolled[sync_col]))).fillna(cleaned_kpis[sync_col])

            st.session_state["kpis"] = cleaned_kpis
            save_and_sync_all(f"✅ {selected_year_str} 성과지표가 저장되었습니다!")
            st.session_state.pop(f"editor_kpis_v4_{active_year}_{gubun_filter}_{unit_filter}", None)
            st.rerun()

    with kpi_tab2:
        kpi_opts, kpi_name_mapping = [], {}
        for _, r in filtered_kpis.iterrows():
            opt_label = f"[{r['지표번호']}] {r['지표명']}"
            kpi_opts.append(opt_label)
            kpi_name_mapping[opt_label] = r["지표명"]

        if not kpi_opts:
            st.info("등록된 성과지표가 없습니다.")
        else:
            sel_kpi_label = st.selectbox("🎯 상세 내역을 관리할 지표 선택", options=kpi_opts, key=f"sel_kpi_det_{active_year}")
            sel_kpi_name = kpi_name_mapping[sel_kpi_label]
            kd_df = st.session_state["kpi_details"]
            cur_kd = kd_df[(kd_df["사업명"] == cur_b) & (kd_df["집행차수"] == selected_year_str) & (kd_df["지표명"] == sel_kpi_name)].copy()

            view_kd = safe_get_columns(cur_kd, ["No", "실적일자", "활동/상세내역", "상세실적값", "실적증빙/비고"]).reset_index(drop=True)
            view_kd["실적일자"] = pd.to_datetime(view_kd["실적일자"], errors="coerce").dt.date

            is_satisfaction = "만족도" in sel_kpi_name
            if is_satisfaction:
                valid_vals = pd.to_numeric(view_kd["상세실적값"], errors="coerce").dropna()
                agg_perf = valid_vals.mean() if not valid_vals.empty else 0.0
                st.info(f"📌 현재 등록된 상세 실적 누적 평균: **{agg_perf:,.2f}** (저장 시 총괄 실적표에 자동 반영)")
            else:
                agg_perf = pd.to_numeric(view_kd["상세실적값"], errors="coerce").fillna(0).sum()
                st.info(f"📌 현재 등록된 상세 실적 총합: **{agg_perf:,.1f}** (저장 시 총괄 실적표에 자동 반영)")

            disp_kd_nos = [int(x) for x in pd.to_numeric(view_kd["No"], errors="coerce").dropna().tolist()]
            edited_kd = st.data_editor(
                view_kd, num_rows="dynamic", use_container_width=True, hide_index=True,
                column_config={
                    "No": None,
                    "실적일자": st.column_config.DateColumn("실적일자", format="YYYY-MM-DD"),
                    "활동/상세내역": st.column_config.TextColumn("활동 및 상세내역"),
                    "상세실적값": st.column_config.NumberColumn("상세실적값(숫자)", default=0),
                    "실적증빙/비고": st.column_config.TextColumn("실적증빙 / 비고")
                },
                key=f"editor_kpi_det_{cur_b}_{sel_kpi_name}_{active_year}"
            )
            if st.button("💾 상세 내역 및 실적 자동 연동 저장", key="btn_save_kpi_det"):
                main_kd = st.session_state["kpi_details"].copy()
                edited_kd_nos = pd.to_numeric(edited_kd.get("No", pd.Series(dtype=float)), errors="coerce")
                rem_kd_nos = set(int(x) for x in edited_kd_nos.dropna().tolist())
                del_kd_nos = [n for n in disp_kd_nos if n not in rem_kd_nos]
                if del_kd_nos:
                    main_kd = main_kd[~main_kd["No"].isin(del_kd_nos)].reset_index(drop=True)

                edited_kd_copy = edited_kd.copy()
                edited_kd_copy["실적일자"] = pd.to_datetime(edited_kd_copy["실적일자"], errors="coerce").dt.strftime("%Y-%m-%d").fillna(str(datetime.now().date()))
                edited_kd_copy["사업명"] = cur_b
                edited_kd_copy["집행차수"] = selected_year_str
                unit_val = filtered_kpis[filtered_kpis["지표명"] == sel_kpi_name].iloc[0]["단위과제"] if not filtered_kpis[filtered_kpis["지표명"] == sel_kpi_name].empty else ""
                edited_kd_copy["단위과제"] = unit_val
                edited_kd_copy["지표명"] = sel_kpi_name
                edited_clean_kd = clean_kpi_details(edited_kd_copy, cur_b)

                m_no = safe_max_no(main_kd)
                for idx, row in edited_clean_kd.iterrows():
                    if row["No"] <= 0 or (row["No"] in main_kd["No"].values and not (view_kd["No"] == row["No"]).any()):
                        m_no += 1
                        edited_clean_kd.loc[idx, "No"] = m_no

                mask = (main_kd["사업명"] == cur_b) & (main_kd["집행차수"] == selected_year_str) & (main_kd["지표명"] == sel_kpi_name)
                st.session_state["kpi_details"] = clean_kpi_details(pd.concat([main_kd[~mask], edited_clean_kd], ignore_index=True), cur_b)

                if is_satisfaction:
                    valid_vals = pd.to_numeric(edited_clean_kd["상세실적값"], errors="coerce").dropna()
                    agg_val = round(valid_vals.mean(), 2) if not valid_vals.empty else 0.0
                else:
                    agg_val = pd.to_numeric(edited_clean_kd["상세실적값"], errors="coerce").fillna(0).sum()

                main_kpis = st.session_state["kpis"].copy()
                kpi_idx = main_kpis[main_kpis["지표명"] == sel_kpi_name].index
                if not kpi_idx.empty:
                    actual_col = f"실적값_{active_year}차"
                    main_kpis.loc[kpi_idx[0], actual_col] = str(int(agg_val)) if float(agg_val).is_integer() else str(agg_val)
                    cleaned_kpis = clean_kpis(main_kpis)
                    rolled = compute_kpi_achievement(cleaned_kpis, active_year)
                    if actual_col in rolled.columns:
                        cleaned_kpis[actual_col] = cleaned_kpis["No"].map(dict(zip(rolled["No"], rolled[actual_col]))).fillna(cleaned_kpis[actual_col])
                    st.session_state["kpis"] = cleaned_kpis

                save_and_sync_all(f"✅ '{sel_kpi_name}' 상세 내역 및 실적이 자동 연동 저장되었습니다!")
                st.session_state.pop(f"editor_kpi_det_{cur_b}_{sel_kpi_name}_{active_year}", None)
                st.rerun()

# ----------------------------------------------------
# PAGE H: 🏠 홈 · 한눈에 보기
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "🏠 홈 · 한눈에 보기":
    if render_home_dashboard is None:
        st.error("⚠️ 같은 폴더에 `home_dashboard.py` 파일이 없습니다.")
    else:
        _bd_all = apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
        _bd_cur = _bd_all[(_bd_all["사업명"] == cur_b) & (_bd_all["집행차수"] == selected_year_str)].copy()
        try:
            _kpi_now = compute_kpi_achievement(st.session_state["kpis"], active_year)
        except Exception:
            _kpi_now = None
        render_home_dashboard(cur_b, selected_year_str, active_year, YEAR_PERIODS.get(active_year, ""),
                              b_p_df, b_e_df, _bd_cur, _kpi_now, won, NAV_OPTIONS)

# ----------------------------------------------------
# PAGE S: 🧾 정산 점검 · 마감 (+ 국비/지방비 구분)
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "🧾 정산 점검 · 마감":
    _bd_all = apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
    _bd_cur = _bd_all[(_bd_all["사업명"] == cur_b) & (_bd_all["집행차수"] == selected_year_str)].copy()
    if render_settlement_center is None:
        st.error("⚠️ 같은 폴더에 `settlement_tools.py` 파일이 없습니다.")
    else:
        render_settlement_center(cur_b, selected_year_str, YEAR_PERIODS.get(active_year, ""),
                                 b_p_df, b_e_df, _bd_cur, won)
    if render_fund_split is not None:
        st.divider()
        render_fund_split(cur_b, selected_year_str, b_p_df, b_e_df, _bd_cur, won, auth_tools.is_admin())

# ----------------------------------------------------
# PAGE P: 🏢 전체 사업 정산 현황 (내가 볼 수 있는 모든 사업)
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "🏢 전체 사업 정산 현황":
    if render_portfolio_settlement is None:
        st.error("⚠️ 같은 폴더에 `portfolio_settlement.py` 파일이 없습니다.")
    else:
        _bd_all = apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
        _p_all = apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"])
        render_portfolio_settlement(
            st.session_state["businesses"], _p_all, st.session_state["expenses"], _bd_all,
            selected_year_str, YEAR_PERIODS.get(active_year, ""), won, auth_tools.is_admin())

# ----------------------------------------------------
# PAGE U: 👥 사용자 · 권한 관리 (관리자 전용)
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "👥 사용자 · 권한 관리":
    auth_tools.render_user_admin(st.session_state["businesses"]["사업명"].dropna().astype(str).tolist())


# ----------------------------------------------------
# PAGE 6: ⚙️ 기준표 · 백업/복원
# ----------------------------------------------------
elif st.session_state["menu_selection"] == "⚙️ 기준표 · 백업/복원":
    st.markdown('<div class="sec-title">⚙️ 공통 예산 세목 기준표 & 엑셀 백업/복원</div>', unsafe_allow_html=True)
    set_t1, set_t2 = st.tabs(["🏷️ 공통 예산 세목 기준표 설정", "📁 엑셀 내보내기 & 백업 복원"])

    with set_t1:
        view_cat_df = safe_get_columns(st.session_state["categories"], ["비목", "보조비목", "보조세목", "설명"]).reset_index(drop=True)
        col_tree, col_edit = st.columns([0.85, 1.15])
        with col_tree:
            st.markdown("###### 🌳 현재 비목 체계 미리보기")
            if not view_cat_df.empty:
                tree_cat_src = view_cat_df.copy()
                for c in ["비목", "보조비목", "보조세목"]:
                    tree_cat_src[c] = tree_cat_src[c].replace("", "(미지정)").fillna("(미지정)")
                tree_cat_src["cnt"] = 1
                fig_cat_tree = px.treemap(tree_cat_src, path=["비목", "보조비목", "보조세목"], values="cnt", color="비목", color_discrete_sequence=CNU_CHART_SEQ)
                fig_cat_tree.update_traces(hovertemplate="%{label}<extra></extra>")
                st.plotly_chart(style_fig(fig_cat_tree, h=380, showlegend=False), use_container_width=True)
        with col_edit:
            st.markdown("###### ✏️ 비목 체계 편집")
            edited_cat_df = st.data_editor(view_cat_df, num_rows="dynamic", use_container_width=True, hide_index=True, height=340, key="cat_editor_global_master")
            if st.button("💾 공통 비목 체계 저장", key="btn_save_categories"):
                st.session_state["categories"] = clean_categories(edited_cat_df)
                save_and_sync_all("✅ 공통 예산 세목 기준표가 저장되었습니다!")
                st.session_state.pop("cat_editor_global_master", None)
                st.rerun()

    with set_t2:
        col_exp1, col_exp2, col_imp = st.columns(3)
        with col_exp1:
            st.markdown(f"##### 📥 [{cur_b}] 엑셀 다운로드")
            buffer_b = io.BytesIO()
            with pd.ExcelWriter(buffer_b, engine="openpyxl") as writer:
                p_b = apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"])
                bd_b = apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"])
                p_b[p_b["사업명"] == cur_b].to_excel(writer, sheet_name="과제별_총예산", index=False)
                bd_b[bd_b["사업명"] == cur_b].to_excel(writer, sheet_name="세목별_예산편성", index=False)
                st.session_state["budget_history"][st.session_state["budget_history"]["사업명"] == cur_b].to_excel(writer, sheet_name="예산변경이력", index=False)
                st.session_state["expenses"][st.session_state["expenses"]["사업명"] == cur_b].to_excel(writer, sheet_name="지출내역", index=False)
                st.session_state["categories"].to_excel(writer, sheet_name="예산비목기준표", index=False)
                st.session_state["kpis"].to_excel(writer, sheet_name="성과지표_현황", index=False)
                st.session_state["kpi_details"][st.session_state["kpi_details"]["사업명"] == cur_b].to_excel(writer, sheet_name="성과지표_상세내역", index=False)
            st.download_button(
                label=f"⬇️ '{cur_b}' 백업 (.xlsx)",
                data=buffer_b.getvalue(),
                file_name=f"{cur_b}_예산_지출_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

        with col_exp2:
            st.markdown("##### 🌐 전체 사업 통합 엑셀 다운로드")
            buffer_all = io.BytesIO()
            with pd.ExcelWriter(buffer_all, engine="openpyxl") as writer:
                st.session_state["businesses"].to_excel(writer, sheet_name="사업목록_마스터", index=False)
                apply_budget_history_to_projects(st.session_state["budget_projects"], st.session_state["budget_history"]).to_excel(writer, sheet_name="전체_과제별_총예산", index=False)
                apply_budget_history(st.session_state["budget_details"], st.session_state["budget_history"]).to_excel(writer, sheet_name="전체_세목별_예산편성", index=False)
                st.session_state["budget_history"].to_excel(writer, sheet_name="전체_예산변경이력", index=False)
                st.session_state["expenses"].to_excel(writer, sheet_name="전체_지출내역", index=False)
                st.session_state["categories"].to_excel(writer, sheet_name="공통_예산비목기준표", index=False)
                st.session_state["kpis"].to_excel(writer, sheet_name="전체_성과지표_마스터", index=False)
                st.session_state["kpi_details"].to_excel(writer, sheet_name="전체_성과지표_상세내역", index=False)
            st.download_button(
                label="⬇️ 전체 사업 통합 백업 (.xlsx)",
                data=buffer_all.getvalue(),
                file_name=f"전남대앵커_전체사업통합_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

        with col_imp:
            st.markdown("##### 📤 전체 통합 백업 복원 (.xlsx)")
            up_file = st.file_uploader("전체 사업 통합 백업 엑셀 업로드", type=["xlsx"], key="restore_excel_uploader")
            if up_file is not None:
                try:
                    xl = pd.ExcelFile(up_file)
                    sheet_map = {
                        "사업목록_마스터": "businesses",
                        "전체_과제별_총예산": "budget_projects",
                        "전체_세목별_예산편성": "budget_details",
                        "전체_예산변경이력": "budget_history",
                        "전체_지출내역": "expenses",
                        "공통_예산비목기준표": "categories",
                        "전체_성과지표_마스터": "kpis",
                        "전체_성과지표_상세내역": "kpi_details",
                    }
                    matched = [s for s in xl.sheet_names if s in sheet_map]
                    if not matched:
                        st.error("인식 가능한 통합 백업 시트가 없습니다.")
                    else:
                        st.caption(f"인식된 시트 ({len(matched)}개): " + ", ".join(matched))
                        confirm_restore = st.checkbox("현재 데이터를 업로드한 백업으로 덮어씁니다.", key="chk_confirm_restore")
                        if st.button("🔄 백업 데이터 복원 실행", disabled=not confirm_restore, use_container_width=True):
                            for s_name in matched:
                                st.session_state[sheet_map[s_name]] = xl.parse(s_name)
                            save_and_sync_all("✅ 백업 파일에서 데이터가 성공적으로 복원되었습니다!")
                            st.rerun()
                except Exception as e:
                    st.error(f"파일 읽기 오류: {e}")