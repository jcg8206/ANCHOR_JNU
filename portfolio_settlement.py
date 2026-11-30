# -*- coding: utf-8 -*-
"""
portfolio_settlement.py  ―  전체 사업 정산 현황 + 국비/지방비 구분
=====================================================================
[하는 일]
 1) render_portfolio_settlement : 내가 볼 수 있는 모든 관리사업을 한 화면에서 정산
      · 사업별 요약표(가용예산·지출·잔액·집행률 + 국비/지방비) + 합계
      · 과제별 상세 / 정산 점검 결과(중대·확인필요) / 엑셀 저장
 2) render_fund_split : 사업 하나의 정산 화면 아래에 붙이는 국비/지방비 구분표(과제별·비목별)

[국비/지방비 계산 방식]
  · 비율(기본 국비 70% : 지방비 30%)을 금액에 곱해서 자동 계산합니다. 사업별로 다른 비율도 가능합니다.
  · 국비 = (금액 × 국비비율) 반올림, 지방비 = 금액 − 국비  → 두 값을 더하면 항상 원래 금액과 같습니다.
  · 표의 합계는 '행별 계산 값의 합'입니다. (원 단위 반올림 때문에 전체 금액에 비율을 곱한 값과 몇 원 다를 수 있음)
  · 비율은 fund_ratio.json 에 저장됩니다. (관리자만 변경)
  · 실제 지출을 건별로 국비/지방비에 따로 집행하는 구조라면 이 계산은 '배분 기준'일 뿐입니다.

[필요한 파일] settlement_tools.py (같은 폴더)
"""
import io
import json
import os

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

try:
    from settlement_tools import (
        MONEY_FMT, SEV_HIGH, SEV_MID, build_closing_table, parse_period,
        prepare_expenses, run_settlement_checks, split_expenses,
    )
    _TOOLS_OK = True
except ImportError:
    _TOOLS_OK = False
    MONEY_FMT = "localized"

RATIO_FILE = "fund_ratio.json"
DEFAULT_NATIONAL = 70.0

BASE_COLS = ["가용예산", "지출액", "잔액", "품의중"]
SPLIT_ORDER = ["가용예산", "지출액", "잔액", "품의중"]


# ─────────────────────────────────────────────
# 비율 저장/불러오기
# ─────────────────────────────────────────────
def _clamp(v):
    return float(min(max(float(v), 0.0), 100.0))


def load_ratios():
    out = {"default": DEFAULT_NATIONAL, "businesses": {}}
    try:
        with open(RATIO_FILE, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        out["default"] = _clamp(d.get("default", DEFAULT_NATIONAL))
        out["businesses"] = {str(k): _clamp(v) for k, v in (d.get("businesses") or {}).items()}
    except Exception:
        pass
    return out


def save_ratios(d):
    clean = {"default": _clamp(d.get("default", DEFAULT_NATIONAL)),
             "businesses": {str(k): _clamp(v) for k, v in (d.get("businesses") or {}).items()}}
    tmp = RATIO_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, RATIO_FILE)


def national_pct(ratios, name):
    return float(ratios["businesses"].get(str(name), ratios["default"]))


def rename_business(old, new):
    try:   # 확인 완료 기록도 새 사업명으로 옮김
        from settlement_tools import rename_review_business
        rename_review_business(old, new)
    except Exception:
        pass
    r = load_ratios()
    if old in r["businesses"]:
        r["businesses"][new] = r["businesses"].pop(old)
        save_ratios(r)


# ─────────────────────────────────────────────
# 계산 도우미
# ─────────────────────────────────────────────
def split_series(s, pct):
    """금액 열을 (국비, 지방비) 두 열로 나눕니다. 국비+지방비 = 원래 금액."""
    base = pd.to_numeric(s, errors="coerce").fillna(0).round().astype("int64")
    nat = np.floor(base.astype("float64") * float(pct) / 100.0 + 0.5).astype("int64")
    return nat, base - nat


def with_split(df, pct, cols=BASE_COLS):
    out = df.copy()
    for c in cols:
        if c in out.columns:
            n, l = split_series(out[c], pct)
            out["국비 " + c] = n
            out["지방비 " + c] = l
    return out


