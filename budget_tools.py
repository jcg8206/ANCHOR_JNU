import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime
import io
import re
import hashlib

# ====================================================
# 전남대 앵커사업단 | 예산 변경 사전 검증기 & 장부 자동 대조 모듈
# ====================================================

CNU_DARK = "#003D22"
CNU_PRIMARY = "#006837"
CNU_GOLD = "#B8860B"
CNU_DANGER = "#DC2626"

RECON_HEADER_KWS = [
    "집행일자", "지출일자", "지급일자", "결의일자", "거래일자", "이체일자", "승인일자", "일자",
    "집행금액", "지출액", "지출금액", "지급액", "지급금액", "결의금액", "합계금액", "금액",
    "집행용도", "적요", "지출내역", "품명", "거래처", "지출처", "수령인", "프로그램예산", "지출비목"
]

RECON_PRESETS = {
    "date": ["집행일자", "지출일자", "지급일자", "이체일자", "결의일자", "거래일자", "승인일자", "일자"],
    "amount": ["집행금액", "지출액", "지출금액", "지급액", "지급금액", "결의금액", "합계금액", "집행합계", "공급대가", "금액"],
    "desc": ["집행용도", "지출처/적요", "적요", "지출내역", "집행내역", "지출건명", "건명", "품명", "내용"],
    "vendor": ["거래처명", "거래처", "지출처", "지급처", "수령인", "채주명", "채주", "업체명"],
    "bimok": ["프로그램예산명", "프로그램예산", "비목명", "비목"],
    "bojo_bimok": ["지출비목명", "지출비목", "보조비목명", "보조비목", "보조세목"]
}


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


def _parse_date(val):
    if pd.isna(val):
        return ""
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none", "nat"):
        return ""
    digits = re.sub(r"\D", "", s)
    if len(digits) == 8 and digits.startswith(("19", "20")):
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    try:
        fval = float(s)
        if 30000 <= fval <= 65000:
            dt = pd.to_datetime(fval, unit="D", origin="1899-12-30", errors="coerce")
            if pd.notna(dt):
                return dt.strftime("%Y-%m-%d")
    except Exception:
        pass
    dt = pd.to_datetime(s.replace(".", "-").replace("/", "-"), errors="coerce")
    return dt.strftime("%Y-%m-%d") if pd.notna(dt) else ""


def _parse_amount(val):
    if pd.isna(val):
        return 0
    s = str(val).strip()
    if not s or s.lower() in ("nan", "none"):
        return 0
    s = s.replace(",", "").replace("₩", "").replace("원", "").replace(" ", "")
    try:
        return int(round(float(s)))
    except Exception:
        return 0


def _detect_header_row(file_bytes, filename, sheet_name=None):
    is_csv = filename.lower().endswith(".csv")
    raw_df = None
    if is_csv:
        for enc in ("utf-8-sig", "cp949", "euc-kr"):
            try:
                raw_df = pd.read_csv(io.BytesIO(file_bytes), header=None, nrows=15, dtype=str, encoding=enc)
                break
            except Exception:
                continue
    else:
        try:
            raw_df = pd.read_excel(io.BytesIO(file_bytes), sheet_name=sheet_name, header=None, nrows=15, dtype=str)
        except Exception:
            return 0

    if raw_df is None or raw_df.empty:
        return 0

    best_row, best_score = 0, -1
    for r_idx in range(len(raw_df)):
        row_vals = [str(x).strip() for x in raw_df.iloc[r_idx].tolist() if pd.notna(x)]
        score = sum(1 for cell in row_vals if any(kw in cell.replace(" ", "") for kw in RECON_HEADER_KWS))
        if score > best_score:
            best_score = score
            best_row = r_idx
    return best_row if best_score >= 2 else 0


