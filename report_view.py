import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime
import io
import re
import html as html_lib

# ====================================================
# 전남대 앵커사업단 | 보고용 집행 · 예산변경 통합 리포트 모듈
# ====================================================

CNU_DARK = "#003D22"
CNU_PRIMARY = "#006837"
CNU_LIGHT = "#E8F5EE"
CNU_GOLD = "#B8860B"
CNU_DANGER = "#DC2626"


def _esc(val):
    return html_lib.escape(str(val if pd.notna(val) else ""))


def _signed_won(x, won_fn):
    try:
        v = int(round(float(x)))
        if v > 0:
            return f"+{won_fn(v)}"
        if v < 0:
            return f"-{won_fn(abs(v))}"
        return won_fn(0)
    except Exception:
        return won_fn(0)


def _norm_round(val):
    s = str(val if pd.notna(val) else "").strip()
    if not s or s.lower() in ("nan", "none"):
        return "1차"
    m = re.search(r"\d+", s)
    return f"{int(m.group(0))}차" if m else s


def _prepare_history_df(df, natural_sort_fn):
    if df is None or df.empty:
        return pd.DataFrame(columns=["No", "사업명", "집행차수", "변경회차", "변경일자", "과제/사업단명", "비목", "보조비목", "보조세목", "증감액", "변경사유"])
    h = df.copy()
    if "변경회차" not in h.columns:
        h["변경회차"] = "1차"
    h["변경회차"] = h["변경회차"].apply(_norm_round)
    h["변경일자"] = h["변경일자"].fillna("").astype(str).str.strip()
    h["증감액"] = pd.to_numeric(h["증감액"], errors="coerce").fillna(0).astype(int)
    for c in ["사업명", "과제/사업단명", "비목", "보조비목", "보조세목", "변경사유"]:
        if c not in h.columns:
            h[c] = ""
        h[c] = h[c].fillna("").astype(str).str.strip()
    h["_rk"] = h["변경회차"].apply(natural_sort_fn)
    h = h.sort_values(by=["_rk", "변경일자", "No"], ascending=[True, True, True]).drop(columns=["_rk"]).reset_index(drop=True)
    return h


def _build_round_summary(h_df, natural_sort_fn):
    if h_df is None or h_df.empty:
        return pd.DataFrame(columns=["변경회차", "변경기간", "변경건수", "대상과제수", "증액(+)", "감액(-)", "순증감액", "변경성격"])
    rows = []
    for r_label in sorted(h_df["변경회차"].unique().tolist(), key=natural_sort_fn):
        sub = h_df[h_df["변경회차"] == r_label]
        dates = sorted([d for d in sub["변경일자"].unique().tolist() if d])
        d_str = dates[0] if len(dates) == 1 else (f"{dates[0]} ~ {dates[-1]}" if dates else "-")
        pos = int(sub[sub["증감액"] > 0]["증감액"].sum())
        neg = int(sub[sub["증감액"] < 0]["증감액"].sum())
        net = pos + neg
        if pos > 0 and neg < 0 and net == 0:
            kind = "세목전용"
        elif pos > 0 and neg < 0 and net != 0:
            kind = "전용+증감"
        elif net > 0:
            kind = "추경/증액"
        elif net < 0:
            kind = "예산삭감"
        else:
            kind = "기타"
        rows.append({
            "변경회차": r_label,
            "변경기간": d_str,
            "변경건수": len(sub),
            "대상과제수": sub["과제/사업단명"].nunique(),
            "증액(+)": pos,
            "감액(-)": neg,
            "순증감액": net,
            "변경성격": kind
        })
    res = pd.DataFrame(rows)
    tot_pos = int(res["증액(+)"].sum())
    tot_neg = int(res["감액(-)"].sum())
    tot_row = pd.DataFrame([{
        "변경회차": "합계",
        "변경기간": f"총 {len(res)}개 회차",
        "변경건수": int(res["변경건수"].sum()),
        "대상과제수": h_df["과제/사업단명"].nunique(),
        "증액(+)": tot_pos,
        "감액(-)": tot_neg,
        "순증감액": tot_pos + tot_neg,
        "변경성격": "순수전용" if (tot_pos + tot_neg == 0 and tot_pos > 0) else ("순증액" if tot_pos + tot_neg > 0 else "순감액")
    }])
    return pd.concat([res, tot_row], ignore_index=True)


def _build_project_change_summary(h_df, p_src, natural_sort_fn):
    if h_df is None or h_df.empty:
        return pd.DataFrame(columns=["과제코드", "과제/사업단명", "변경회차수", "변경건수", "최초배정액", "증액(+)", "감액(-)", "순증감액", "최종배정액"])
    p_info_map = {}
    if p_src is not None and not p_src.empty:
        for _, r in p_src.iterrows():
            p_info_map[str(r["과제/사업단명"]).strip()] = {
                "code": str(r.get("과제코드", "")).strip(),
                "init": int(pd.to_numeric(r.get("최초배정액", 0), errors="coerce") or 0)
            }

    rows = []
    for p_name, sub in h_df.groupby("과제/사업단명"):
        info = p_info_map.get(p_name, {"code": "", "init": 0})
        pos = int(sub[sub["증감액"] > 0]["증감액"].sum())
        neg = int(sub[sub["증감액"] < 0]["증감액"].sum())
        net = pos + neg
        rows.append({
            "과제코드": info["code"],
            "과제/사업단명": p_name,
            "변경회차수": sub["변경회차"].nunique(),
            "변경건수": len(sub),
            "최초배정액": info["init"],
            "증액(+)": pos,
            "감액(-)": neg,
            "순증감액": net,
            "최종배정액": info["init"] + net
        })
    res = pd.DataFrame(rows)
    res["_sk"] = res["과제코드"].apply(natural_sort_fn)
    res = res.sort_values(by=["_sk", "과제/사업단명"]).drop(columns=["_sk"]).reset_index(drop=True)

    tot_row = pd.DataFrame([{
        "과제코드": "합계",
        "과제/사업단명": f"변경 발생 {len(res)}개 과제",
        "변경회차수": h_df["변경회차"].nunique(),
        "변경건수": int(res["변경건수"].sum()),
        "최초배정액": int(res["최초배정액"].sum()),
        "증액(+)": int(res["증액(+)"].sum()),
        "감액(-)": int(res["감액(-)"].sum()),
        "순증감액": int(res["순증감액"].sum()),
        "최종배정액": int(res["최종배정액"].sum())
    }])
    return pd.concat([res, tot_row], ignore_index=True)


def _build_project_cat_compare(h_df, bd_raw_df, sort_by_master_fn):
    if h_df is None or h_df.empty:
        return pd.DataFrame(columns=["과제/사업단명", "비목", "보조비목", "보조세목", "최초배정액", "누적증감액", "최종배정액", "변경건수"])
    h_agg = h_df.groupby(["과제/사업단명", "비목", "보조비목", "보조세목"]).agg(
        누적증감액=("증감액", "sum"),
        변경건수=("증감액", "count")
    ).reset_index()

    if bd_raw_df is not None and not bd_raw_df.empty:
        bd_init = bd_raw_df.groupby(["과제/사업단명", "비목", "보조비목", "보조세목"])["최초배정액"].sum().reset_index()
    else:
        bd_init = pd.DataFrame(columns=["과제/사업단명", "비목", "보조비목", "보조세목", "최초배정액"])

    merged = pd.merge(h_agg, bd_init, on=["과제/사업단명", "비목", "보조비목", "보조세목"], how="left").fillna({"최초배정액": 0})
    merged["최초배정액"] = pd.to_numeric(merged["최초배정액"], errors="coerce").fillna(0).astype(int)
    merged["누적증감액"] = pd.to_numeric(merged["누적증감액"], errors="coerce").fillna(0).astype(int)
    merged["최종배정액"] = merged["최초배정액"] + merged["누적증감액"]
    merged = sort_by_master_fn(merged, st.session_state.get("categories", pd.DataFrame()))
    return merged[["과제/사업단명", "비목", "보조비목", "보조세목", "최초배정액", "누적증감액", "최종배정액", "변경건수"]]