def _sel(df, name, year):
    if df is None:
        return pd.DataFrame()
    if not isinstance(df, pd.DataFrame) or "사업명" not in df.columns:
        return df.iloc[0:0].copy() if isinstance(df, pd.DataFrame) else pd.DataFrame()
    m = (df["사업명"] == name)
    if "집행차수" in df.columns:
        m = m & (df["집행차수"] == year)
    return df[m].copy()


def _num(s):
    return pd.to_numeric(s, errors="coerce").fillna(0)


def prepare_projects(p, e):
    """과제별 마감표(build_closing_table)에 가용예산·지출·잔액·집행률을 붙입니다."""
    if p is None or len(p) == 0:
        return pd.DataFrame()
    if e is not None and len(e) and "재원구분" not in e.columns:
        e = e.copy()
        e["재원구분"] = "당해 배정액"
    proj = build_closing_table(p, e if e is not None else pd.DataFrame())
    if proj is None or proj.empty:
        return pd.DataFrame()
    proj = proj.copy()
    proj["가용예산"] = (_num(proj["당해배정액"]) + _num(proj["이월금"])).astype("int64")
    proj["지출액"] = (_num(proj["당해지출"]) + _num(proj["이월지출"])).astype("int64")
    proj["품의중"] = _num(proj["품의중"]).astype("int64")
    proj["잔액"] = proj["가용예산"] - proj["지출액"]
    proj["집행률(%)"] = np.where(proj["가용예산"] > 0, (proj["지출액"] / proj["가용예산"].where(proj["가용예산"] > 0, 1) * 100).round(1), 0.0)
    return proj


def category_table(valid, bd_df, pct):
    """비목별 가용예산·지출·잔액 + 국비/지방비."""
    spent = valid.groupby("비목")["지출액"].sum() if valid is not None and len(valid) else pd.Series(dtype="int64")
    if bd_df is not None and len(bd_df):
        b = bd_df.copy()
        for c in ["최초배정액", "예산증감액", "이월금"]:
            b[c] = pd.to_numeric(b[c], errors="coerce").fillna(0) if c in b.columns else 0
        avail = (b["최초배정액"] + b["예산증감액"] + b["이월금"]).groupby(b["비목"].astype(str)).sum()
    else:
        avail = pd.Series(dtype="int64")
    cat = pd.DataFrame({"가용예산": avail, "지출액": spent}).fillna(0).astype("int64")
    cat.index.name = "비목"
    cat = cat.reset_index()
    cat["잔액"] = cat["가용예산"] - cat["지출액"]
    cat["집행률(%)"] = np.where(cat["가용예산"] > 0, (cat["지출액"] / cat["가용예산"].where(cat["가용예산"] > 0, 1) * 100).round(1), 0.0)
    return with_split(cat, pct, ["가용예산", "지출액", "잔액"])


def _valid_expenses(e):
    if e is None or len(e) == 0:
        return pd.DataFrame()
    try:
        valid, _planned = split_expenses(prepare_expenses(e))
        return valid
    except Exception:
        return pd.DataFrame()


def _split_cols(base_cols):
    out = []
    for c in base_cols:
        out += ["국비 " + c, "지방비 " + c]
    return out


def _money_cfg(cols):
    return {c: st.column_config.NumberColumn(c, format=MONEY_FMT) for c in cols}


def _excel_bytes(sheets):
    buf = io.BytesIO()
    last = None
    for engine in ("openpyxl", "xlsxwriter"):
        try:
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine=engine) as xw:
                for name, df in sheets.items():
                    df.to_excel(xw, sheet_name=str(name)[:31].replace("/", "-").replace("\\", "-").replace("[", "(").replace("]", ")").replace(":", "-").replace("*", "").replace("?", ""), index=False)
            return buf.getvalue()
        except Exception as ex:
            last = ex
    raise last