def _read_table(file_bytes, filename, sheet_name=None, header_row=0):
    is_csv = filename.lower().endswith(".csv")
    if is_csv:
        df = None
        last_err = None
        for enc in ("utf-8-sig", "cp949", "euc-kr"):
            try:
                df = pd.read_csv(io.BytesIO(file_bytes), header=header_row, dtype=str, encoding=enc)
                break
            except Exception as e:
                last_err = e
        if df is None:
            raise ValueError(f"CSV 인코딩을 읽을 수 없습니다: {last_err}")
    else:
        df = pd.read_excel(io.BytesIO(file_bytes), sheet_name=sheet_name, header=header_row, dtype=str)

    new_cols, seen = [], {}
    for i, c in enumerate(df.columns):
        cname = str(c).strip().replace("\n", " ")
        if not cname or cname.startswith("Unnamed:"):
            cname = f"열_{i+1}"
        if cname in seen:
            seen[cname] += 1
            cname = f"{cname}_{seen[cname]}"
        else:
            seen[cname] = 1
        new_cols.append(cname)
    df.columns = new_cols
    return df.dropna(how="all").reset_index(drop=True)


def _guess_col(columns, keywords, exclude=None):
    exclude = exclude or []
    for kw in keywords:
        for col in columns:
            c_ns = col.replace(" ", "")
            if any(ex in c_ns for ex in exclude):
                continue
            if c_ns == kw:
                return col
    for kw in keywords:
        for col in columns:
            c_ns = col.replace(" ", "")
            if any(ex in c_ns for ex in exclude):
                continue
            if kw in c_ns:
                return col
    return "(선택 안 함)"


