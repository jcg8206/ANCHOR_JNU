# -*- coding: utf-8 -*-
"""
home_dashboard.py  ―  🏠 홈 · 한눈에 보기 (경영진 / 담당자용 첫 화면)
=====================================================================
로그인 후 가장 먼저 보이는 화면입니다. 숫자를 하나하나 찾아다니지 않아도
"지금 무엇이 문제인지, 무엇을 먼저 해야 하는지"가 보이도록 만들었습니다.

[보여주는 것]
 1) 예산 4대 지표 + '예산 집행률 vs 기간 경과율' 비교 막대
 2) 🚨 알림 센터 : 초과·임박·저조·방치·정산 점검 중대 건을 우선순위로 정리
 3) 과제별 집행률 신호등 차트 / 월별 집행 추이 / 비목별 집행 표
 4) 연말 예상 집행률(지금까지의 속도로 계속 쓸 경우)
 5) 성과지표 달성률 요약 + 예산 집행률과의 격차

[필요한 파일] settlement_tools.py (같은 폴더)
"""
from datetime import date

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from settlement_tools import (
    CNU_DANGER, CNU_DARK, CNU_GOLD, CNU_PRIMARY, MONEY_FMT,
    SEV_HIGH, SEV_MID, STATUS_PENDING,
    build_closing_table, parse_period, prepare_expenses,
    run_settlement_checks, split_expenses,
)

# 바로가기 버튼에 쓸 메뉴 이름 (app.py 의 NAV_OPTIONS 와 글자가 똑같아야 합니다)
MENU_BUDGET = "💰 과제 및 예산 총괄 관리"
MENU_WORKSPACE = "💼 과제별 예산·지출 워크스페이스"
MENU_REPORT = "📑 보고용 집행 요약 리포트"
MENU_KPI = "🎯 성과지표 관리"
MENU_SETTLE = "🧾 정산 점검 · 마감"

LOW_GAP = 20        # 기간경과율보다 이만큼(%p) 낮으면 '저조'
NEAR_LIMIT = 85     # 이 % 이상이면 '임박'

LEVEL_STYLE = {
    0: ("#FEF2F2", "#DC2626", "🔴"),
    1: ("#FFFBEB", "#D97706", "🟠"),
    2: ("#EFF6FF", "#2563EB", "🔵"),
}


def _go_to(target):
    """버튼을 누르면 해당 메뉴로 이동 (사이드바 라디오 값도 같이 바꿔 줍니다)."""
    st.session_state["menu_selection"] = target
    st.session_state["menu_radio_input"] = target


def _status_of(rate, elapsed):
    if rate > 100:
        return "🔴 초과"
    if rate >= NEAR_LIMIT:
        return "🟠 임박"
    if elapsed >= 25 and rate < elapsed - LOW_GAP:
        return "🔵 저조"
    return "🟢 정상"


def _short(text, n=16):
    text = str(text)
    return text if len(text) <= n else text[:n] + "…"


def _kpi_summary(kpi_df):
    """성과지표 표(달성률(%) 컬럼 포함)에서 가중평균 등을 계산합니다."""
    if kpi_df is None or len(kpi_df) == 0 or "달성률(%)" not in kpi_df.columns:
        return None
    rate = pd.to_numeric(kpi_df["달성률(%)"], errors="coerce")
    ok = rate.notna()
    if ok.sum() == 0:
        return None
    if "가중치" in kpi_df.columns:
        w = pd.to_numeric(kpi_df["가중치"].astype(str).str.replace("%", "", regex=False), errors="coerce").fillna(0)
    else:
        w = pd.Series(0.0, index=kpi_df.index)
    ww = w[ok]
    wavg = float((rate[ok] * ww).sum() / ww.sum()) if ww.sum() > 0 else float(rate[ok].mean())
    states = kpi_df["달성상태"].astype(str) if "달성상태" in kpi_df.columns else pd.Series([], dtype=str)
    return {
        "wavg": wavg,
        "avg": float(rate[ok].mean()),
        "n_total": int(len(kpi_df)),
        "n_rated": int(ok.sum()),
        "n_low": int(states.str.contains("미달").sum()),
        "n_done": int((states.str.contains("달성") & ~states.str.contains("미달")).sum()),
    }