# ─────────────────────────────────────────────
# 여러 사업 한꺼번에 계산
# ─────────────────────────────────────────────
def collect(businesses_df, all_p, all_e, all_bd, year_str, year_period, ratios, run_checks=True):
    try:
        period = parse_period(year_period)
    except Exception:
        period = None
    summary, projects, cats, checks, errors = [], [], {}, {}, []
    for _, b in businesses_df.iterrows():
        nm = str(b.get("사업명", "") or "").strip()
        if not nm:
            continue
        code = b.get("사업코드", "")
        code = "" if pd.isna(code) else str(code).strip()
        pct = national_pct(ratios, nm)
        p = _sel(all_p, nm, year_str)
        e = _sel(all_e, nm, year_str)
        bd = _sel(all_bd, nm, year_str)
        try:
            proj = prepare_projects(p, e)
        except Exception as ex:
            proj = pd.DataFrame()
            errors.append(f"[{nm}] 과제 집계 오류: {ex}")
        row = {"사업코드": code, "사업명": nm, "국비비율(%)": pct, "가용예산": 0, "지출액": 0, "품의중": 0, "잔액": 0,
               "집행률(%)": 0.0}
        for c in _split_cols(BASE_COLS):
            row[c] = 0
        if not proj.empty:
            sp = with_split(proj, pct)
            sp.insert(0, "사업명", nm)
            sp.insert(0, "사업코드", code)
            projects.append(sp)
            for c in BASE_COLS + _split_cols(BASE_COLS):
                row[c] = int(sp[c].sum())
            row["집행률(%)"] = round(row["지출액"] / row["가용예산"] * 100, 1) if row["가용예산"] > 0 else 0.0
        valid = _valid_expenses(e)
        cats[nm] = category_table(valid, bd, pct)
        n_high = n_mid = 0
        chk = pd.DataFrame()
        if run_checks and period is not None and len(e):
            try:
                chk = run_settlement_checks(e, bd_df=bd, period=period)
                try:   # 담당자가 '확인 완료'한 건은 건수에서 제외
                    from settlement_tools import apply_reviews
                    chk, _done = apply_reviews(chk, nm)
                except Exception:
                    pass
                if chk is not None and len(chk) and "심각도" in chk.columns:
                    n_high = int((chk["심각도"] == SEV_HIGH).sum())
                    n_mid = int((chk["심각도"] == SEV_MID).sum())
            except Exception as ex:
                errors.append(f"[{nm}] 점검 오류: {ex}")
        row["점검 중대"] = n_high
        row["점검 확인필요"] = n_mid
        checks[nm] = chk
        summary.append(row)
    summ = pd.DataFrame(summary)
    proj_all = pd.concat(projects, ignore_index=True) if projects else pd.DataFrame()
    return summ, proj_all, cats, checks, errors


def _total_row(summ):
    tot = {"사업코드": "", "사업명": "합계", "국비비율(%)": np.nan}
    for c in BASE_COLS + _split_cols(BASE_COLS) + ["점검 중대", "점검 확인필요"]:
        tot[c] = int(summ[c].sum())
    tot["집행률(%)"] = round(tot["지출액"] / tot["가용예산"] * 100, 1) if tot["가용예산"] > 0 else 0.0
    return tot


def _ratio_editor(names, ratios, editable):
    with st.expander("⚙️ 국비 · 지방비 비율 설정", expanded=False):
        c1, c2 = st.columns([1, 3])
        default_in = c1.number_input("기본 국비 비율(%)", min_value=0.0, max_value=100.0,
                                     value=float(ratios["default"]), step=1.0,
                                     disabled=not editable, key="fund_default_pct")
        c2.caption(f"지방비 = 100 − 국비 (기본 국비 {default_in:g}% : 지방비 {100 - default_in:g}%). "
                   "사업마다 다르면 아래 표에 입력하세요. 비워 두면 기본 비율이 적용됩니다.")
        table = pd.DataFrame({"사업명": list(names),
                              "국비 비율(%)": [ratios["businesses"].get(n, np.nan) for n in names]})
        edited = st.data_editor(
            table, hide_index=True, use_container_width=True, key="fund_ratio_editor",
            disabled=True if not editable else ["사업명"],
            column_config={"국비 비율(%)": st.column_config.NumberColumn("국비 비율(%)", min_value=0.0, max_value=100.0, step=1.0)},
        )
        if editable:
            if st.button("💾 비율 저장", key="fund_ratio_save"):
                new = {"default": float(default_in), "businesses": {}}
                for _, r in edited.iterrows():
                    v = r["국비 비율(%)"]
                    if pd.notna(v):
                        new["businesses"][str(r["사업명"])] = float(v)
                save_ratios(new)
                try:
                    st.toast("✅ 국비·지방비 비율이 저장되었습니다.")
                except Exception:
                    pass
                st.rerun()
        else:
            st.caption("🔒 비율은 관리자만 바꿀 수 있습니다.")