# ====================================================
# 기능 1: 예산 변경 사전 검증기 (시뮬레이터)
# ====================================================
def render_budget_change_simulator(
    cur_b,
    selected_year_str,
    selected_proj,
    change_round_opts,
    default_round_idx,
    apply_bd_hist_fn,
    sort_by_master_fn,
    safe_max_no_fn,
    save_and_sync_fn,
    won_fn
):
    st.markdown(f"###### 🧪 [{selected_proj}] 예산 변경 사전 검증기 (시뮬레이터)")
    st.caption(
        "💡 여러 세목의 증액(+)·감액(-)을 한꺼번에 미리 입력해 보고, **기지출 초과 여부 · 품의중 잔액 부족 · 전용 차액 0원 일치**를 사전 검증한 뒤 한 번에 확정할 수 있습니다."
    )

    sim_c1, sim_c2 = st.columns([1.6, 1.4])
    with sim_c1:
        sim_mode = st.radio(
            "검증 기준 선택",
            ["🔀 세목 간 전용 (순 차액 0원 필수)", "➕/➖ 추경 · 삭감 포함 (총액 변동 허용)"],
            horizontal=True,
            key=f"sim_mode_{cur_b}_{selected_proj}_{selected_year_str}"
        )
    with sim_c2:
        show_all_cats = st.checkbox(
            "미편성 세목(0원)도 목록에 모두 표시",
            value=False,
            key=f"sim_all_cats_{cur_b}_{selected_proj}_{selected_year_str}"
        )

    bd_calc = apply_bd_hist_fn(st.session_state["budget_details"], st.session_state["budget_history"])
    proj_bd = bd_calc[
        (bd_calc["사업명"] == cur_b) &
        (bd_calc["집행차수"] == selected_year_str) &
        (bd_calc["과제/사업단명"] == selected_proj)
    ].copy() if not bd_calc.empty else pd.DataFrame()

    e_df = st.session_state["expenses"]
    proj_exp = e_df[
        (e_df["사업명"] == cur_b) &
        (e_df["집행차수"] == selected_year_str) &
        (e_df["과제/사업단명"] == selected_proj)
    ].copy() if not e_df.empty else pd.DataFrame()

    if not proj_exp.empty:
        if "재원구분" not in proj_exp.columns:
            proj_exp["재원구분"] = "당해 배정액"
        proj_exp_alloc = proj_exp[proj_exp["재원구분"] == "당해 배정액"]
        actual_exp = proj_exp_alloc[~proj_exp_alloc["지급상태"].isin(["지출예정(품의중)", "지급취소"])]
        planned_exp = proj_exp_alloc[proj_exp_alloc["지급상태"] == "지출예정(품의중)"]

        e_act_sum = actual_exp.groupby(["비목", "보조비목", "보조세목"])["지출액"].sum().reset_index().rename(columns={"지출액": "당해기지출"})
        e_pln_sum = planned_exp.groupby(["비목", "보조비목", "보조세목"])["지출액"].sum().reset_index().rename(columns={"지출액": "지출예정액"})
    else:
        e_act_sum = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "당해기지출"])
        e_pln_sum = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "지출예정액"])

    # 기본 세목 목록 구성
    c_master = st.session_state.get("categories", pd.DataFrame())
    if show_all_cats and not c_master.empty:
        base_cats = c_master[["비목", "보조비목", "보조세목"]].drop_duplicates().copy()
        if not proj_bd.empty:
            base_cats = pd.concat([base_cats, proj_bd[["비목", "보조비목", "보조세목"]]], ignore_index=True).drop_duplicates()
    else:
        if not proj_bd.empty:
            base_cats = proj_bd[["비목", "보조비목", "보조세목"]].drop_duplicates().copy()
        elif not c_master.empty:
            base_cats = c_master[["비목", "보조비목", "보조세목"]].drop_duplicates().copy()
        else:
            st.info("편성된 세목이 없습니다. 먼저 세목 예산을 편성해 주세요.")
            return

    if not proj_bd.empty:
        proj_bd["현재당해예산"] = pd.to_numeric(proj_bd["최초배정액"], errors="coerce").fillna(0).astype(int) + pd.to_numeric(proj_bd["예산증감액"], errors="coerce").fillna(0).astype(int)
        bd_slim = proj_bd.groupby(["비목", "보조비목", "보조세목"])["현재당해예산"].sum().reset_index()
    else:
        bd_slim = pd.DataFrame(columns=["비목", "보조비목", "보조세목", "현재당해예산"])

    sim_df = pd.merge(base_cats, bd_slim, on=["비목", "보조비목", "보조세목"], how="left")
    sim_df = pd.merge(sim_df, e_act_sum, on=["비목", "보조비목", "보조세목"], how="left")
    sim_df = pd.merge(sim_df, e_pln_sum, on=["비목", "보조비목", "보조세목"], how="left")
    sim_df = sim_df.fillna({"현재당해예산": 0, "당해기지출": 0, "지출예정액": 0})

    for col in ["현재당해예산", "당해기지출", "지출예정액"]:
        sim_df[col] = pd.to_numeric(sim_df[col], errors="coerce").fillna(0).astype(int)

    sim_df["현재실질잔액"] = sim_df["현재당해예산"] - sim_df["당해기지출"] - sim_df["지출예정액"]
    sim_df["변경증감액"] = 0
    sim_df["개별사유"] = ""
    sim_df = sort_by_master_fn(sim_df, c_master)

    edited_sim = st.data_editor(
        sim_df[["비목", "보조비목", "보조세목", "현재당해예산", "당해기지출", "지출예정액", "현재실질잔액", "변경증감액", "개별사유"]],
        use_container_width=True,
        hide_index=True,
        height=310,
        disabled=["비목", "보조비목", "보조세목", "현재당해예산", "당해기지출", "지출예정액", "현재실질잔액"],
        column_config={
            "현재당해예산": st.column_config.NumberColumn("현재 당해예산", format="₩%,d"),
            "당해기지출": st.column_config.NumberColumn("기지출액", format="₩%,d"),
            "지출예정액": st.column_config.NumberColumn("품의중(예정)", format="₩%,d"),
            "현재실질잔액": st.column_config.NumberColumn("현재 실질잔액", format="₩%,d"),
            "변경증감액": st.column_config.NumberColumn("✏️ 변경 증감액 (+/-)", format="₩%,d", step=100000),
            "개별사유": st.column_config.TextColumn("✏️ 개별 사유 (선택)")
        },
        key=f"sim_editor_{cur_b}_{selected_proj}_{selected_year_str}_{show_all_cats}"
    )

    # 실시간 검증 계산
    eval_df = edited_sim.copy()
    eval_df["변경증감액"] = pd.to_numeric(eval_df["변경증감액"], errors="coerce").fillna(0).astype(int)
    changed = eval_df[eval_df["변경증감액"] != 0].copy()

    if changed.empty:
        st.info("👆 위 표의 **`✏️ 변경 증감액 (+/-)`** 칸에 감액(`-`) 또는 증액(`+`) 금액을 입력하면 실시간 검증 결과가 표시됩니다.")
        return

    changed["변경후_예산"] = changed["현재당해예산"] + changed["변경증감액"]
    changed["변경후_장부잔액"] = changed["변경후_예산"] - changed["당해기지출"]
    changed["변경후_실질잔액"] = changed["변경후_예산"] - changed["당해기지출"] - changed["지출예정액"]

    def _judge(r):
        if r["변경후_예산"] < 0:
            return "🚫 불가 (예산 마이너스)"
        if r["변경후_장부잔액"] < 0:
            return f"🚫 불가 (기지출 초과 {won_fn(abs(r['변경후_장부잔액']))})"
        if r["변경후_실질잔액"] < 0:
            return f"⚠️ 주의 (품의중 포함 시 {won_fn(abs(r['변경후_실질잔액']))} 부족)"
        return "✅ 통과"

    changed["검증결과"] = changed.apply(_judge, axis=1)

    tot_pos = int(changed[changed["변경증감액"] > 0]["변경증감액"].sum())
    tot_neg = int(changed[changed["변경증감액"] < 0]["변경증감액"].sum())
    net_diff = tot_pos + tot_neg
    hard_errors = changed[changed["검증결과"].str.startswith("🚫")]
    soft_warns = changed[changed["검증결과"].str.startswith("⚠️")]
    is_transfer_mode = "세목 간 전용" in sim_mode
    net_error = is_transfer_mode and (net_diff != 0)

    sm1, sm2, sm3, sm4 = st.columns(4)
    sm1.metric("변경 대상 세목", f"{len(changed)}개")
    sm2.metric("총 증액 (+)", f"+{won_fn(tot_pos)}")
    sm3.metric("총 감액 (-)", f"-{won_fn(abs(tot_neg))}")
    sm4.metric("순 차액 (증액+감액)", _signed_won(net_diff, won_fn), "전용 균형 일치 ✅" if net_diff == 0 else ("차액 조정 필요 🚫" if is_transfer_mode else "총액 변동"))

    st.markdown("###### 📋 변경안 사전 검증 결과 (변경 전 ➔ 변경 후)")
    st.dataframe(
        changed[["비목", "보조세목", "현재당해예산", "변경증감액", "변경후_예산", "당해기지출", "지출예정액", "변경후_실질잔액", "검증결과"]],
        use_container_width=True, hide_index=True,
        column_config={
            "현재당해예산": st.column_config.NumberColumn("변경 전", format="₩%,d"),
            "변경증감액": st.column_config.NumberColumn("증감액", format="₩%,d"),
            "변경후_예산": st.column_config.NumberColumn("변경 후", format="₩%,d"),
            "당해기지출": st.column_config.NumberColumn("기지출", format="₩%,d"),
            "지출예정액": st.column_config.NumberColumn("품의중", format="₩%,d"),
            "변경후_실질잔액": st.column_config.NumberColumn("변경 후 실질잔액", format="₩%,d"),
        }
    )

    if not hard_errors.empty:
        st.error("🚫 **기지출액 초과 또는 예산 마이너스 항목이 있어 확정할 수 없습니다.** 감액 금액을 줄여 주세요.")
    if net_error:
        st.error(f"🚫 **세목 간 전용 모드에서는 순 차액이 ₩0이어야 합니다.** 현재 차액: **{_signed_won(net_diff, won_fn)}**")
    if not soft_warns.empty:
        st.warning("⚠️ **품의중(지출예정) 금액을 포함하면 잔액이 부족해지는 세목이 있습니다.** 품의 금액 조정이 필요한지 확인해 주세요.")

    can_apply = hard_errors.empty and (not net_error)

    ap1, ap2, ap3 = st.columns([0.85, 1.0, 2.15])
    with ap1:
        sim_round = st.selectbox("🏷️ 확정 회차", options=change_round_opts, index=default_round_idx, key=f"sim_rnd_{selected_proj}")
    with ap2:
        sim_date = st.date_input("📅 변경(결재) 일자", datetime.now(), key=f"sim_dt_{selected_proj}")
    with ap3:
        sim_reason = st.text_input("📝 공통 변경 사유 / 결재번호", placeholder="예: 3차 예산변경(전용) 결재 26-021", key=f"sim_rsn_{selected_proj}")

    if st.button(
        f"✅ 검증 완료된 {len(changed)}개 세목 변경안 [{sim_round}] 일괄 확정",
        disabled=not can_apply,
        use_container_width=True,
        key=f"btn_apply_sim_{selected_proj}"
    ):
        main_h = st.session_state["budget_history"].copy()
        max_no = safe_max_no_fn(main_h)
        new_rows = []
        for _, r in changed.iterrows():
            max_no += 1
            indiv = str(r.get("개별사유", "")).strip()
            rsn = f"{sim_reason.strip()} ({indiv})".strip() if (sim_reason.strip() and indiv) else (indiv or sim_reason.strip() or f"{sim_round} 시뮬레이터 일괄변경")
            new_rows.append({
                "No": max_no,
                "사업명": cur_b,
                "집행차수": selected_year_str,
                "변경회차": sim_round,
                "변경일자": str(sim_date),
                "과제/사업단명": selected_proj,
                "비목": str(r["비목"]).strip(),
                "보조비목": str(r["보조비목"]).strip(),
                "보조세목": str(r["보조세목"]).strip(),
                "증감액": int(r["변경증감액"]),
                "변경사유": rsn
            })
        st.session_state["budget_history"] = pd.concat([main_h, pd.DataFrame(new_rows)], ignore_index=True)
        save_and_sync_fn(f"✅ [{sim_round}] {len(new_rows)}건의 예산 변경안이 검증 후 일괄 반영되었습니다!")
        st.session_state.pop(f"sim_editor_{cur_b}_{selected_proj}_{selected_year_str}_{show_all_cats}", None)
        st.rerun()