def render_home_dashboard(cur_b, selected_year_str, active_year, year_period,
                          b_p_df, b_e_df, bd_df, kpi_df, won_fn, nav_options):
    today = date.today()
    start, end = parse_period(year_period)
    total_days = max((end - start).days, 1)
    elapsed = float(min(max((today - start).days / total_days * 100, 0), 100))

    # ---------- 상단 배너 ----------
    st.markdown(
        f"""
        <div style="background:linear-gradient(135deg,{CNU_DARK} 0%,{CNU_PRIMARY} 100%);color:#fff;
                    padding:18px 22px;border-radius:14px;margin-bottom:14px;">
            <div style="font-size:12px;opacity:.85;font-weight:700;">🏠 홈 · 한눈에 보기</div>
            <div style="font-size:20px;font-weight:800;margin-top:2px;">{cur_b} · {selected_year_str}</div>
            <div style="font-size:12px;opacity:.9;margin-top:4px;">
                기준일 {today:%Y.%m.%d.} &nbsp;|&nbsp; 차수 기간 {start:%Y.%m.%d.} ~ {end:%Y.%m.%d.}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    proj = build_closing_table(b_p_df, b_e_df)
    if proj.empty:
        st.info("아직 등록된 과제가 없습니다. 왼쪽 메뉴 [💰 과제 및 예산 총괄 관리]에서 과제를 먼저 등록해 주세요.")
        return

    # ---------- 계산 ----------
    proj["총가용예산"] = proj["당해배정액"] + proj["이월금"]
    proj["총지출"] = proj["당해지출"] + proj["이월지출"]
    proj["잔액"] = proj["총가용예산"] - proj["총지출"]
    proj["실질잔액"] = proj["잔액"] - proj["품의중"]
    proj["집행률(%)"] = np.where(proj["총가용예산"] > 0, (proj["총지출"] / proj["총가용예산"] * 100).round(1), 0.0)
    proj["상태"] = proj.apply(lambda r: _status_of(r["집행률(%)"], elapsed) if r["총가용예산"] > 0 else "⚪ 예산없음", axis=1)

    tot_budget = int(proj["총가용예산"].sum())
    tot_spent = int(proj["총지출"].sum())
    tot_bal = tot_budget - tot_spent
    tot_planned = int(proj["품의중"].sum())
    tot_rate = (tot_spent / tot_budget * 100) if tot_budget > 0 else 0.0

    df_all = prepare_expenses(b_e_df)
    valid, planned = split_expenses(df_all)
    pend = df_all[df_all["지급상태"].isin(STATUS_PENDING)]

    # ---------- 1) 4대 지표 ----------
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("총 가용예산", won_fn(tot_budget), f"당해 {won_fn(int(proj['당해배정액'].sum()))}")
    c2.metric("총 지출액", won_fn(tot_spent), f"이월금 지출 {won_fn(int(proj['이월지출'].sum()))}")
    c3.metric("남은 잔액", won_fn(tot_bal), f"품의중 {won_fn(tot_planned)} 반영 시 {won_fn(tot_bal - tot_planned)}")
    c4.metric("통합 집행률", f"{tot_rate:.1f}%", f"기간경과 {elapsed:.0f}% 대비 {tot_rate - elapsed:+.1f}%p")

    p1, p2 = st.columns(2)
    with p1:
        st.caption(f"💸 예산 집행률 {tot_rate:.1f}%")
        st.progress(float(min(max(tot_rate, 0), 100) / 100))
    with p2:
        st.caption(f"⏳ 기간 경과율 {elapsed:.1f}%")
        st.progress(float(elapsed / 100))

    # ---------- 2) 알림 센터 ----------
    checks = run_settlement_checks(b_e_df, bd_df=bd_df, period=(start, end))
    n_high = int((checks["심각도"] == SEV_HIGH).sum())
    n_mid = int((checks["심각도"] == SEV_MID).sum())

    alerts = []  # (우선순위 0~2, 문구)
    for _, r in proj.iterrows():
        nm = f"[{r['과제코드']}] {r['과제/사업단명']}" if r["과제코드"] else r["과제/사업단명"]
        if r["총가용예산"] <= 0:
            continue
        if r["집행률(%)"] > 100:
            alerts.append((0, f"**{nm}** 예산 초과 — 집행률 {r['집행률(%)']:.1f}% (전용·증액 필요)"))
        elif r["실질잔액"] < 0:
            alerts.append((0, f"**{nm}** 품의중 {won_fn(int(r['품의중']))}까지 반영하면 {won_fn(abs(int(r['실질잔액'])))} 부족"))
        elif r["집행률(%)"] >= NEAR_LIMIT:
            alerts.append((1, f"**{nm}** 집행 임박 — 집행률 {r['집행률(%)']:.1f}% (잔액 {won_fn(int(r['잔액']))})"))
        elif elapsed >= 25 and r["집행률(%)"] < elapsed - LOW_GAP:
            alerts.append((2, f"**{nm}** 집행 저조 — 기간경과 {elapsed:.0f}% 대비 집행률 {r['집행률(%)']:.1f}%"))
        if r["이월금"] > 0 and r["이월잔액"] > 0 and elapsed >= 50:
            alerts.append((1, f"**{nm}** 전년 이월금 {won_fn(int(r['이월잔액']))} 미소진 — 이월금 먼저 집행 검토"))
    if len(pend):
        alerts.append((1, f"결재대기·보완요청 **{len(pend)}건** ({won_fn(int(pend['지출액'].sum()))}) 진행 중"))
    if n_high:
        alerts.append((0, f"정산 점검 **중대 {n_high}건** 발견 — [🧾 정산 점검 · 마감]에서 확인하세요"))
    if n_mid:
        alerts.append((1, f"정산 점검 **확인 필요 {n_mid}건** 있음"))
    alerts.sort(key=lambda x: x[0])

    st.markdown("##### 🚨 알림 센터 (위에서부터 먼저 처리하세요)")
    if not alerts:
        st.success("✅ 지금 처리할 긴급 알림이 없습니다.")
    else:
        def _box(level, text):
            bg, bd, icon = LEVEL_STYLE[level]
            return (f'<div style="background:{bg};border-left:5px solid {bd};border-radius:8px;'
                    f'padding:8px 12px;margin-bottom:6px;font-size:13px;">{icon} {text}</div>')
        for lv, tx in alerts[:6]:
            st.markdown(_box(lv, tx), unsafe_allow_html=True)
        if len(alerts) > 6:
            with st.expander(f"알림 {len(alerts) - 6}건 더 보기"):
                for lv, tx in alerts[6:]:
                    st.markdown(_box(lv, tx), unsafe_allow_html=True)

    st.markdown("###### ⚡ 바로가기")
    shortcuts = [(MENU_SETTLE, "🧾 정산 점검"), (MENU_WORKSPACE, "💼 지출 입력"),
                 (MENU_BUDGET, "💰 예산 관리"), (MENU_KPI, "🎯 성과 입력"), (MENU_REPORT, "📑 보고서")]
    shortcuts = [(t, lab) for t, lab in shortcuts if t in nav_options]
    if shortcuts:
        cols = st.columns(len(shortcuts))
        for i, (target, label) in enumerate(shortcuts):
            cols[i].button(label, key=f"home_go_{i}", on_click=_go_to, args=(target,), use_container_width=True)

    st.divider()

    # ---------- 3) 차트 / 표 ----------
    tab_a, tab_b, tab_c = st.tabs(["📊 과제별 집행 신호등", "📈 월별 집행 추이", "🏷️ 비목별 집행"])

    with tab_a:
        chart = proj[proj["총가용예산"] > 0].copy()
        if chart.empty:
            st.info("예산이 편성된 과제가 없습니다.")
        else:
            chart["과제명"] = chart.apply(lambda r: f"{r['과제코드']} {_short(r['과제/사업단명'])}".strip(), axis=1)
            chart = chart.sort_values("집행률(%)")
            fig = px.bar(
                chart, x="집행률(%)", y="과제명", orientation="h", color="상태", text="집행률(%)",
                color_discrete_map={"🔴 초과": CNU_DANGER, "🟠 임박": "#D97706", "🔵 저조": "#2563EB", "🟢 정상": CNU_PRIMARY},
            )
            fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside", cliponaxis=False)
            fig.add_vline(x=elapsed, line_dash="dash", line_color=CNU_GOLD, line_width=2,
                          annotation_text=f"기간경과 {elapsed:.0f}%", annotation_position="top")
            fig.update_layout(height=max(320, 36 * len(chart) + 120), margin=dict(l=10, r=30, t=40, b=10),
                              plot_bgcolor="white", legend_title_text="상태", yaxis_title=None)
            fig.update_xaxes(range=[0, max(110, float(chart["집행률(%)"].max()) + 15)])
            st.plotly_chart(fig, use_container_width=True)
            st.caption("점선(노란색) = 오늘까지 지나간 사업기간 비율. 막대가 점선보다 많이 짧으면 집행 저조, 100%를 넘으면 초과입니다.")
            show = proj[["과제코드", "과제/사업단명", "책임자", "총가용예산", "총지출", "잔액", "품의중", "집행률(%)", "상태"]]
            st.dataframe(
                show, use_container_width=True, hide_index=True,
                column_config={
                    "총가용예산": st.column_config.NumberColumn("가용예산", format=MONEY_FMT),
                    "총지출": st.column_config.NumberColumn("지출액", format=MONEY_FMT),
                    "잔액": st.column_config.NumberColumn("잔액", format=MONEY_FMT),
                    "품의중": st.column_config.NumberColumn("품의중", format=MONEY_FMT),
                    "집행률(%)": st.column_config.ProgressColumn("집행률", min_value=0, max_value=100, format="%.1f%%"),
                },
            )

    with tab_b:
        mv = valid[valid["_dt"].notna()].copy()
        if mv.empty:
            st.info("날짜가 입력된 지출이 없습니다.")
        else:
            mv["월"] = mv["_dt"].dt.to_period("M").astype(str)
            monthly = mv.groupby("월", as_index=False)["지출액"].sum()
            monthly["누적"] = monthly["지출액"].cumsum()
            fig2 = make_subplots(specs=[[{"secondary_y": True}]])
            fig2.add_trace(go.Bar(x=monthly["월"], y=monthly["지출액"], name="월 지출", marker_color=CNU_PRIMARY), secondary_y=False)
            fig2.add_trace(go.Scatter(x=monthly["월"], y=monthly["누적"], name="누적 지출", mode="lines+markers",
                                      line=dict(color=CNU_GOLD, width=3)), secondary_y=True)
            if tot_budget > 0:
                fig2.add_hline(y=tot_budget, line_dash="dash", line_color=CNU_DANGER, secondary_y=True,
                               annotation_text="총 가용예산", annotation_position="top left")
            fig2.update_layout(height=380, margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor="white",
                               legend=dict(orientation="h", y=1.1))
            fig2.update_yaxes(title_text="월 지출(원)", tickformat=",", secondary_y=False)
            fig2.update_yaxes(title_text="누적 지출(원)", tickformat=",", secondary_y=True)
            st.plotly_chart(fig2, use_container_width=True)

        # 연말 예상
        months_elapsed = max((min(today, end) - start).days / 30.4, 0.5)
        months_left = max((end - today).days / 30.4, 0.0)
        burn = tot_spent / months_elapsed if months_elapsed > 0 else 0
        expected = tot_spent + burn * months_left
        exp_rate = (expected / tot_budget * 100) if tot_budget > 0 else 0.0
        st.markdown("##### 🔮 지금 속도로 계속 쓴다면?")
        f1, f2, f3 = st.columns(3)
        f1.metric("월평균 지출", won_fn(int(burn)))
        f2.metric("남은 기간", f"{months_left:.1f}개월")
        f3.metric("차수 말 예상 집행률", f"{exp_rate:.1f}%")
        if today < start:
            st.caption("아직 이 차수가 시작되지 않아 예측하지 않습니다.")
        elif exp_rate < 90:
            st.warning(f"⚠️ 이 속도라면 예산 {won_fn(int(max(tot_budget - expected, 0)))} 가량이 남을 수 있습니다. 집행 계획을 점검하세요.")
        elif exp_rate > 100:
            st.error(f"🚫 이 속도라면 예산을 {won_fn(int(expected - tot_budget))} 초과할 수 있습니다.")
        else:
            st.success("✅ 현재 속도라면 계획 범위 안에서 마무리될 것으로 예상됩니다.")
        st.caption("※ 단순 평균 기반 예측입니다. 방학·행사 등 계절 요인은 반영되지 않습니다.")

    with tab_c:
        if valid.empty and (bd_df is None or len(bd_df) == 0):
            st.info("비목별로 보여줄 데이터가 없습니다.")
        else:
            spent_b = valid.groupby("비목")["지출액"].sum() if len(valid) else pd.Series(dtype="int64")
            if bd_df is not None and len(bd_df):
                b = bd_df.copy()
                for c in ["최초배정액", "예산증감액", "이월금"]:
                    b[c] = pd.to_numeric(b[c], errors="coerce").fillna(0) if c in b.columns else 0
                avail_b = (b["최초배정액"] + b["예산증감액"] + b["이월금"]).groupby(b["비목"].astype(str)).sum()
            else:
                avail_b = pd.Series(dtype="int64")
            cat = pd.DataFrame({"가용예산": avail_b, "지출액": spent_b}).fillna(0).astype("int64")
            cat.index.name = "비목"
            cat = cat.reset_index()
            cat["잔액"] = cat["가용예산"] - cat["지출액"]
            cat["집행률(%)"] = np.where(cat["가용예산"] > 0, (cat["지출액"] / cat["가용예산"] * 100).round(1), 0.0)
            st.dataframe(
                cat, use_container_width=True, hide_index=True,
                column_config={
                    "가용예산": st.column_config.NumberColumn("가용예산", format=MONEY_FMT),
                    "지출액": st.column_config.NumberColumn("지출액", format=MONEY_FMT),
                    "잔액": st.column_config.NumberColumn("잔액", format=MONEY_FMT),
                    "집행률(%)": st.column_config.ProgressColumn("집행률", min_value=0, max_value=100, format="%.1f%%"),
                },
            )

    # ---------- 4) 성과 요약 ----------
    st.divider()
    st.markdown("##### 🎯 성과지표 달성 현황")
    ks = _kpi_summary(kpi_df)
    if ks is None:
        st.info("아직 집계된 성과지표 달성률이 없습니다. [🎯 성과지표 관리]에서 실적을 입력해 주세요.")
    else:
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("달성률 (가중평균)", f"{ks['wavg']:.1f}%", f"단순평균 {ks['avg']:.1f}%")
        k2.metric("집계된 지표", f"{ks['n_rated']} / {ks['n_total']}개")
        k3.metric("🟢 달성 지표", f"{ks['n_done']}개")
        k4.metric("🔴 미달 지표", f"{ks['n_low']}개")
        gap = tot_rate - ks["wavg"]
        if gap >= 20:
            st.warning(f"⚠️ 예산 집행률({tot_rate:.1f}%)이 성과 달성률({ks['wavg']:.1f}%)보다 {gap:.1f}%p 앞서 있습니다. 성과 실적 입력이 늦었는지, 집행이 성과로 이어지는지 점검하세요.")
        elif gap <= -20:
            st.info(f"ℹ️ 성과 달성률({ks['wavg']:.1f}%)이 예산 집행률({tot_rate:.1f}%)보다 높습니다. 집행이 부족하지 않은지 확인하세요.")
        else:
            st.success("✅ 예산 집행과 성과 달성이 비슷한 속도로 진행되고 있습니다.")
        st.caption("※ 달성률은 지표 목표 대비 실적이며, 가중치가 있으면 가중평균으로 계산합니다.")