# ─────────────────────────────────────────────
# 화면 1) 전체 사업 정산 현황
# ─────────────────────────────────────────────
def render_portfolio_settlement(businesses_df, all_p, all_e, all_bd, selected_year_str,
                                year_period, won_fn, is_admin=False):
    st.markdown('<div class="sec-title">🏢 전체 사업 정산 현황 (국비 · 지방비 구분)</div>', unsafe_allow_html=True)
    if not _TOOLS_OK:
        st.error("⚠️ 같은 폴더에 `settlement_tools.py` 파일이 없습니다.")
        return
    if businesses_df is None or len(businesses_df) == 0:
        st.info("볼 수 있는 사업이 없습니다.")
        return

    ratios = load_ratios()
    names = [str(n) for n in businesses_df["사업명"].dropna().tolist()]
    st.caption(f"📅 {selected_year_str} 기준 · 사이드바에서 차수를 바꾸면 다른 차수의 정산 현황을 볼 수 있습니다.")
    _ratio_editor(names, ratios, is_admin)

    with st.spinner("전체 사업을 집계하는 중..."):
        summ, proj_all, cats, checks, errors = collect(
            businesses_df, all_p, all_e, all_bd, selected_year_str, year_period, ratios)
    for msg in errors[:5]:
        st.warning(msg)
    if summ.empty:
        st.info("집계할 사업이 없습니다.")
        return

    tot = _total_row(summ)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("총 가용예산", won_fn(tot["가용예산"]), f"국비 {won_fn(tot['국비 가용예산'])}")
    m2.metric("총 지출", won_fn(tot["지출액"]), f"집행률 {tot['집행률(%)']:.1f}%")
    m3.metric("국비 지출", won_fn(tot["국비 지출액"]), f"국비 잔액 {won_fn(tot['국비 잔액'])}")
    m4.metric("지방비 지출", won_fn(tot["지방비 지출액"]), f"지방비 잔액 {won_fn(tot['지방비 잔액'])}")
    if tot["점검 중대"]:
        st.error(f"🔴 정산 점검 중대 {tot['점검 중대']}건이 있습니다. 아래 [정산 점검 결과] 탭에서 사업별로 확인하세요.")

    t1, t2, t3, t4 = st.tabs(["📋 사업별 요약", "🔍 과제별 상세", "🚦 정산 점검 결과", "📥 엑셀 저장"])

    sum_cols = (["사업코드", "사업명", "국비비율(%)", "가용예산", "지출액", "품의중", "잔액", "집행률(%)"]
                + _split_cols(["가용예산", "지출액", "잔액"]) + ["점검 중대", "점검 확인필요"])
    shown = pd.concat([summ, pd.DataFrame([tot])], ignore_index=True)[sum_cols]

    with t1:
        cfg = _money_cfg(["가용예산", "지출액", "품의중", "잔액"] + _split_cols(["가용예산", "지출액", "잔액"]))
        cfg["집행률(%)"] = st.column_config.NumberColumn("집행률(%)", format="%.1f%%")
        cfg["국비비율(%)"] = st.column_config.NumberColumn("국비비율(%)", format="%.0f%%")
        st.dataframe(shown, use_container_width=True, hide_index=True, column_config=cfg)
        st.caption("합계는 사업별 값의 합입니다. 국비·지방비는 과제별로 비율을 적용해 반올림한 값을 더한 것입니다.")
        fig = go.Figure()
        fig.add_bar(y=summ["사업명"], x=summ["국비 지출액"], name="국비 지출", orientation="h", marker_color="#006837")
        fig.add_bar(y=summ["사업명"], x=summ["지방비 지출액"], name="지방비 지출", orientation="h", marker_color="#C9A227")
        fig.update_layout(barmode="stack", height=max(260, 46 * len(summ) + 120),
                          margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor="white",
                          legend=dict(orientation="h", y=1.12), xaxis_title="지출액(원)", yaxis_title=None)
        fig.update_xaxes(tickformat=",")
        st.plotly_chart(fig, use_container_width=True)

    with t2:
        pick = st.selectbox("사업 선택", ["(전체)"] + names, key="pf_detail_pick")
        base_cols = ["과제코드", "과제/사업단명", "책임자", "가용예산", "지출액", "잔액", "품의중", "집행률(%)"]
        det_cols = ["사업명"] + base_cols + _split_cols(["가용예산", "지출액", "잔액", "품의중"])
        if proj_all.empty:
            st.info("과제 데이터가 없습니다.")
        else:
            view = proj_all if pick == "(전체)" else proj_all[proj_all["사업명"] == pick]
            keep = [c for c in det_cols if c in view.columns]
            cfg = _money_cfg([c for c in keep if c in BASE_COLS or c.startswith("국비 ") or c.startswith("지방비 ")])
            cfg["집행률(%)"] = st.column_config.NumberColumn("집행률(%)", format="%.1f%%")
            st.dataframe(view[keep], use_container_width=True, hide_index=True, column_config=cfg)
            if pick != "(전체)" and pick in cats and len(cats[pick]):
                st.markdown("###### 🏷️ 비목별")
                ck = ["비목", "가용예산", "지출액", "잔액", "집행률(%)"] + _split_cols(["가용예산", "지출액", "잔액"])
                cc = _money_cfg([c for c in ck if c not in ("비목", "집행률(%)")])
                cc["집행률(%)"] = st.column_config.NumberColumn("집행률(%)", format="%.1f%%")
                st.dataframe(cats[pick][ck], use_container_width=True, hide_index=True, column_config=cc)

    with t3:
        view = summ[["사업코드", "사업명", "점검 중대", "점검 확인필요"]]
        st.dataframe(view, use_container_width=True, hide_index=True)
        pick2 = st.selectbox("자세히 볼 사업", names, key="pf_check_pick")
        chk = checks.get(pick2)
        if chk is None or len(chk) == 0:
            st.success("이 사업은 점검에서 걸린 항목이 없습니다.")
        else:
            st.dataframe(chk, use_container_width=True, hide_index=True)
        st.caption("점검 기준(쪼개기 금액·장기 대기 일수 등)은 각 사업의 [🧾 정산 점검 · 마감] 화면에서 조정합니다.")

    with t4:
        sheets = {"사업별 요약": shown}
        if not proj_all.empty:
            sheets["과제별 상세"] = proj_all[[c for c in (["사업코드", "사업명"] + base_cols + _split_cols(["가용예산", "지출액", "잔액", "품의중"])) if c in proj_all.columns]]
        for nm, cdf in cats.items():
            if len(cdf):
                sheets[f"비목_{nm}"[:31]] = cdf
        sheets["국비·지방비 비율"] = pd.DataFrame(
            [{"사업명": n, "국비(%)": national_pct(ratios, n), "지방비(%)": 100 - national_pct(ratios, n)} for n in names])
        try:
            data = _excel_bytes(sheets)
            st.download_button("📥 전체 사업 정산 현황 엑셀 내려받기", data=data,
                               file_name=f"전체사업_정산현황_{selected_year_str}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        except Exception as ex:
            st.error(f"엑셀 파일을 만들지 못했습니다: {ex}")


# ─────────────────────────────────────────────
# 화면 2) 사업 하나 정산 화면 아래에 붙이는 국비/지방비 구분
# ─────────────────────────────────────────────
def render_fund_split(cur_b, selected_year_str, b_p_df, b_e_df, bd_df, won_fn, can_edit_ratio=False):
    st.markdown("##### 🏛️ 국비 · 지방비 구분")
    if not _TOOLS_OK:
        st.error("⚠️ 같은 폴더에 `settlement_tools.py` 파일이 없습니다.")
        return
    ratios = load_ratios()
    pct = national_pct(ratios, cur_b)
    if can_edit_ratio:
        c1, c2 = st.columns([1, 2])
        new_pct = c1.number_input("이 사업의 국비 비율(%)", min_value=0.0, max_value=100.0, value=float(pct),
                                  step=1.0, key=f"fs_pct_{cur_b}")
        if c2.button("💾 이 사업 비율 저장", key=f"fs_save_{cur_b}"):
            ratios["businesses"][str(cur_b)] = float(new_pct)
            save_ratios(ratios)
            st.rerun()
    st.caption(f"적용 비율: 국비 {pct:g}% : 지방비 {100 - pct:g}%  (금액에 비율을 곱해 자동 계산)")

    try:
        proj = prepare_projects(b_p_df, b_e_df)
    except Exception as ex:
        st.error(f"과제 집계 중 오류: {ex}")
        return
    if proj.empty:
        st.info("이 차수에 등록된 과제가 없습니다.")
        return
    sp = with_split(proj, pct)
    tot = {c: int(sp[c].sum()) for c in BASE_COLS + _split_cols(BASE_COLS)}

    a, b, c = st.columns(3)
    a.metric("가용예산", won_fn(tot["가용예산"]), f"국비 {won_fn(tot['국비 가용예산'])} / 지방비 {won_fn(tot['지방비 가용예산'])}")
    b.metric("지출액", won_fn(tot["지출액"]), f"국비 {won_fn(tot['국비 지출액'])} / 지방비 {won_fn(tot['지방비 지출액'])}")
    c.metric("잔액", won_fn(tot["잔액"]), f"국비 {won_fn(tot['국비 잔액'])} / 지방비 {won_fn(tot['지방비 잔액'])}")

    tab_p, tab_c = st.tabs(["과제별", "비목별"])
    with tab_p:
        cols = (["과제코드", "과제/사업단명", "책임자", "가용예산", "지출액", "잔액", "집행률(%)"]
                + _split_cols(["가용예산", "지출액", "잔액", "품의중"]))
        cols = [x for x in cols if x in sp.columns]
        total_row = {"과제코드": "", "과제/사업단명": "합계", "책임자": ""}
        total_row.update({k: tot.get(k, 0) for k in cols if k in tot})
        total_row["집행률(%)"] = round(tot["지출액"] / tot["가용예산"] * 100, 1) if tot["가용예산"] > 0 else 0.0
        show = pd.concat([sp[cols], pd.DataFrame([total_row])[cols]], ignore_index=True)
        cfg = _money_cfg([x for x in cols if x in BASE_COLS or x.startswith("국비 ") or x.startswith("지방비 ")])
        cfg["집행률(%)"] = st.column_config.NumberColumn("집행률(%)", format="%.1f%%")
        st.dataframe(show, use_container_width=True, hide_index=True, column_config=cfg)
    with tab_c:
        valid = _valid_expenses(b_e_df)
        cat = category_table(valid, bd_df, pct)
        if cat.empty:
            st.info("비목별로 보여줄 데이터가 없습니다.")
        else:
            ck = ["비목", "가용예산", "지출액", "잔액", "집행률(%)"] + _split_cols(["가용예산", "지출액", "잔액"])
            cc = _money_cfg([x for x in ck if x not in ("비목", "집행률(%)")])
            cc["집행률(%)"] = st.column_config.NumberColumn("집행률(%)", format="%.1f%%")
            st.dataframe(cat[ck], use_container_width=True, hide_index=True, column_config=cc)
    try:
        data = _excel_bytes({"과제별": show, "비목별": cat if not cat.empty else pd.DataFrame()})
        st.download_button("📥 국비·지방비 구분표 엑셀", data=data,
                           file_name=f"{cur_b}_{selected_year_str}_국비지방비구분.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           key=f"fs_dl_{cur_b}")
    except Exception:
        pass