# ====================================================
# 기능 2: 산단 · e나라도움 ↔ 시스템 장부 자동 대조 (대사)
# ====================================================
def render_reconciliation_tool(cur_b, selected_year_str, proj_list, won_fn):
    st.markdown(f"##### 🔍 [{cur_b}] {selected_year_str} 산학협력단 · e나라도움 ↔ 시스템 장부 자동 대조")
    st.caption(
        "💡 산단이나 e나라도움 엑셀을 올리면 현재 시스템 지출 장부와 **일자 · 금액**을 1:1 자동 매칭하여 **누락 건 · 미반영 건 · 일자 차이**를 바로 찾아냅니다."
    )

    rc1, rc2, rc3 = st.columns([1.6, 1.0, 1.0])
    with rc1:
        scope_opts = ["전체 과제 통합 대조"] + proj_list
        sel_scope = st.selectbox("🎯 대조 대상 범위", options=scope_opts, key=f"recon_scope_{cur_b}_{selected_year_str}")
    with rc2:
        day_tol = st.number_input("일자 허용 오차(±일)", min_value=0, max_value=14, value=3, step=1, key="recon_day_tol", help="카드 승인일과 지급일 차이 등을 고려해 ±3일 이내 동일 금액도 매칭합니다.")
    with rc3:
        st.write("")
        st.caption("※ `지급취소` 건은 대조에서 자동 제외됩니다.")

    up_file = st.file_uploader(
        "산학협력단 또는 e나라도움 지출 엑셀(.xlsx, .csv) 업로드",
        type=["xlsx", "csv"],
        key=f"recon_uploader_{cur_b}_{selected_year_str}_{sel_scope}"
    )
    if up_file is None:
        return

    file_bytes = up_file.getvalue()
    filename = up_file.name
    is_csv = filename.lower().endswith(".csv")

    sheet_name = None
    if not is_csv:
        try:
            xl = pd.ExcelFile(io.BytesIO(file_bytes))
            sheet_names = xl.sheet_names
        except Exception as e:
            st.error(f"❌ 엑셀 파일을 열 수 없습니다. (구형 `.xls` 파일은 `.xlsx`로 다시 저장해 올려주세요)\n\n상세: {e}")
            return
    else:
        sheet_names = []

    hc1, hc2 = st.columns([1.8, 1.0])
    with hc1:
        if not is_csv:
            sheet_name = st.selectbox("📄 시트 선택", sheet_names, key=f"recon_sheet_{filename}")
            auto_hdr = _detect_header_row(file_bytes, filename, sheet_name=sheet_name)
        else:
            st.text_input("📄 파일 형식", value="CSV 파일", disabled=True)
            auto_hdr = _detect_header_row(file_bytes, filename, sheet_name=None)
    with hc2:
        header_row = st.number_input("헤더 시작 행 (0=첫줄)", min_value=0, max_value=30, value=int(auto_hdr), step=1, key=f"recon_hdr_{filename}_{sheet_name}")

    try:
        raw_df = _read_table(file_bytes, filename, sheet_name=sheet_name, header_row=int(header_row))
    except Exception as e:
        st.error(f"❌ 파일 읽기 오류: {e}")
        return

    if raw_df.empty:
        st.warning("데이터가 없습니다. '헤더 시작 행'을 확인해 주세요.")
        return

    col_opts = ["(선택 안 함)"] + raw_df.columns.tolist()
    sig = hashlib.md5(f"{cur_b}|{selected_year_str}|{filename}|{sheet_name}|{header_row}".encode("utf-8")).hexdigest()[:8]

    def _idx(guess):
        return col_opts.index(guess) if guess in col_opts else 0

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        c_date = st.selectbox("📅 지출일자 *", col_opts, index=_idx(_guess_col(raw_df.columns, RECON_PRESETS["date"])), key=f"rm_d_{sig}")
    with m2:
        c_amt = st.selectbox("💰 지출액 *", col_opts, index=_idx(_guess_col(raw_df.columns, RECON_PRESETS["amount"], exclude=["예산", "배정", "잔액"])), key=f"rm_a_{sig}")
    with m3:
        c_desc = st.selectbox("📝 적요/집행용도", col_opts, index=_idx(_guess_col(raw_df.columns, RECON_PRESETS["desc"])), key=f"rm_desc_{sig}")
    with m4:
        c_vend = st.selectbox("🏪 거래처명 (선택)", col_opts, index=_idx(_guess_col(raw_df.columns, RECON_PRESETS["vendor"])), key=f"rm_v_{sig}")

    if c_amt == "(선택 안 함)":
        st.warning("⚠️ **[지출액]** 컬럼을 선택해 주세요.")
        return

    # 1. 엑셀 데이터 정규화 (합계/0원 제외)
    excel_rows = []
    summary_words = ("합계", "소계", "총계", "누계", "계")
    for idx, row in raw_df.iterrows():
        first_cell = str(row.iloc[0]).strip() if len(row) > 0 and pd.notna(row.iloc[0]) else ""
        sample_txt = " ".join(str(x).strip() for x in row.tolist()[:4] if pd.notna(x))
        if first_cell in summary_words or any(w in sample_txt for w in ("합계", "총계", "소계")):
            continue
        amt = _parse_amount(row[c_amt])
        if amt <= 0:
            continue
        dt_str = _parse_date(row[c_date]) if c_date != "(선택 안 함)" else ""
        desc_v = str(row[c_desc]).strip() if (c_desc != "(선택 안 함)" and pd.notna(row[c_desc])) else ""
        vend_v = str(row[c_vend]).strip() if (c_vend != "(선택 안 함)" and pd.notna(row[c_vend])) else ""
        full_desc = f"[{vend_v}] {desc_v}" if (vend_v and desc_v and vend_v not in desc_v) else (desc_v or vend_v or "-")
        excel_rows.append({"엑셀행": idx + int(header_row) + 2, "엑셀_일자": dt_str, "엑셀_금액": amt, "엑셀_적요": full_desc})

    ex_df = pd.DataFrame(excel_rows)
    if ex_df.empty:
        st.warning("엑셀에서 유효한 지출 행을 찾지 못했습니다.")
        return

    # 2. 시스템 지출 데이터 준비
    sys_all = st.session_state.get("expenses", pd.DataFrame())
    sys_df = sys_all[
        (sys_all["사업명"] == cur_b) &
        (sys_all["집행차수"] == selected_year_str) &
        (sys_all["지급상태"] != "지급취소")
    ].copy() if not sys_all.empty else pd.DataFrame()

    if sel_scope != "전체 과제 통합 대조" and not sys_df.empty:
        sys_df = sys_df[sys_df["과제/사업단명"] == sel_scope].copy()

    sys_actual = sys_df[sys_df["지급상태"] != "지출예정(품의중)"].reset_index(drop=True) if not sys_df.empty else pd.DataFrame()
    sys_planned = sys_df[sys_df["지급상태"] == "지출예정(품의중)"].reset_index(drop=True) if not sys_df.empty else pd.DataFrame()

    # 3. 1:1 매칭 엔진 (1차: 완전일치 -> 2차: 일자허용오차 이내 금액일치)
    matched_list = []
    used_sys_idx = set()
    used_ex_idx = set()

    def _to_dt(s):
        try:
            return datetime.strptime(str(s)[:10], "%Y-%m-%d")
        except Exception:
            return None

    # 1차: 날짜 + 금액 완전 일치
    for ex_i, er in ex_df.iterrows():
        if sys_actual.empty:
            break
        cand = sys_actual[
            (~sys_actual.index.isin(used_sys_idx)) &
            (sys_actual["지출액"].astype(int) == int(er["엑셀_금액"])) &
            (sys_actual["지출일자"].astype(str).str[:10] == str(er["엑셀_일자"])[:10])
        ]
        if not cand.empty:
            s_i = cand.index[0]
            sr = sys_actual.loc[s_i]
            used_sys_idx.add(s_i)
            used_ex_idx.add(ex_i)
            matched_list.append({
                "매칭상태": "🟢 완전일치",
                "엑셀_일자": er["엑셀_일자"], "시스템_일자": sr["지출일자"],
                "금액": int(er["엑셀_금액"]),
                "과제/사업단명": sr["과제/사업단명"], "보조세목": sr["보조세목"],
                "엑셀_적요": er["엑셀_적요"], "시스템_적요": sr["지출처/적요"], "지급상태": sr["지급상태"]
            })

    # 2차: 금액 일치 + 날짜 ±day_tol일 이내
    if day_tol > 0 and not sys_actual.empty:
        for ex_i, er in ex_df.iterrows():
            if ex_i in used_ex_idx:
                continue
            ex_dt = _to_dt(er["엑셀_일자"])
            cand = sys_actual[
                (~sys_actual.index.isin(used_sys_idx)) &
                (sys_actual["지출액"].astype(int) == int(er["엑셀_금액"]))
            ]
            best_si, best_diff = None, 999
            for s_i, sr in cand.iterrows():
                s_dt = _to_dt(sr["지출일자"])
                if ex_dt and s_dt:
                    diff = abs((ex_dt - s_dt).days)
                    if diff <= int(day_tol) and diff < best_diff:
                        best_diff = diff
                        best_si = s_i
            if best_si is not None:
                sr = sys_actual.loc[best_si]
                used_sys_idx.add(best_si)
                used_ex_idx.add(ex_i)
                matched_list.append({
                    "매칭상태": f"🟡 일자차이({best_diff}일)",
                    "엑셀_일자": er["엑셀_일자"], "시스템_일자": sr["지출일자"],
                    "금액": int(er["엑셀_금액"]),
                    "과제/사업단명": sr["과제/사업단명"], "보조세목": sr["보조세목"],
                    "엑셀_적요": er["엑셀_적요"], "시스템_적요": sr["지출처/적요"], "지급상태": sr["지급상태"]
                })

    missing_in_sys = ex_df[~ex_df.index.isin(used_ex_idx)].copy().reset_index(drop=True)
    only_in_sys = sys_actual[~sys_actual.index.isin(used_sys_idx)].copy().reset_index(drop=True) if not sys_actual.empty else pd.DataFrame()
    matched_df = pd.DataFrame(matched_list)

    # 4. 대조 요약 메트릭
    ex_sum = int(ex_df["엑셀_금액"].sum())
    sys_sum = int(sys_actual["지출액"].sum()) if not sys_actual.empty else 0
    diff_sum = ex_sum - sys_sum
    pln_sum = int(sys_planned["지출액"].sum()) if not sys_planned.empty else 0

    st.divider()
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("엑셀 총 지출액", won_fn(ex_sum), f"{len(ex_df)}건")
    k2.metric("시스템 실제 지출액", won_fn(sys_sum), f"{len(sys_actual)}건 (품의중 {len(sys_planned)}건 별도)")
    k3.metric("총액 차액 (엑셀-시스템)", _signed_won(diff_sum, won_fn), "총액 일치 ✅" if diff_sum == 0 else "확인 필요 ⚠️")
    k4.metric("매칭 요약", f"일치 {len(matched_df)}건", f"시스템누락 {len(missing_in_sys)} / 미반영 {len(only_in_sys)}")

    rt1, rt2, rt3, rt4 = st.tabs([
        f"🔴 시스템 누락 ({len(missing_in_sys)}건)",
        f"🟠 엑셀 미반영 ({len(only_in_sys)}건)",
        f"🟢 일치 내역 ({len(matched_df)}건)",
        f"🟣 품의중(지출예정) ({len(sys_planned)}건)"
    ])

    with rt1:
        st.caption("산단/e나라도움 엑셀에는 있지만 시스템 장부에서 찾지 못한 건입니다. 누락된 지출은 옆의 **[📤 엑셀 일괄 업로드]** 탭에서 등록할 수 있습니다.")
        if not missing_in_sys.empty:
            st.dataframe(missing_in_sys, use_container_width=True, hide_index=True, column_config={"엑셀_금액": st.column_config.NumberColumn("지출액", format="₩%,d")})
        else:
            st.success("✅ 시스템에 누락된 엑셀 지출 건이 없습니다!")

    with rt2:
        st.caption("시스템 장부에는 입력되어 있지만 업로드한 엑셀에서는 찾지 못한 건입니다. (아직 지급 전이거나 금액/일자 오기입 확인)")
        if not only_in_sys.empty:
            st.dataframe(
                only_in_sys[["지출일자", "과제/사업단명", "비목", "보조세목", "지출액", "지출처/적요", "지급상태", "비고"]],
                use_container_width=True, hide_index=True,
                column_config={"지출액": st.column_config.NumberColumn("지출액", format="₩%,d")}
            )
        else:
            st.success("✅ 엑셀과 대조해 미반영된 시스템 지출 건이 없습니다!")

    with rt3:
        if not matched_df.empty:
            st.dataframe(matched_df, use_container_width=True, hide_index=True, column_config={"금액": st.column_config.NumberColumn("지출액", format="₩%,d")})
        else:
            st.info("일치하는 내역이 없습니다.")

    with rt4:
        st.caption(f"현재 `지출예정(품의중)` 상태로 등록된 건({won_fn(pln_sum)})입니다. 실제 지급이 완료되어 위 '시스템 누락'에 올라왔다면 기존 품의중 건을 삭제하거나 완료 처리해 주세요.")
        if not sys_planned.empty:
            st.dataframe(
                sys_planned[["지출일자", "과제/사업단명", "비목", "보조세목", "지출액", "지출처/적요", "비고"]],
                use_container_width=True, hide_index=True,
                column_config={"지출액": st.column_config.NumberColumn("예정액", format="₩%,d")}
            )
        else:
            st.info("등록된 지출예정(품의중) 건이 없습니다.")

    # 대조 결과 엑셀 다운로드
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        pd.DataFrame([
            {"구분": "엑셀 총 지출액", "건수": len(ex_df), "금액(원)": ex_sum},
            {"구분": "시스템 실제 지출액", "건수": len(sys_actual), "금액(원)": sys_sum},
            {"구분": "차액 (엑셀 - 시스템)", "건수": len(missing_in_sys) + len(only_in_sys), "금액(원)": diff_sum},
            {"구분": "지출예정(품의중)", "건수": len(sys_planned), "금액(원)": pln_sum}
        ]).to_excel(writer, sheet_name="1_대조요약", index=False)
        missing_in_sys.to_excel(writer, sheet_name="2_시스템누락", index=False)
        if not only_in_sys.empty:
            only_in_sys[["지출일자", "과제/사업단명", "비목", "보조세목", "지출액", "지출처/적요", "지급상태", "비고"]].to_excel(writer, sheet_name="3_엑셀미반영", index=False)
        if not matched_df.empty:
            matched_df.to_excel(writer, sheet_name="4_일치내역", index=False)

    st.download_button(
        label="📥 대조 결과 리포트 엑셀 다운로드 (.xlsx)",
        data=buf.getvalue(),
        file_name=f"장부대조결과_{cur_b}_{selected_year_str}_{datetime.now().strftime('%Y%m%d')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True
    )