def _build_all_business_change_summary(all_h_df, natural_sort_fn):
    if all_h_df is None or all_h_df.empty:
        return pd.DataFrame(columns=["사업코드", "사업명", "변경회차수", "대상과제수", "변경건수", "증액(+)", "감액(-)", "순증감액"])
    b_df = st.session_state.get("businesses", pd.DataFrame())
    b_code_map = dict(zip(b_df["사업명"], b_df["사업코드"].fillna("").astype(str).str.strip())) if (not b_df.empty and "사업코드" in b_df.columns) else {}

    rows = []
    for b_name, sub in all_h_df.groupby("사업명"):
        pos = int(sub[sub["증감액"] > 0]["증감액"].sum())
        neg = int(sub[sub["증감액"] < 0]["증감액"].sum())
        rows.append({
            "사업코드": b_code_map.get(b_name, ""),
            "사업명": b_name,
            "변경회차수": sub["변경회차"].nunique(),
            "대상과제수": sub["과제/사업단명"].nunique(),
            "변경건수": len(sub),
            "증액(+)": pos,
            "감액(-)": neg,
            "순증감액": pos + neg
        })
    res = pd.DataFrame(rows)
    res["_sk"] = res["사업코드"].apply(natural_sort_fn)
    res = res.sort_values(by=["_sk", "사업명"]).drop(columns=["_sk"]).reset_index(drop=True)
    tot = pd.DataFrame([{
        "사업코드": "합계",
        "사업명": f"총 {len(res)}개 사업",
        "변경회차수": all_h_df["변경회차"].nunique(),
        "대상과제수": all_h_df["과제/사업단명"].nunique(),
        "변경건수": int(res["변경건수"].sum()),
        "증액(+)": int(res["증액(+)"].sum()),
        "감액(-)": int(res["감액(-)"].sum()),
        "순증감액": int(res["순증감액"].sum())
    }])
    return pd.concat([res, tot], ignore_index=True)


def _build_printable_html(
    report_title,
    cur_b,
    selected_year_str,
    year_period,
    base_date_str,
    author_str,
    summary_stats,
    proj_df,
    cat_df,
    cat_mode,
    include_hist,
    round_filter_label,
    round_sum_df,
    proj_change_sum_df,
    proj_cat_comp_df,
    hist_df,
    include_all_biz_hist,
    all_biz_sum_df,
    all_biz_hist_df,
    memo_text,
    won_fn
):
    # 1. 과제별 집행 현황 행
    proj_rows_html = ""
    if not proj_df.empty:
        for _, r in proj_df.iterrows():
            is_tot = str(r.get("과제코드", "")) == "합계"
            tr_style = "background:#E8F5EE; font-weight:800; border-top:2px solid #003D22;" if is_tot else ""
            rate_val = float(r.get("집행률(%)", 0.0))
            rate_color = CNU_DANGER if rate_val > 100 else (CNU_GOLD if rate_val >= 85 else CNU_DARK)
            proj_rows_html += f"""
            <tr style="{tr_style}">
                <td style="text-align:center;">{_esc(r.get('과제코드', ''))}</td>
                <td>{_esc(r.get('과제/사업단명', ''))}</td>
                <td style="text-align:center;">{_esc(r.get('책임자', ''))}</td>
                <td class="num">{won_fn(r.get('최종배정액', 0))}</td>
                <td class="num">{won_fn(r.get('이월금', 0))}</td>
                <td class="num"><b>{won_fn(r.get('총가용예산', 0))}</b></td>
                <td class="num" style="color:{CNU_PRIMARY};">{won_fn(r.get('지출액', 0))}</td>
                <td class="num">{won_fn(r.get('잔액', 0))}</td>
                <td class="num" style="color:{rate_color}; font-weight:700;">{rate_val:.1f}%</td>
                <td style="text-align:center;">{_esc(r.get('상태', ''))}</td>
            </tr>
            """
    else:
        proj_rows_html = '<tr><td colspan="10" style="text-align:center; color:#64748B;">등록된 과제 데이터가 없습니다.</td></tr>'

    # 2. 비목/세목별 집행 현황 행
    cat_rows_html = ""
    if cat_mode == "비목별 요약":
        cat_thead = """
        <tr>
            <th style="width:24%;">비목</th>
            <th style="width:19%;">총 가용예산</th>
            <th style="width:19%;">총 지출액</th>
            <th style="width:19%;">잔액</th>
            <th style="width:19%;">집행률</th>
        </tr>
        """
        if not cat_df.empty:
            for _, r in cat_df.iterrows():
                is_tot = str(r.get("비목", "")) == "합계"
                tr_style = "background:#E8F5EE; font-weight:800; border-top:2px solid #003D22;" if is_tot else ""
                rate_val = float(r.get("집행률(%)", 0.0))
                cat_rows_html += f"""
                <tr style="{tr_style}">
                    <td>{_esc(r.get('비목', ''))}</td>
                    <td class="num">{won_fn(r.get('세목_가용예산', 0))}</td>
                    <td class="num" style="color:{CNU_PRIMARY};">{won_fn(r.get('지출액', 0))}</td>
                    <td class="num">{won_fn(r.get('잔액', 0))}</td>
                    <td class="num"><b>{rate_val:.1f}%</b></td>
                </tr>
                """
        else:
            cat_rows_html = '<tr><td colspan="5" style="text-align:center; color:#64748B;">데이터 없음</td></tr>'
    else:
        cat_thead = """
        <tr>
            <th style="width:14%;">비목</th>
            <th style="width:18%;">보조비목</th>
            <th style="width:20%;">보조세목</th>
            <th style="width:13%;">가용예산</th>
            <th style="width:13%;">지출액</th>
            <th style="width:13%;">잔액</th>
            <th style="width:9%;">집행률</th>
        </tr>
        """
        if not cat_df.empty:
            for _, r in cat_df.iterrows():
                is_tot = str(r.get("비목", "")) == "합계"
                tr_style = "background:#E8F5EE; font-weight:800; border-top:2px solid #003D22;" if is_tot else ""
                rate_val = float(r.get("집행률(%)", 0.0))
                cat_rows_html += f"""
                <tr style="{tr_style}">
                    <td>{_esc(r.get('비목', ''))}</td>
                    <td>{_esc(r.get('보조비목', ''))}</td>
                    <td>{_esc(r.get('보조세목', ''))}</td>
                    <td class="num">{won_fn(r.get('세목_가용예산', 0))}</td>
                    <td class="num" style="color:{CNU_PRIMARY};">{won_fn(r.get('지출액', 0))}</td>
                    <td class="num">{won_fn(r.get('잔액', 0))}</td>
                    <td class="num"><b>{rate_val:.1f}%</b></td>
                </tr>
                """
        else:
            cat_rows_html = '<tr><td colspan="7" style="text-align:center; color:#64748B;">데이터 없음</td></tr>'

    # 4. 예산 변경 상세 섹션 구성
    hist_section_html = ""
    if include_hist and hist_df is not None and not hist_df.empty:
        # 4-1. 회차별 요약표
        rs_rows = ""
        for _, r in round_sum_df.iterrows():
            is_tot = str(r.get("변경회차", "")) == "합계"
            tr_s = "background:#E8F5EE; font-weight:800; border-top:2px solid #003D22;" if is_tot else ""
            rs_rows += f"""
            <tr style="{tr_s}">
                <td style="text-align:center;">{_esc(r['변경회차'])}</td>
                <td style="text-align:center;">{_esc(r['변경기간'])}</td>
                <td style="text-align:center;">{int(r['대상과제수'])}개</td>
                <td style="text-align:center;">{int(r['변경건수'])}건</td>
                <td class="num" style="color:{CNU_PRIMARY};">+{won_fn(r['증액(+)'])}</td>
                <td class="num" style="color:{CNU_DANGER};">-{won_fn(abs(int(r['감액(-)'])))}</td>
                <td class="num"><b>{_signed_won(r['순증감액'], won_fn)}</b></td>
                <td style="text-align:center;">{_esc(r['변경성격'])}</td>
            </tr>
            """

        # 4-2. 사업 전체 예산 변경 상세 내역 (전체 건수)
        full_h_rows = ""
        for _, r in hist_df.iterrows():
            amt = int(r["증감액"])
            amt_col = CNU_DANGER if amt < 0 else CNU_PRIMARY
            full_h_rows += f"""
            <tr>
                <td style="text-align:center;"><b>{_esc(r['변경회차'])}</b></td>
                <td style="text-align:center;">{_esc(r['변경일자'])}</td>
                <td>{_esc(r['과제/사업단명'])}</td>
                <td>{_esc(r['비목'])} &gt; {_esc(r['보조비목'])} &gt; {_esc(r['보조세목'])}</td>
                <td class="num" style="color:{amt_col}; font-weight:700;">{_signed_won(amt, won_fn)}</td>
                <td>{_esc(r['변경사유'])}</td>
            </tr>
            """

        # 4-3. 과제별 예산 변경 요약표 + 과제별 상세 블록
        pc_rows = ""
        for _, r in proj_change_sum_df.iterrows():
            is_tot = str(r.get("과제코드", "")) == "합계"
            tr_s = "background:#E8F5EE; font-weight:800; border-top:2px solid #003D22;" if is_tot else ""
            pc_rows += f"""
            <tr style="{tr_s}">
                <td style="text-align:center;">{_esc(r['과제코드'])}</td>
                <td>{_esc(r['과제/사업단명'])}</td>
                <td style="text-align:center;">{int(r['변경회차수'])}회 / {int(r['변경건수'])}건</td>
                <td class="num">{won_fn(r['최초배정액'])}</td>
                <td class="num" style="color:{CNU_PRIMARY};">+{won_fn(r['증액(+)'])}</td>
                <td class="num" style="color:{CNU_DANGER};">-{won_fn(abs(int(r['감액(-)'])))}</td>
                <td class="num"><b>{_signed_won(r['순증감액'], won_fn)}</b></td>
                <td class="num"><b>{won_fn(r['최종배정액'])}</b></td>
            </tr>
            """

        per_proj_blocks = ""
        proj_only = proj_change_sum_df[proj_change_sum_df["과제코드"] != "합계"]
        for _, pr in proj_only.iterrows():
            p_name = pr["과제/사업단명"]
            p_code = pr["과제코드"]
            sub_comp = proj_cat_comp_df[proj_cat_comp_df["과제/사업단명"] == p_name]
            sub_hist = hist_df[hist_df["과제/사업단명"] == p_name]

            comp_rows = ""
            for _, cr in sub_comp.iterrows():
                c_adj = int(cr["누적증감액"])
                c_col = CNU_DANGER if c_adj < 0 else CNU_PRIMARY
                comp_rows += f"""
                <tr>
                    <td>{_esc(cr['비목'])}</td>
                    <td>{_esc(cr['보조비목'])}</td>
                    <td>{_esc(cr['보조세목'])}</td>
                    <td class="num">{won_fn(cr['최초배정액'])}</td>
                    <td class="num" style="color:{c_col}; font-weight:700;">{_signed_won(c_adj, won_fn)}</td>
                    <td class="num"><b>{won_fn(cr['최종배정액'])}</b></td>
                    <td style="text-align:center;">{int(cr['변경건수'])}건</td>
                </tr>
                """

            det_rows = ""
            for _, dr in sub_hist.iterrows():
                d_amt = int(dr["증감액"])
                d_col = CNU_DANGER if d_amt < 0 else CNU_PRIMARY
                det_rows += f"""
                <tr>
                    <td style="text-align:center;"><b>{_esc(dr['변경회차'])}</b></td>
                    <td style="text-align:center;">{_esc(dr['변경일자'])}</td>
                    <td>{_esc(dr['비목'])} &gt; {_esc(dr['보조세목'])}</td>
                    <td class="num" style="color:{d_col}; font-weight:700;">{_signed_won(d_amt, won_fn)}</td>
                    <td>{_esc(dr['변경사유'])}</td>
                </tr>
                """

            code_prefix = f"[{_esc(p_code)}] " if p_code else ""
            per_proj_blocks += f"""
            <div class="proj-block">
                <div class="proj-block-head">
                    <span>📌 {code_prefix}{_esc(p_name)}</span>
                    <span style="font-weight:600; font-size:10px;">
                        최초 {won_fn(pr['최초배정액'])} &nbsp;|&nbsp; 순증감 {_signed_won(pr['순증감액'], won_fn)} &nbsp;|&nbsp; 최종 <b>{won_fn(pr['최종배정액'])}</b> ({int(pr['변경건수'])}건)
                    </span>
                </div>
                <div class="sub-label">▸ 세목별 최초 ➔ 증감 ➔ 최종 대조</div>
                <table style="margin-bottom:8px;">
                    <thead>
                        <tr>
                            <th style="width:13%;">비목</th>
                            <th style="width:18%;">보조비목</th>
                            <th style="width:21%;">보조세목</th>
                            <th style="width:14%;">최초배정</th>
                            <th style="width:14%;">누적증감</th>
                            <th style="width:14%;">최종배정</th>
                            <th style="width:6%;">건수</th>
                        </tr>
                    </thead>
                    <tbody>{comp_rows}</tbody>
                </table>
                <div class="sub-label">▸ 회차별 변경 상세 목록</div>
                <table>
                    <thead>
                        <tr>
                            <th style="width:9%;">회차</th>
                            <th style="width:12%;">변경일자</th>
                            <th style="width:24%;">비목 &gt; 보조세목</th>
                            <th style="width:14%;">증감액</th>
                            <th style="width:41%;">변경 사유</th>
                        </tr>
                    </thead>
                    <tbody>{det_rows}</tbody>
                </table>
            </div>
            """

        hist_section_html = f"""
        <div class="section page-break">
            <div class="sec-h">4. 예산 변경(전용) 총괄 및 상세 내역 — 기준: {_esc(round_filter_label)}</div>
            <div class="sub-h">4-1. 회차별 예산 변경 요약</div>
            <table style="margin-bottom:14px;">
                <thead>
                    <tr>
                        <th style="width:9%;">회차</th>
                        <th style="width:19%;">변경기간</th>
                        <th style="width:9%;">과제수</th>
                        <th style="width:8%;">건수</th>
                        <th style="width:15%;">증액(+)</th>
                        <th style="width:15%;">감액(-)</th>
                        <th style="width:15%;">순증감액</th>
                        <th style="width:10%;">성격</th>
                    </tr>
                </thead>
                <tbody>{rs_rows}</tbody>
            </table>

            <div class="sub-h">4-2. [{_esc(cur_b)}] 사업 전체 예산 변경 상세 내역 (총 {len(hist_df)}건)</div>
            <table style="margin-bottom:16px;">
                <thead>
                    <tr>
                        <th style="width:7%;">회차</th>
                        <th style="width:11%;">변경일자</th>
                        <th style="width:20%;">과제/사업단명</th>
                        <th style="width:23%;">비목 &gt; 보조비목 &gt; 보조세목</th>
                        <th style="width:12%;">증감액</th>
                        <th style="width:27%;">변경 사유</th>
                    </tr>
                </thead>
                <tbody>{full_h_rows}</tbody>
            </table>

            <div class="sub-h">4-3. 과제별 예산 변경 요약 및 상세 내역</div>
            <table style="margin-bottom:12px;">
                <thead>
                    <tr>
                        <th style="width:8%;">코드</th>
                        <th style="width:22%;">과제/사업단명</th>
                        <th style="width:11%;">회차/건수</th>
                        <th style="width:12%;">최초배정</th>
                        <th style="width:12%;">증액(+)</th>
                        <th style="width:12%;">감액(-)</th>
                        <th style="width:11%;">순증감</th>
                        <th style="width:12%;">최종배정</th>
                    </tr>
                </thead>
                <tbody>{pc_rows}</tbody>
            </table>
            {per_proj_blocks}
        </div>
        """

    # 5. (선택) 타 사업 포함 전체 사업별 예산 변경 현황
    all_biz_html = ""
    if include_all_biz_hist and all_biz_hist_df is not None and not all_biz_hist_df.empty:
        ab_sum_rows = ""
        for _, r in all_biz_sum_df.iterrows():
            is_tot = str(r.get("사업코드", "")) == "합계"
            tr_s = "background:#E8F5EE; font-weight:800; border-top:2px solid #003D22;" if is_tot else ""
            ab_sum_rows += f"""
            <tr style="{tr_s}">
                <td style="text-align:center;">{_esc(r['사업코드'])}</td>
                <td>{_esc(r['사업명'])}</td>
                <td style="text-align:center;">{int(r['변경회차수'])}회 / {int(r['대상과제수'])}과제 / {int(r['변경건수'])}건</td>
                <td class="num" style="color:{CNU_PRIMARY};">+{won_fn(r['증액(+)'])}</td>
                <td class="num" style="color:{CNU_DANGER};">-{won_fn(abs(int(r['감액(-)'])))}</td>
                <td class="num"><b>{_signed_won(r['순증감액'], won_fn)}</b></td>
            </tr>
            """
        ab_det_rows = ""
        for _, r in all_biz_hist_df.iterrows():
            amt = int(r["증감액"])
            amt_col = CNU_DANGER if amt < 0 else CNU_PRIMARY
            ab_det_rows += f"""
            <tr>
                <td>{_esc(r['사업명'])}</td>
                <td style="text-align:center;"><b>{_esc(r['변경회차'])}</b></td>
                <td style="text-align:center;">{_esc(r['변경일자'])}</td>
                <td>{_esc(r['과제/사업단명'])}</td>
                <td>{_esc(r['비목'])} &gt; {_esc(r['보조세목'])}</td>
                <td class="num" style="color:{amt_col}; font-weight:700;">{_signed_won(amt, won_fn)}</td>
                <td>{_esc(r['변경사유'])}</td>
            </tr>
            """
        all_biz_html = f"""
        <div class="section page-break">
            <div class="sec-h">5. 전체 사업별 예산 변경 현황 ({_esc(selected_year_str)} · 전체 사업 통합)</div>
            <div class="sub-h">5-1. 사업별 예산 변경 요약</div>
            <table style="margin-bottom:12px;">
                <thead>
                    <tr>
                        <th style="width:9%;">사업코드</th>
                        <th style="width:28%;">사업명</th>
                        <th style="width:18%;">규모 (회차/과제/건수)</th>
                        <th style="width:15%;">증액(+)</th>
                        <th style="width:15%;">감액(-)</th>
                        <th style="width:15%;">순증감액</th>
                    </tr>
                </thead>
                <tbody>{ab_sum_rows}</tbody>
            </table>
            <div class="sub-h">5-2. 전체 사업 예산 변경 통합 상세 내역 (총 {len(all_biz_hist_df)}건)</div>
            <table>
                <thead>
                    <tr>
                        <th style="width:16%;">사업명</th>
                        <th style="width:6%;">회차</th>
                        <th style="width:10%;">변경일자</th>
                        <th style="width:16%;">과제/사업단명</th>
                        <th style="width:18%;">비목 &gt; 보조세목</th>
                        <th style="width:11%;">증감액</th>
                        <th style="width:23%;">변경 사유</th>
                    </tr>
                </thead>
                <tbody>{ab_det_rows}</tbody>
            </table>
        </div>
        """

    memo_lines = "<br>".join(_esc(line) for line in memo_text.splitlines()) if memo_text.strip() else "특이사항 없음"

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<title>{_esc(report_title)}</title>
<style>
    @import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css');
    * {{ box-sizing: border-box; }}
    body {{
        font-family: 'Pretendard', 'Malgun Gothic', sans-serif;
        color: #0F172A;
        background: #F1F5F9;
        margin: 0;
        padding: 20px;
    }}
    .page {{
        max-width: 210mm;
        margin: 0 auto;
        background: #FFFFFF;
        padding: 16mm 14mm;
        box-shadow: 0 4px 20px rgba(0,0,0,0.08);
        border-radius: 6px;
    }}
    .top-bar {{
        display: flex;
        justify-content: space-between;
        align-items: flex-end;
        border-bottom: 3px solid {CNU_DARK};
        padding-bottom: 10px;
        margin-bottom: 15px;
    }}
    .org-tag {{
        font-size: 11px;
        font-weight: 800;
        color: {CNU_PRIMARY};
        letter-spacing: 0.4px;
    }}
    .doc-title {{
        font-size: 19px;
        font-weight: 800;
        color: {CNU_DARK};
        margin: 4px 0 2px 0;
    }}
    .doc-meta {{
        font-size: 10.5px;
        color: #475569;
        text-align: right;
        line-height: 1.6;
    }}
    .kpi-grid {{
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 9px;
        margin-bottom: 15px;
        break-inside: avoid;
    }}
    .kpi-box {{
        border: 1px solid #CBE3D4;
        border-top: 3px solid {CNU_PRIMARY};
        border-radius: 6px;
        padding: 9px 11px;
        background: #FAFDFB;
    }}
    .kpi-box.accent {{
        background: {CNU_LIGHT};
        border-top-color: {CNU_DARK};
    }}
    .kpi-label {{ font-size: 10px; color: #475569; font-weight: 700; }}
    .kpi-val {{ font-size: 15px; font-weight: 800; color: #0F172A; margin-top: 4px; }}
    .kpi-sub {{ font-size: 9.5px; color: #64748B; margin-top: 2px; }}
    .section {{ margin-top: 16px; }}
    .sec-h {{
        font-size: 13px;
        font-weight: 800;
        color: {CNU_DARK};
        border-left: 4px solid {CNU_PRIMARY};
        padding-left: 8px;
        margin-bottom: 8px;
        break-after: avoid;
    }}
    .sub-h {{
        font-size: 11.5px;
        font-weight: 800;
        color: #1E3A2F;
        margin: 11px 0 6px 0;
        break-after: avoid;
    }}
    .sub-label {{
        font-size: 10px;
        font-weight: 700;
        color: #475569;
        margin: 5px 0 4px 0;
        break-after: avoid;
    }}
    .proj-block {{
        border: 1px solid #CBE3D4;
        border-radius: 6px;
        padding: 9px 10px;
        margin-bottom: 12px;
        background: #FCFDFC;
    }}
    .proj-block-head {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        background: {CNU_LIGHT};
        color: {CNU_DARK};
        font-weight: 800;
        font-size: 11px;
        padding: 6px 9px;
        border-radius: 4px;
        margin-bottom: 6px;
        break-after: avoid;
    }}
    table {{
        width: 100%;
        border-collapse: collapse;
        font-size: 10px;
    }}
    thead {{ display: table-header-group; }}
    tr {{ page-break-inside: avoid; break-inside: avoid; }}
    th {{
        background: {CNU_DARK};
        color: #FFFFFF;
        padding: 5.5px 5px;
        font-weight: 700;
        border: 1px solid {CNU_DARK};
    }}
    td {{
        padding: 5px 5px;
        border: 1px solid #CBD5E1;
        vertical-align: middle;
        word-break: keep-all;
    }}
    td.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .memo-box {{
        background: #F8FAF9;
        border: 1px solid #CBE3D4;
        border-radius: 6px;
        padding: 10px 13px;
        font-size: 11px;
        line-height: 1.75;
        break-inside: avoid;
    }}
    .no-print {{
        max-width: 210mm;
        margin: 0 auto 12px auto;
        text-align: right;
    }}
    .btn-print {{
        background: {CNU_PRIMARY};
        color: #FFF;
        border: none;
        padding: 9px 18px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 700;
        cursor: pointer;
    }}
    @media print {{
        body {{ background: #FFFFFF; padding: 0; }}
        .page {{ box-shadow: none; padding: 6mm 4mm; max-width: 100%; }}
        .no-print {{ display: none; }}
        .page-break {{ page-break-before: always; break-before: page; }}
    }}
</style>
</head>
<body>
<div class="no-print">
    <button class="btn-print" onclick="window.print()">🖨️ 인쇄 / PDF 저장</button>
</div>
<div class="page">
    <div class="top-bar">
        <div>
            <div class="org-tag">전남대학교 앵커사업단 · 예산 집행 및 변경 현황 보고</div>
            <div class="doc-title">{_esc(report_title)}</div>
        </div>
        <div class="doc-meta">
            <div><b>사업명:</b> {_esc(cur_b)}</div>
            <div><b>차수/기간:</b> {_esc(selected_year_str)} ({_esc(year_period)})</div>
            <div><b>기준일자:</b> {_esc(base_date_str)} &nbsp;|&nbsp; <b>작성:</b> {_esc(author_str)}</div>
        </div>
    </div>

    <div class="kpi-grid">
        <div class="kpi-box">
            <div class="kpi-label">총 가용예산</div>
            <div class="kpi-val">{won_fn(summary_stats['tot_budget'])}</div>
            <div class="kpi-sub">당해 {won_fn(summary_stats['alloc_final'])} / 이월 {won_fn(summary_stats['carry'])}</div>
        </div>
        <div class="kpi-box">
            <div class="kpi-label">총 지출금액</div>
            <div class="kpi-val" style="color:{CNU_PRIMARY};">{won_fn(summary_stats['tot_spent'])}</div>
            <div class="kpi-sub">당해 {won_fn(summary_stats['alloc_spent'])} / 이월 {won_fn(summary_stats['carry_spent'])}</div>
        </div>
        <div class="kpi-box">
            <div class="kpi-label">총 남은잔액</div>
            <div class="kpi-val">{won_fn(summary_stats['tot_bal'])}</div>
            <div class="kpi-sub">결재대기·보완 {summary_stats['pending_cnt']}건 ({won_fn(summary_stats['pending_amt'])})</div>
        </div>
        <div class="kpi-box accent">
            <div class="kpi-label">통합 집행률</div>
            <div class="kpi-val" style="color:{CNU_DARK};">{summary_stats['tot_rate']:.1f}%</div>
            <div class="kpi-sub">당해 {summary_stats['alloc_rate']:.1f}% · 이월 {summary_stats['carry_rate']:.1f}%</div>
        </div>
    </div>

    <div class="section">
        <div class="sec-h">1. 세부 과제별 예산 집행 현황</div>
        <table>
            <thead>
                <tr>
                    <th style="width:8%;">코드</th>
                    <th style="width:22%;">과제 / 사업단명</th>
                    <th style="width:8%;">책임자</th>
                    <th style="width:11%;">당해최종</th>
                    <th style="width:9%;">이월금</th>
                    <th style="width:11%;">가용예산</th>
                    <th style="width:10%;">지출액</th>
                    <th style="width:10%;">잔액</th>
                    <th style="width:6%;">집행률</th>
                    <th style="width:5%;">상태</th>
                </tr>
            </thead>
            <tbody>{proj_rows_html}</tbody>
        </table>
    </div>

    <div class="section">
        <div class="sec-h">2. 비목 · 세목별 집행 현황 ({_esc(cat_mode)})</div>
        <table>
            <thead>{cat_thead}</thead>
            <tbody>{cat_rows_html}</tbody>
        </table>
    </div>

    <div class="section">
        <div class="sec-h">3. 종합 보고 및 특이사항 (개조식)</div>
        <div class="memo-box">{memo_lines}</div>
    </div>

    {hist_section_html}
    {all_biz_html}
</div>
</body>
</html>
"""


def render_executive_report(
    cur_b,
    selected_year_str,
    active_year,
    year_periods,
    b_p_df,
    b_e_df,
    apply_bd_hist_fn,
    sort_by_master_fn,
    natural_sort_fn,
    safe_cols_fn,
    won_fn
):
    st.markdown(f'<div class="sec-title">📑 [{cur_b}] {selected_year_str} 회의 · 단장님 보고용 집행 및 예산변경 요약 리포트</div>', unsafe_allow_html=True)
    st.caption("💡 과제별·비목별 집행 현황과 **예산변경 요약 · 사업 전체내역 · 과제별 상세내역**을 한 번에 정리합니다. A4 인쇄(PDF), 요약 엑셀, 개조식 텍스트 복사를 지원합니다.")

    # ----------------------------------------------------
    # 1. 리포트 옵션 바
    # ----------------------------------------------------
    r_c1, r_c2, r_c3, r_c4 = st.columns([1.8, 1.0, 1.0, 1.0])
    with r_c1:
        report_title = st.text_input(
            "📄 보고서 제목",
            value=f"{cur_b} {selected_year_str} 예산 집행 및 변경 현황 보고",
            key=f"rep_title_{cur_b}_{active_year}"
        )
    with r_c2:
        base_date = st.date_input("📅 기준일자", value=datetime.now(), key="rep_base_date")
    with r_c3:
        author_str = st.text_input("✍️ 작성 부서/담당", value="평생교육팀", key="rep_author")
    with r_c4:
        low_thresh = st.number_input("집행저조 기준(%)", min_value=0, max_value=90, value=30, step=5, key="rep_low_thresh")

    opt_c1, opt_c2, opt_c3, opt_c4 = st.columns([1.1, 1.3, 1.1, 1.2])
    with opt_c1:
        cat_mode = st.radio("🏷️ 비목 표 상세도", ["비목별 요약", "보조세목 상세"], horizontal=True, key="rep_cat_mode")
    with opt_c2:
        proj_all_names = b_p_df["과제/사업단명"].tolist() if not b_p_df.empty else []
        selected_projs = st.multiselect("🎯 포함할 세부과제 (미선택 시 전체)", options=proj_all_names, default=[], key="rep_proj_filter")
    with opt_c3:
        include_hist = st.checkbox("🔄 예산변경 요약·상세 포함", value=True, key="rep_inc_hist")
    with opt_c4:
        include_all_biz_hist = st.checkbox("🌐 전체 사업별 예산변경 포함", value=False, key="rep_inc_all_biz", help="현재 사업 외에 등록된 타 사업의 예산변경 요약·전체 내역까지 함께 출력합니다.")

    # ----------------------------------------------------
    # 2. 데이터 집계 (선택 과제 및 회차 필터 반영)
    # ----------------------------------------------------
    p_src = b_p_df.copy() if not b_p_df.empty else pd.DataFrame()
    e_src = b_e_df.copy() if not b_e_df.empty else pd.DataFrame()
    if not e_src.empty and "재원구분" not in e_src.columns:
        e_src["재원구분"] = "당해 배정액"

    bd_raw_all = st.session_state.get("budget_details", pd.DataFrame())
    bd_raw_cur = bd_raw_all[(bd_raw_all["사업명"] == cur_b) & (bd_raw_all["집행차수"] == selected_year_str)].copy() if not bd_raw_all.empty else pd.DataFrame()

    bd_all = apply_bd_hist_fn(bd_raw_all, st.session_state["budget_history"])
    bd_src = bd_all[(bd_all["사업명"] == cur_b) & (bd_all["집행차수"] == selected_year_str)].copy() if not bd_all.empty else pd.DataFrame()

    h_raw_all = st.session_state.get("budget_history", pd.DataFrame())
    h_year_all = _prepare_history_df(h_raw_all[h_raw_all["집행차수"] == selected_year_str].copy(), natural_sort_fn) if not h_raw_all.empty else _prepare_history_df(pd.DataFrame(), natural_sort_fn)
    h_src = h_year_all[h_year_all["사업명"] == cur_b].copy() if not h_year_all.empty else h_year_all.copy()

    if selected_projs:
        if not p_src.empty:
            p_src = p_src[p_src["과제/사업단명"].isin(selected_projs)]
        if not e_src.empty:
            e_src = e_src[e_src["과제/사업단명"].isin(selected_projs)]
        if not bd_src.empty:
            bd_src = bd_src[bd_src["과제/사업단명"].isin(selected_projs)]
        if not bd_raw_cur.empty:
            bd_raw_cur = bd_raw_cur[bd_raw_cur["과제/사업단명"].isin(selected_projs)]
        if not h_src.empty:
            h_src = h_src[h_src["과제/사업단명"].isin(selected_projs)]

    # 회차 필터 (예산변경 포함 시)
    round_filter_label = "전체 회차"
    if include_hist and not h_src.empty:
        avail_rounds = sorted(h_src["변경회차"].unique().tolist(), key=natural_sort_fn)
        rf_c1, _ = st.columns([1.4, 2.6])
        with rf_c1:
            round_filter_label = st.selectbox("📅 예산변경 출력 회차 선택", ["전체 회차"] + avail_rounds, key=f"rep_round_f_{cur_b}_{active_year}")
        if round_filter_label != "전체 회차":
            h_src = h_src[h_src["변경회차"] == round_filter_label].copy()
            if include_all_biz_hist and not h_year_all.empty:
                h_year_all = h_year_all[h_year_all["변경회차"] == round_filter_label].copy()

    # 총괄 집행 지표
    alloc_init = int(p_src["최초배정액"].sum()) if not p_src.empty else 0
    alloc_adj = int(p_src["예산증감액"].sum()) if not p_src.empty else 0
    alloc_final = alloc_init + alloc_adj
    carry = int(p_src["이월금"].sum()) if not p_src.empty else 0
    tot_budget = alloc_final + carry

    alloc_spent = int(e_src[e_src["재원구분"] == "당해 배정액"]["지출액"].sum()) if not e_src.empty else 0
    carry_spent = int(e_src[e_src["재원구분"] == "전년 이월금"]["지출액"].sum()) if not e_src.empty else 0
    tot_spent = alloc_spent + carry_spent
    tot_bal = tot_budget - tot_spent

    tot_rate = (tot_spent / tot_budget * 100) if tot_budget > 0 else 0.0
    alloc_rate = (alloc_spent / alloc_final * 100) if alloc_final > 0 else 0.0
    carry_rate = (carry_spent / carry * 100) if carry > 0 else 0.0

    pending_df = e_src[e_src["지급상태"].isin(["결재대기", "보완요청"])] if not e_src.empty else pd.DataFrame()
    pending_cnt = len(pending_df)
    pending_amt = int(pending_df["지출액"].sum()) if not pending_df.empty else 0

    summary_stats = {
        "alloc_final": alloc_final, "carry": carry, "tot_budget": tot_budget,
        "alloc_spent": alloc_spent, "carry_spent": carry_spent, "tot_spent": tot_spent,
        "tot_bal": tot_bal, "tot_rate": tot_rate, "alloc_rate": alloc_rate, "carry_rate": carry_rate,
        "pending_cnt": pending_cnt, "pending_amt": pending_amt
    }

    # 과제별 집행 표 + 합계 행
    exp_by_proj = e_src.groupby("과제/사업단명")["지출액"].sum().reset_index() if not e_src.empty else pd.DataFrame(columns=["과제/사업단명", "지출액"])
    proj_rep = pd.merge(p_src, exp_by_proj, on="과제/사업단명", how="left").fillna({"지출액": 0}) if not p_src.empty else pd.DataFrame()

    if not proj_rep.empty:
        for c in ["최초배정액", "예산증감액", "이월금", "지출액"]:
            proj_rep[c] = pd.to_numeric(proj_rep.get(c, 0), errors="coerce").fillna(0).astype(int)
        proj_rep["최종배정액"] = proj_rep["최초배정액"] + proj_rep["예산증감액"]
        proj_rep["총가용예산"] = proj_rep["최종배정액"] + proj_rep["이월금"]
        proj_rep["잔액"] = proj_rep["총가용예산"] - proj_rep["지출액"]
        proj_rep["집행률(%)"] = np.where(proj_rep["총가용예산"] > 0, (proj_rep["지출액"] / proj_rep["총가용예산"] * 100).round(1), 0.0)
        proj_rep["상태"] = proj_rep["집행률(%)"].apply(
            lambda r: "🔴초과" if r > 100 else ("🟡임박" if r >= 85 else ("🔵저조" if r < low_thresh else "🟢정상"))
        )
        proj_rep["_sk"] = proj_rep["과제코드"].apply(natural_sort_fn)
        proj_rep = proj_rep.sort_values(by="_sk").drop(columns=["_sk"]).reset_index(drop=True)

        proj_tot_row = pd.DataFrame([{
            "과제코드": "합계",
            "과제/사업단명": f"총 {len(proj_rep)}개 과제",
            "책임자": "",
            "최종배정액": int(proj_rep["최종배정액"].sum()),
            "이월금": int(proj_rep["이월금"].sum()),
            "총가용예산": int(proj_rep["총가용예산"].sum()),
            "지출액": int(proj_rep["지출액"].sum()),
            "잔액": int(proj_rep["잔액"].sum()),
            "집행률(%)": round(tot_rate, 1),
            "상태": ""
        }])
        proj_rep_with_tot = pd.concat([
            safe_cols_fn(proj_rep, ["과제코드", "과제/사업단명", "책임자", "최종배정액", "이월금", "총가용예산", "지출액", "잔액", "집행률(%)", "상태"]),
            proj_tot_row
        ], ignore_index=True)
    else:
        proj_rep_with_tot = pd.DataFrame(columns=["과제코드", "과제/사업단명", "책임자", "최종배정액", "이월금", "총가용예산", "지출액", "잔액", "집행률(%)", "상태"])

    # 비목/세목별 집행 표 + 합계 행
    if not bd_src.empty:
        bd_src["세목_가용예산"] = bd_src["최초배정액"].fillna(0).astype(int) + bd_src["예산증감액"].fillna(0).astype(int) + bd_src["이월금"].fillna(0).astype(int)
        cat_bd_sum = bd_src.groupby(["비목", "보조비목", "보조세목"])["세목_가용예산"].sum().reset_index()
    else:
        cat_bd_sum = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "세목_가용예산"])

    cat_exp_sum = e_src.groupby(["비목", "보조비목", "보조세목"])["지출액"].sum().reset_index() if not e_src.empty else pd.DataFrame(columns=["비목", "보조비목", "보조세목", "지출액"])
    cat_detail = pd.merge(cat_bd_sum, cat_exp_sum, on=["비목", "보조비목", "보조세목"], how="outer").fillna({"세목_가용예산": 0, "지출액": 0})
    if not cat_detail.empty:
        cat_detail["세목_가용예산"] = pd.to_numeric(cat_detail["세목_가용예산"], errors="coerce").fillna(0).astype(int)
        cat_detail["지출액"] = pd.to_numeric(cat_detail["지출액"], errors="coerce").fillna(0).astype(int)
        cat_detail["잔액"] = cat_detail["세목_가용예산"] - cat_detail["지출액"]
        cat_detail["집행률(%)"] = np.where(cat_detail["세목_가용예산"] > 0, (cat_detail["지출액"] / cat_detail["세목_가용예산"] * 100).round(1), 0.0)
        cat_detail = sort_by_master_fn(cat_detail, st.session_state.get("categories", pd.DataFrame()))

    if cat_mode == "비목별 요약":
        if not cat_detail.empty:
            cat_view = cat_detail.groupby("비목", sort=False)[["세목_가용예산", "지출액", "잔액"]].sum().reset_index()
            cat_view["집행률(%)"] = np.where(cat_view["세목_가용예산"] > 0, (cat_view["지출액"] / cat_view["세목_가용예산"] * 100).round(1), 0.0)
            c_tot_b, c_tot_e = int(cat_view["세목_가용예산"].sum()), int(cat_view["지출액"].sum())
            cat_tot = pd.DataFrame([{"비목": "합계", "세목_가용예산": c_tot_b, "지출액": c_tot_e, "잔액": c_tot_b - c_tot_e, "집행률(%)": round((c_tot_e / c_tot_b * 100), 1) if c_tot_b > 0 else 0.0}])
            cat_rep_with_tot = pd.concat([cat_view, cat_tot], ignore_index=True)
        else:
            cat_rep_with_tot = pd.DataFrame(columns=["비목", "세목_가용예산", "지출액", "잔액", "집행률(%)"])
    else:
        if not cat_detail.empty:
            c_tot_b, c_tot_e = int(cat_detail["세목_가용예산"].sum()), int(cat_detail["지출액"].sum())
            cat_tot = pd.DataFrame([{"비목": "합계", "보조비목": "", "보조세목": f"총 {len(cat_detail)}개 세목", "세목_가용예산": c_tot_b, "지출액": c_tot_e, "잔액": c_tot_b - c_tot_e, "집행률(%)": round((c_tot_e / c_tot_b * 100), 1) if c_tot_b > 0 else 0.0}])
            cat_rep_with_tot = pd.concat([safe_cols_fn(cat_detail, ["비목", "보조비목", "보조세목", "세목_가용예산", "지출액", "잔액", "집행률(%)"]), cat_tot], ignore_index=True)
        else:
            cat_rep_with_tot = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "세목_가용예산", "지출액", "잔액", "집행률(%)"])

    # 예산변경 집계 데이터 생성
    round_sum_df = _build_round_summary(h_src, natural_sort_fn)
    proj_change_sum_df = _build_project_change_summary(h_src, p_src, natural_sort_fn)
    proj_cat_comp_df = _build_project_cat_compare(h_src, bd_raw_cur, sort_by_master_fn)
    all_biz_sum_df = _build_all_business_change_summary(h_year_all, natural_sort_fn) if include_all_biz_hist else pd.DataFrame()

    # ----------------------------------------------------
    # 3. 개조식 보고 초안 자동 생성
    # ----------------------------------------------------
    high_projs = proj_rep[proj_rep["집행률(%)"] >= 85]["과제/사업단명"].tolist() if not proj_rep.empty else []
    low_projs = proj_rep[(proj_rep["총가용예산"] > 0) & (proj_rep["집행률(%)"] < low_thresh)]["과제/사업단명"].tolist() if not proj_rep.empty else []

    auto_lines = [
        f"○ ({base_date.strftime('%Y.%m.%d.')} 기준 총괄) 총 가용예산 {won_fn(tot_budget)} 중 {won_fn(tot_spent)} 집행 완료 (통합 집행률 {tot_rate:.1f}%, 잔액 {won_fn(tot_bal)})",
        f"  - 당해 배정액: {won_fn(alloc_final)} 중 {won_fn(alloc_spent)} 집행 ({alloc_rate:.1f}%) / 전년 이월금: {won_fn(carry)} 중 {won_fn(carry_spent)} 집행 ({carry_rate:.1f}%)"
    ]
    if pending_cnt > 0:
        auto_lines.append(f"○ (진행 중 지출) 결재대기·보완요청 {pending_cnt}건 ({won_fn(pending_amt)}) 진행 중 — 조속한 지급 완료 처리 예정")
    if high_projs:
        auto_lines.append(f"○ (집행 임박 과제, 85% 이상) {', '.join(high_projs[:4])}{' 외' if len(high_projs) > 4 else ''} — 잔액 초과 방지 및 필요 시 전용 검토")
    if low_projs:
        auto_lines.append(f"○ (집행 저조 과제, {low_thresh}% 미만) {', '.join(low_projs[:4])}{' 외' if len(low_projs) > 4 else ''} — 잔여 기간 집행 계획 점검 필요")
    if include_hist and not h_src.empty:
        h_pos = int(h_src[h_src["증감액"] > 0]["증감액"].sum())
        h_neg = int(h_src[h_src["증감액"] < 0]["증감액"].sum())
        h_net = h_pos + h_neg
        h_rounds = h_src["변경회차"].nunique()
        h_projs = h_src["과제/사업단명"].nunique()
        auto_lines.append(
            f"○ (예산 변경 현황, {round_filter_label}) 총 {h_rounds}개 회차 · {h_projs}개 과제 · {len(h_src)}건 반영 "
            f"(증액 +{won_fn(h_pos)}, 감액 -{won_fn(abs(h_neg))}, 순증감 {_signed_won(h_net, won_fn)})"
        )
    default_memo = "\n".join(auto_lines)

    # ----------------------------------------------------
    # 4. 화면 미리보기 (탭 구성)
    # ----------------------------------------------------
    st.divider()
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("총 가용예산", won_fn(tot_budget), f"당해 {won_fn(alloc_final)}")
    m2.metric("총 지출금액", won_fn(tot_spent), f"이월지출 {won_fn(carry_spent)}")
    m3.metric("총 남은잔액", won_fn(tot_bal), f"미결재 {pending_cnt}건")
    m4.metric("통합 집행률", f"{tot_rate:.1f}%", f"당해 {alloc_rate:.1f}%")

    rep_tabs = st.tabs([
        "📊 1. 집행 현황 & 보고 문구",
        f"🔄 2. 예산변경 요약 · 사업 전체내역 ({len(h_src)}건)",
        f"📂 3. 과제별 예산변경 상세 ({h_src['과제/사업단명'].nunique() if not h_src.empty else 0}개 과제)"
    ])

    with rep_tabs[0]:
        col_t1, col_t2 = st.columns([1.25, 0.95])
        with col_t1:
            st.markdown("##### 1️⃣ 세부 과제별 예산 집행 현황 (합계 포함)")
            st.dataframe(
                proj_rep_with_tot, use_container_width=True, hide_index=True,
                column_config={
                    "최종배정액": st.column_config.NumberColumn("당해최종", format="₩%,d"),
                    "이월금": st.column_config.NumberColumn("이월금", format="₩%,d"),
                    "총가용예산": st.column_config.NumberColumn("가용예산", format="₩%,d"),
                    "지출액": st.column_config.NumberColumn("지출액", format="₩%,d"),
                    "잔액": st.column_config.NumberColumn("잔액", format="₩%,d"),
                    "집행률(%)": st.column_config.NumberColumn("집행률", format="%.1f%%")
                }
            )
        with col_t2:
            st.markdown(f"##### 2️⃣ 비목 · 세목별 집행 현황 ({cat_mode})")
            st.dataframe(
                cat_rep_with_tot, use_container_width=True, hide_index=True,
                column_config={
                    "세목_가용예산": st.column_config.NumberColumn("가용예산", format="₩%,d"),
                    "지출액": st.column_config.NumberColumn("지출액", format="₩%,d"),
                    "잔액": st.column_config.NumberColumn("잔액", format="₩%,d"),
                    "집행률(%)": st.column_config.NumberColumn("집행률", format="%.1f%%")
                }
            )

        st.markdown("##### 3️⃣ 종합 보고 및 특이사항 (개조식 — 수정 후 출력·복사 가능)")
        memo_text = st.text_area(
            "보고서 개조식 요약",
            value=default_memo,
            height=145,
            key=f"rep_memo_{cur_b}_{active_year}_{len(selected_projs)}_{low_thresh}_{round_filter_label}",
            label_visibility="collapsed"
        )

    with rep_tabs[1]:
        if not include_hist:
            st.info("상단에서 `🔄 예산변경 요약·상세 포함` 체크박스를 켜면 내용이 표시됩니다.")
        elif h_src.empty:
            st.info(f"선택한 조건({cur_b} · {selected_year_str} · {round_filter_label})에 예산변경 내역이 없습니다.")
        else:
            st.markdown(f"##### 📌 회차별 예산 변경 요약 ({round_filter_label})")
            st.dataframe(
                round_sum_df, use_container_width=True, hide_index=True,
                column_config={
                    "증액(+)": st.column_config.NumberColumn("증액(+)", format="₩%,d"),
                    "감액(-)": st.column_config.NumberColumn("감액(-)", format="₩%,d"),
                    "순증감액": st.column_config.NumberColumn("순증감액", format="₩%,d"),
                }
            )

            st.markdown(f"##### 📋 [{cur_b}] 사업 전체 예산 변경 상세 내역 (총 {len(h_src)}건)")
            st.dataframe(
                safe_cols_fn(h_src, ["변경회차", "변경일자", "과제/사업단명", "비목", "보조비목", "보조세목", "증감액", "변경사유"]),
                use_container_width=True, hide_index=True,
                column_config={"증감액": st.column_config.NumberColumn("증감액", format="₩%,d")}
            )

            if include_all_biz_hist and not h_year_all.empty:
                st.divider()
                st.markdown(f"##### 🌐 전체 사업별 예산 변경 요약 ({selected_year_str} · 전체 사업 통합)")
                st.dataframe(
                    all_biz_sum_df, use_container_width=True, hide_index=True,
                    column_config={
                        "증액(+)": st.column_config.NumberColumn("증액(+)", format="₩%,d"),
                        "감액(-)": st.column_config.NumberColumn("감액(-)", format="₩%,d"),
                        "순증감액": st.column_config.NumberColumn("순증감액", format="₩%,d"),
                    }
                )
                with st.expander(f"📄 전체 사업 예산 변경 통합 상세 내역 펼쳐보기 (총 {len(h_year_all)}건)", expanded=False):
                    st.dataframe(
                        safe_cols_fn(h_year_all, ["사업명", "변경회차", "변경일자", "과제/사업단명", "비목", "보조비목", "보조세목", "증감액", "변경사유"]),
                        use_container_width=True, hide_index=True,
                        column_config={"증감액": st.column_config.NumberColumn("증감액", format="₩%,d")}
                    )

    with rep_tabs[2]:
        if not include_hist:
            st.info("상단에서 `🔄 예산변경 요약·상세 포함` 체크박스를 켜면 내용이 표시됩니다.")
        elif h_src.empty:
            st.info("과제별 예산변경 내역이 없습니다.")
        else:
            st.markdown("##### 📊 과제별 예산 변경 요약표 (최초 ➔ 증감 ➔ 최종)")
            st.dataframe(
                proj_change_sum_df, use_container_width=True, hide_index=True,
                column_config={
                    "최초배정액": st.column_config.NumberColumn("최초배정", format="₩%,d"),
                    "증액(+)": st.column_config.NumberColumn("증액(+)", format="₩%,d"),
                    "감액(-)": st.column_config.NumberColumn("감액(-)", format="₩%,d"),
                    "순증감액": st.column_config.NumberColumn("순증감액", format="₩%,d"),
                    "최종배정액": st.column_config.NumberColumn("최종배정", format="₩%,d"),
                }
            )

            st.markdown("##### 🔍 과제별 상세 내역 (세목 대조표 + 회차별 변경 목록)")
            proj_only = proj_change_sum_df[proj_change_sum_df["과제코드"] != "합계"]
            for idx_p, pr in proj_only.iterrows():
                p_name = pr["과제/사업단명"]
                p_code = pr["과제코드"]
                header_txt = f"📌 [{p_code}] {p_name} — 최초 {won_fn(pr['최초배정액'])} | 순증감 {_signed_won(pr['순증감액'], won_fn)} | 최종 {won_fn(pr['최종배정액'])} ({int(pr['변경건수'])}건)" if p_code else f"📌 {p_name} ({int(pr['변경건수'])}건)"
                with st.expander(header_txt, expanded=(idx_p == 0)):
                    c_left, c_right = st.columns([1.0, 1.2])
                    with c_left:
                        st.caption("▸ 세목별 최초 ➔ 누적증감 ➔ 최종")
                        sub_comp = proj_cat_comp_df[proj_cat_comp_df["과제/사업단명"] == p_name]
                        st.dataframe(
                            safe_cols_fn(sub_comp, ["비목", "보조세목", "최초배정액", "누적증감액", "최종배정액", "변경건수"]),
                            use_container_width=True, hide_index=True,
                            column_config={
                                "최초배정액": st.column_config.NumberColumn("최초", format="₩%,d"),
                                "누적증감액": st.column_config.NumberColumn("증감", format="₩%,d"),
                                "최종배정액": st.column_config.NumberColumn("최종", format="₩%,d"),
                            }
                        )
                    with c_right:
                        st.caption("▸ 회차별 변경 상세 목록")
                        sub_hist = h_src[h_src["과제/사업단명"] == p_name]
                        st.dataframe(
                            safe_cols_fn(sub_hist, ["변경회차", "변경일자", "비목", "보조세목", "증감액", "변경사유"]),
                            use_container_width=True, hide_index=True,
                            column_config={"증감액": st.column_config.NumberColumn("증감액", format="₩%,d")}
                        )

    # ----------------------------------------------------
    # 5. 출력 / 다운로드 버튼 영역
    # ----------------------------------------------------
    st.divider()
    dl1, dl2, dl3 = st.columns(3)

    html_report = _build_printable_html(
        report_title=report_title,
        cur_b=cur_b,
        selected_year_str=selected_year_str,
        year_period=year_periods.get(active_year, ""),
        base_date_str=base_date.strftime("%Y-%m-%d"),
        author_str=author_str,
        summary_stats=summary_stats,
        proj_df=proj_rep_with_tot,
        cat_df=cat_rep_with_tot,
        cat_mode=cat_mode,
        include_hist=include_hist,
        round_filter_label=round_filter_label,
        round_sum_df=round_sum_df,
        proj_change_sum_df=proj_change_sum_df,
        proj_cat_comp_df=proj_cat_comp_df,
        hist_df=h_src,
        include_all_biz_hist=include_all_biz_hist,
        all_biz_sum_df=all_biz_sum_df,
        all_biz_hist_df=h_year_all if include_all_biz_hist else pd.DataFrame(),
        memo_text=memo_text,
        won_fn=won_fn
    )

    with dl1:
        st.download_button(
            label="🖨️ A4 인쇄/PDF용 통합 보고서 (.html)",
            data=html_report.encode("utf-8"),
            file_name=f"집행및예산변경보고서_{cur_b}_{selected_year_str}_{base_date.strftime('%Y%m%d')}.html",
            mime="text/html",
            use_container_width=True
        )
        st.caption("다운로드 후 더블클릭 → 우측 상단 [인쇄 / PDF 저장] 클릭")

    xls_buf = io.BytesIO()
    with pd.ExcelWriter(xls_buf, engine="openpyxl") as writer:
        pd.DataFrame([
            {"구분": "총 가용예산", "금액(원)": tot_budget, "비고": f"당해 {won_fn(alloc_final)} + 이월 {won_fn(carry)}"},
            {"구분": "총 지출금액", "금액(원)": tot_spent, "비고": f"당해 {won_fn(alloc_spent)} + 이월 {won_fn(carry_spent)}"},
            {"구분": "총 남은잔액", "금액(원)": tot_bal, "비고": f"통합 집행률 {tot_rate:.1f}%"},
            {"구분": "결재대기·보완요청", "금액(원)": pending_amt, "비고": f"{pending_cnt}건"}
        ]).to_excel(writer, sheet_name="1_총괄요약", index=False)
        proj_rep_with_tot.to_excel(writer, sheet_name="2_과제별_집행현황", index=False)
        cat_rep_with_tot.to_excel(writer, sheet_name="3_비목별_집행현황", index=False)
        if include_hist and not h_src.empty:
            round_sum_df.to_excel(writer, sheet_name="4_예산변경_회차요약", index=False)
            safe_cols_fn(h_src, ["변경회차", "변경일자", "과제/사업단명", "비목", "보조비목", "보조세목", "증감액", "변경사유"]).to_excel(writer, sheet_name="5_예산변경_사업전체상세", index=False)
            proj_change_sum_df.to_excel(writer, sheet_name="6_예산변경_과제별요약", index=False)
            proj_cat_comp_df.to_excel(writer, sheet_name="7_예산변경_과제세목대조", index=False)
        if include_all_biz_hist and not h_year_all.empty:
            all_biz_sum_df.to_excel(writer, sheet_name="8_전체사업별_변경요약", index=False)
            safe_cols_fn(h_year_all, ["사업명", "변경회차", "변경일자", "과제/사업단명", "비목", "보조비목", "보조세목", "증감액", "변경사유"]).to_excel(writer, sheet_name="9_전체사업_변경상세", index=False)

    with dl2:
        st.download_button(
            label="📊 보고용 요약·변경 엑셀 (.xlsx)",
            data=xls_buf.getvalue(),
            file_name=f"집행및예산변경표_{cur_b}_{selected_year_str}_{base_date.strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )
        st.caption("집행표 + 회차요약 + 사업전체 + 과제별 시트가 모두 생성됩니다.")

    with dl3:
        with st.expander("📋 한글(HWP)·노션용 텍스트 복사", expanded=False):
            copy_block = f"[{report_title}]\n기준일자: {base_date.strftime('%Y.%m.%d.')} | 작성: {author_str}\n\n{memo_text}"
            st.code(copy_block, language="text")