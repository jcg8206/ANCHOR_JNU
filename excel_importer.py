import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime
import io
import re
import hashlib

# ====================================================
# e나라도움 / 산학협력단 엑셀 지출 일괄 업로드 모듈
# ====================================================

HEADER_KEYWORDS = [
    "집행일자", "지출일자", "지급일자", "결의일자", "거래일자", "이체일자", "승인일자", "일자",
    "집행금액", "지출액", "지출금액", "지급액", "지급금액", "결의금액", "합계금액", "금액",
    "집행용도", "적요", "지출내역", "품명", "거래처", "구입처", "지출처", "수령인",
    "프로그램예산", "지출비목", "비목", "보조비목", "보조세목", "세목", "예산과목", "계정과목"
]

COL_PRESETS = {
    "date": {
        "keywords": ["집행일자", "지출일자", "지급일자", "이체일자", "결의일자", "거래일자", "승인일자", "일자"],
        "exclude": []
    },
    "amount": {
        "keywords": ["집행금액", "지출액", "지출금액", "지급액", "지급금액", "결의금액", "합계금액", "집행합계", "공급대가", "금액"],
        "exclude": ["예산금액", "배정금액", "잔액"]
    },
    "desc": {
        "keywords": ["집행용도", "지출처/적요", "적요", "지출내역", "집행내역", "지출건명", "건명", "품명", "내용"],
        "exclude": []
    },
    "vendor": {
        "keywords": ["구입처명", "구입처", "구매처명", "구매처", "사용처", "납품업체", "공급업체", "공급자", "업체명", "상호", "거래처명", "거래처"],
        "exclude": []
    },
    # 산단 엑셀 '프로그램예산' -> 시스템 '비목'
    "bimok": {
        "keywords": ["프로그램예산명", "프로그램예산", "프로그램", "예산비목", "비목명", "비목", "관"],
        "exclude": ["지출비목", "보조비목", "세부비목", "보조세목"]
    },
    # 산단 엑셀 '지출비목' -> 시스템 '보조비목'
    "bojo_bimok": {
        "keywords": ["지출비목명", "지출비목", "보조비목명", "보조비목", "세부비목", "항", "목"],
        "exclude": ["프로그램", "보조세목"]
    },
    "bojo_semok": {
        "keywords": ["보조세목명", "보조세목", "세목명", "세목", "세세목", "예산과목", "계정과목"],
        "exclude": ["프로그램", "지출비목", "보조비목"]
    },
    "status": {
        "keywords": ["진행구분", "진행상태", "집행상태", "지급상태", "결재상태", "상태"],
        "exclude": []
    },
    "note": {
        "keywords": ["증빙유형", "증빙구분", "결제수단", "결의번호", "문서번호", "비고"],
        "exclude": []
    }
}


def _norm_text(s):
    if pd.isna(s):
        return ""
    s = str(s).strip()
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = re.sub(r"[\s\-_./·•]", "", s)
    return s.lower()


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
    s_clean = s.replace(".", "-").replace("/", "-")
    dt = pd.to_datetime(s_clean, errors="coerce")
    if pd.notna(dt):
        return dt.strftime("%Y-%m-%d")
    return ""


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
        score = 0
        for cell in row_vals:
            c_no_space = cell.replace(" ", "")
            if any(kw in c_no_space for kw in HEADER_KEYWORDS):
                score += 1
        if score > best_score:
            best_score = score
            best_row = r_idx
    return best_row if best_score >= 2 else 0


def _read_table(file_bytes, filename, sheet_name=None, header_row=0):
    is_csv = filename.lower().endswith(".csv")
    if is_csv:
        last_err = None
        df = None
        for enc in ("utf-8-sig", "cp949", "euc-kr"):
            try:
                df = pd.read_csv(io.BytesIO(file_bytes), header=header_row, dtype=str, encoding=enc)
                break
            except Exception as e:
                last_err = e
                df = None
        if df is None:
            raise ValueError(f"CSV 인코딩을 읽을 수 없습니다: {last_err}")
    else:
        df = pd.read_excel(io.BytesIO(file_bytes), sheet_name=sheet_name, header=header_row, dtype=str)

    new_cols = []
    seen = {}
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


def _guess_column(columns, preset_key):
    cfg = COL_PRESETS[preset_key]
    keywords = cfg["keywords"]
    excludes = cfg.get("exclude", [])

    def _is_excluded(col_no_space):
        return any(ex in col_no_space for ex in excludes)

    # 1순위: 정확 일치 (공백 제거)
    for kw in keywords:
        for col in columns:
            c_ns = col.replace(" ", "")
            if _is_excluded(c_ns):
                continue
            if c_ns == kw:
                return col

    # 2순위: 부분 포함
    for kw in keywords:
        for col in columns:
            c_ns = col.replace(" ", "")
            if _is_excluded(c_ns):
                continue
            if kw in c_ns:
                return col

    return "(선택 안 함)"


def _match_category(raw_b, raw_bb, raw_bs, cat_df, default_triple):
    """
    산단(프로그램예산->비목, 지출비목->보조비목) 및 e나라도움(비목/보조비목/보조세목)
    모두 기준표(categories.csv)에 맞춰 정확하게 매핑
    """
    if cat_df is None or cat_df.empty:
        return default_triple[0], default_triple[1], default_triple[2], "기본값"

    rb = str(raw_b or "").strip()
    rbb = str(raw_bb or "").strip()
    rbs = str(raw_bs or "").strip()

    n_b = _norm_text(rb)
    n_bb = _norm_text(rbb)
    n_bs = _norm_text(rbs)

    work = cat_df.copy()
    work["_nb"] = work["비목"].apply(_norm_text)
    work["_nbb"] = work["보조비목"].apply(_norm_text)
    work["_nbs"] = work["보조세목"].apply(_norm_text)

    # 1) 보조세목이 입력된 경우: 정확/정규화 일치 최우선
    if rbs:
        m = work[work["보조세목"].str.strip() == rbs]
        if not m.empty:
            r = m.iloc[0]
            return r["비목"], r["보조비목"], r["보조세목"], "✅ 자동매핑"
        if n_bs:
            m = work[work["_nbs"] == n_bs]
            if not m.empty:
                r = m.iloc[0]
                return r["비목"], r["보조비목"], r["보조세목"], "✅ 자동매핑"

    # 2) 산단 양식 핵심: 비목(프로그램예산) + 보조비목(지출비목) 동시 매칭
    if n_b and n_bb:
        m_exact = work[(work["_nb"] == n_b) & (work["_nbb"] == n_bb)]
        if not m_exact.empty:
            r = m_exact.iloc[0]
            tag = "✅ 자동매핑" if len(m_exact) == 1 else "🔹 세목확인필요"
            return r["비목"], r["보조비목"], r["보조세목"], tag

        # 비목이 부분 일치하면서 보조비목이 정확/부분 일치하는 경우
        m_sub = work[
            work["_nb"].apply(lambda x: len(x) >= 2 and (x in n_b or n_b in x)) &
            work["_nbb"].apply(lambda x: len(x) >= 2 and (x == n_bb or x in n_bb or n_bb in x))
        ]
        if not m_sub.empty:
            r = m_sub.iloc[0]
            tag = "✅ 자동매핑" if len(m_sub) == 1 else "🔹 세목확인필요"
            return r["비목"], r["보조비목"], r["보조세목"], tag

    # 3) 지출비목(보조비목) 단독 매칭 (기준표의 보조비목 또는 보조세목과 비교)
    if n_bb:
        m_bb = work[work["_nbb"] == n_bb]
        if not m_bb.empty:
            r = m_bb.iloc[0]
            tag = "✅ 자동매핑" if len(m_bb) == 1 else "🔹 세목확인필요"
            return r["비목"], r["보조비목"], r["보조세목"], tag

        m_bb_as_bs = work[work["_nbs"] == n_bb]
        if not m_bb_as_bs.empty:
            r = m_bb_as_bs.iloc[0]
            return r["비목"], r["보조비목"], r["보조세목"], "✅ 자동매핑"

        if len(n_bb) >= 2:
            m_bb_part = work[work["_nbb"].apply(lambda x: len(x) >= 2 and (x in n_bb or n_bb in x))]
            if not m_bb_part.empty:
                r = m_bb_part.iloc[0]
                tag = "🔹 유사매핑" if len(m_bb_part) == 1 else "🔹 세목확인필요"
                return r["비목"], r["보조비목"], r["보조세목"], tag

            m_bs_part = work[work["_nbs"].apply(lambda x: len(x) >= 2 and (x in n_bb or n_bb in x))]
            if not m_bs_part.empty:
                r = m_bs_part.iloc[0]
                return r["비목"], r["보조비목"], r["보조세목"], "🔹 유사매핑"

    # 4) 보조세목 부분 포함 매칭
    if len(n_bs) >= 2:
        m_bs_p = work[work["_nbs"].apply(lambda x: len(x) >= 2 and (x in n_bs or n_bs in x))]
        if not m_bs_p.empty:
            r = m_bs_p.iloc[0]
            return r["비목"], r["보조비목"], r["보조세목"], "🔹 유사매핑"

    # 5) 비목(프로그램예산) 단독 매칭
    if n_b:
        m_b = work[work["_nb"] == n_b]
        if not m_b.empty:
            r = m_b.iloc[0]
            return r["비목"], r["보조비목"], r["보조세목"], "🔸 비목매핑(세목확인)"
        if len(n_b) >= 2:
            m_b_p = work[work["_nb"].apply(lambda x: len(x) >= 2 and (x in n_b or n_b in x))]
            if not m_b_p.empty:
                r = m_b_p.iloc[0]
                return r["비목"], r["보조비목"], r["보조세목"], "🔸 비목매핑(세목확인)"

    return default_triple[0], default_triple[1], default_triple[2], "⚠️ 미매핑(기본값)"


def _map_status(raw_s, default_status):
    s = str(raw_s or "").strip()
    if not s:
        return default_status
    if any(k in s for k in ["완료", "지급", "확정", "승인", "집행완료"]):
        return "지급완료"
    if any(k in s for k in ["보완", "반려"]):
        return "보완요청"
    if any(k in s for k in ["취소"]):
        return "지급취소"
    if any(k in s for k in ["대기", "진행", "상신", "요청"]):
        return "결재대기"
    return default_status


UNPAID_STATUS = "지출예정(품의중)"   # 앱에서 '아직 지출 안 나간' 건. 지출액·잔액 계산에서 빠집니다.


def _map_status_ex(raw_s, default_status, has_date=True, block_nodate_paid=True):
    """(지급상태, 진행구분) 을 돌려줍니다.
    - 신청 / 임시저장 / 이체일자 없음  → 지출예정(품의중) 으로 등록 (지출로 잡히지 않음)
    - 진행구분은 '신청' 또는 '임시저장' (해당 없으면 빈칸)"""
    s = str(raw_s or "").strip()
    if not s:
        if not has_date and block_nodate_paid:
            return UNPAID_STATUS, "신청"
        return default_status, ""
    if "임시" in s:
        return UNPAID_STATUS, "임시저장"
    if "취소" in s:
        return "지급취소", ""
    if any(k in s for k in ["보완", "반려"]):
        return "보완요청", ""
    if "신청" in s and "완료" not in s:
        return UNPAID_STATUS, "신청"
    if any(k in s for k in ["완료", "지급", "확정", "승인", "집행완료"]):
        if not has_date and block_nodate_paid:
            return UNPAID_STATUS, "신청"      # 이체일자가 없으면 아직 안 나간 돈
        return "지급완료", ""
    if any(k in s for k in ["대기", "진행", "상신", "요청"]):
        return "결재대기", ""
    if not has_date and block_nodate_paid and default_status == "지급완료":
        return UNPAID_STATUS, "신청"
    return default_status, ""


def _make_sample_excel():
    sample = pd.DataFrame([
        {
            "지출일자": datetime.now().strftime("%Y-%m-%d"),
            "프로그램예산": "운영비",
            "지출비목": "일반수용비",
            "보조세목": "일반수용비(3)",
            "지출금액": 150000,
            "거래처명": "광주인쇄사",
            "적요": "성과공유회 자료집 인쇄",
            "지급상태": "지급완료",
            "증빙구분": "법인카드"
        },
        {
            "지출일자": datetime.now().strftime("%Y-%m-%d"),
            "프로그램예산": "운영비",
            "지출비목": "회의비",
            "보조세목": "",
            "지출금액": 84000,
            "거래처명": "전대후문식당",
            "적요": "컨소시엄 실무협의회 회의비",
            "지급상태": "결재대기",
            "증빙구분": "법인카드"
        }
    ])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        sample.to_excel(writer, sheet_name="산단_지출내역", index=False)
    return buf.getvalue()


def _year_confirm_body(ack_key, ver_key, cur_b, year, proj, fund, filename):
    """관리차수 확인 창의 내용(팝업 안/밖 공통)."""
    btn_id = hashlib.md5(ack_key.encode("utf-8")).hexdigest()[:8]
    st.markdown("#### 📌 업로드할 관리차수(차년도)를 확인하세요")
    st.markdown(
        f"- 관리사업: **{cur_b}**\n"
        f"- 관리차수(차년도): **{year}**\n"
        f"- 반영 과제: **{proj}**\n"
        f"- 기본 재원: **{fund}**\n"
        f"- 업로드 파일: `{filename}`"
    )
    st.warning(f"이 파일의 내역은 모두 **{year}** 장부에 등록됩니다. 다른 차수의 내역이라면 **[취소]** 후 사이드바에서 차수를 바꿔 주세요.")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("✅ 맞습니다. 계속 진행", key=f"yr_ok_{btn_id}", type="primary", use_container_width=True):
            st.session_state[ack_key] = True
            (getattr(st, "rerun", None) or st.experimental_rerun)()
    with c2:
        if st.button("❌ 취소 (파일 다시 선택)", key=f"yr_no_{btn_id}", use_container_width=True):
            st.session_state[ver_key] = int(st.session_state.get(ver_key, 0)) + 1   # 업로더를 초기화합니다
            (getattr(st, "rerun", None) or st.experimental_rerun)()


def _show_year_confirm(ack_key, ver_key, cur_b, year, proj, fund, filename):
    """관리차수 확인 팝업을 띄웁니다. (팝업을 지원하지 않는 Streamlit 버전에서는 화면 안 확인창으로 대신합니다)"""
    dlg = getattr(st, "dialog", None) or getattr(st, "experimental_dialog", None)
    if dlg is not None:
        @dlg("📌 관리차수(차년도) 확인")
        def _popup():
            _year_confirm_body(ack_key, ver_key, cur_b, year, proj, fund, filename)
        _popup()
        st.info(f"🔔 **{year}** 관리차수 확인이 필요합니다. 팝업이 닫혔다면 아래 버튼을 눌러 다시 여세요.")
        st.button("🔔 관리차수 확인 팝업 열기", key=f"yr_reopen_{hashlib.md5(ack_key.encode('utf-8')).hexdigest()[:8]}")
    else:
        with st.container(border=True):
            _year_confirm_body(ack_key, ver_key, cur_b, year, proj, fund, filename)


def render_bulk_expense_uploader(
    cur_b,
    selected_year_str,
    proj_list,
    all_bojo_bimoks,
    all_bojo_semoks,
    get_bimok_list_fn,
    clean_expenses_fn,
    validate_fn,
    apply_proj_hist_fn,
    apply_bd_hist_fn,
    save_and_sync_fn,
    won_fn
):
    st.markdown(f"##### 📤 [{cur_b}] {selected_year_str} 산학협력단 · e나라도움 엑셀 일괄 업로드")
    st.caption("💡 산단 엑셀의 **프로그램예산 ➔ 비목**, **지출비목 ➔ 보조비목**으로 자동 매핑됩니다. 먼저 아래에서 **반영할 세부과제**를 선택해 주세요.")

    if not proj_list:
        st.warning(f"⚠️ {selected_year_str}에 등록된 과제가 없습니다. [💰 과제 및 예산 총괄 관리]에서 과제를 먼저 추가해 주세요.")
        return

    # ----------------------------------------------------
    # STEP 1: 반영 대상 세부과제 & 재원 먼저 명확히 선택
    # ----------------------------------------------------
    st.markdown("###### 1️⃣ 지출을 반영할 세부과제 및 재원 선택 (필수)")
    s1_c1, s1_c2, s1_c3 = st.columns([2.2, 1.0, 1.0])
    placeholder_proj = "(반영할 세부과제를 선택해 주세요)"
    proj_choices = [placeholder_proj] + proj_list

    with s1_c1:
        target_proj = st.selectbox(
            "🎯 반영 대상 세부과제",
            options=proj_choices,
            index=0,
            key=f"bulk_target_proj_{cur_b}_{selected_year_str}"
        )
    with s1_c2:
        target_fund = st.selectbox(
            "💳 기본 재원 구분",
            ["당해 배정액", "전년 이월금"],
            key=f"bulk_target_fund_{cur_b}_{selected_year_str}"
        )
    with s1_c3:
        st.write("")
        st.download_button(
            label="📥 산단 샘플 양식 (.xlsx)",
            data=_make_sample_excel(),
            file_name="산단_지출내역_샘플.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

    if target_proj == placeholder_proj:
        st.info("👆 위 드롭다운에서 **지출을 반영할 세부과제를 먼저 선택**하시면 파일 업로드 창이 열립니다.")
        return

    st.success(f"🎯 현재 선택된 반영 대상: **[{target_proj}]** ({selected_year_str} · 기본재원: {target_fund}) — 업로드되는 모든 내역은 이 과제에만 반영됩니다.")

    # ----------------------------------------------------
    # STEP 2: 파일 업로드 & 시트/헤더 행 확인
    # ----------------------------------------------------
    st.markdown("###### 2️⃣ 엑셀(.xlsx) 또는 CSV(.csv) 파일 업로드")
    ver_key = f"bulk_up_ver_{cur_b}_{selected_year_str}"
    ack_prefix = f"bulk_year_ack_{cur_b}_{selected_year_str}_"
    up_file = st.file_uploader(
        "산학협력단 지출내역 또는 e나라도움 집행내역 파일 선택",
        type=["xlsx", "csv"],
        key=f"bulk_exp_uploader_{cur_b}_{selected_year_str}_{target_proj}_{int(st.session_state.get(ver_key, 0))}"
    )

    if up_file is None:
        for _k in [k for k in list(st.session_state.keys()) if str(k).startswith(ack_prefix)]:
            del st.session_state[_k]      # 파일을 지우면 다음 업로드 때 다시 확인합니다
        return

    file_bytes = up_file.getvalue()
    filename = up_file.name

    # 파일을 올릴 때마다(파일당 1회) 관리차수 확인 팝업
    ack_key = f"{ack_prefix}{filename}_{len(file_bytes)}_{target_proj}"
    if not st.session_state.get(ack_key):
        _show_year_confirm(ack_key, ver_key, cur_b, selected_year_str, target_proj, target_fund, filename)
        return
    is_csv = filename.lower().endswith(".csv")

    sheet_name = None
    if not is_csv:
        try:
            xl = pd.ExcelFile(io.BytesIO(file_bytes))
            sheet_names = xl.sheet_names
        except Exception as e:
            st.error(f"❌ 엑셀 파일을 열 수 없습니다. (구형 `.xls` 파일이라면 엑셀에서 `.xlsx`로 다시 저장해 올려주세요)\n\n상세: {e}")
            return
    else:
        sheet_names = []

    opt_c1, opt_c2 = st.columns([1.8, 1.0])
    with opt_c1:
        if not is_csv:
            sheet_name = st.selectbox("📄 시트 선택", sheet_names, key=f"bulk_sheet_{cur_b}_{selected_year_str}_{filename}")
            auto_header = _detect_header_row(file_bytes, filename, sheet_name=sheet_name)
        else:
            st.text_input("📄 파일 형식", value="CSV 파일", disabled=True)
            auto_header = _detect_header_row(file_bytes, filename, sheet_name=None)
    with opt_c2:
        header_row = st.number_input(
            "헤더 시작 행 (0=첫째 줄)",
            min_value=0, max_value=30,
            value=int(auto_header), step=1,
            key=f"bulk_hdr_{cur_b}_{selected_year_str}_{filename}_{sheet_name}"
        )

    try:
        raw_df = _read_table(file_bytes, filename, sheet_name=sheet_name, header_row=int(header_row))
    except Exception as e:
        st.error(f"❌ 데이터를 읽는 중 오류가 발생했습니다: {e}")
        return

    if raw_df.empty:
        st.warning("업로드한 시트에 데이터가 없습니다. '헤더 시작 행' 번호를 조정해 주세요.")
        return

    with st.expander(f"👀 원본 파일 미리보기 (총 {len(raw_df)}행 · 컬럼 {len(raw_df.columns)}개)", expanded=False):
        st.dataframe(raw_df.head(8), use_container_width=True, hide_index=True)

    # ----------------------------------------------------
    # STEP 3: 컬럼 매핑 (산단: 프로그램예산->비목, 지출비목->보조비목)
    # ----------------------------------------------------
    st.markdown("###### 3️⃣ 컬럼 매핑 확인 (산단 `프로그램예산 ➔ 비목`, `지출비목 ➔ 보조비목` 자동 인식)")
    col_opts = ["(선택 안 함)"] + raw_df.columns.tolist()
    file_sig = hashlib.md5(f"{cur_b}|{selected_year_str}|{filename}|{sheet_name}|{header_row}".encode("utf-8")).hexdigest()[:8]

    def _idx(preset_key):
        guess = _guess_column(raw_df.columns, preset_key)
        return col_opts.index(guess) if guess in col_opts else 0

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        c_date = st.selectbox("📅 지출일자 *", col_opts, index=_idx("date"), key=f"map_date_{file_sig}")
        c_bimok = st.selectbox("🏷️ 비목 (산단: 프로그램예산)", col_opts, index=_idx("bimok"), key=f"map_bimok_{file_sig}")
    with m2:
        c_amt = st.selectbox("💰 지출액 *", col_opts, index=_idx("amount"), key=f"map_amt_{file_sig}")
        c_bbimok = st.selectbox("🏷️ 보조비목 (산단: 지출비목)", col_opts, index=_idx("bojo_bimok"), key=f"map_bbimok_{file_sig}")
    with m3:
        c_desc = st.selectbox("📝 적요 / 집행용도", col_opts, index=_idx("desc"), key=f"map_desc_{file_sig}")
        c_bsemok = st.selectbox("🏷️ 보조세목 (없으면 자동추론)", col_opts, index=_idx("bojo_semok"), key=f"map_bsemok_{file_sig}")
    with m4:
        c_vendor = st.selectbox("🏪 구입처명 (적요와 결합)", col_opts, index=_idx("vendor"), key=f"map_vendor_{file_sig}",
                                help="사업비 계좌 같은 '지급처'가 아니라, 실제로 물품·서비스를 산 곳(구입처) 열을 고르세요. 정산 점검의 쪼개기 판단에 쓰입니다.")
        c_status = st.selectbox("📌 지급상태 (선택)", col_opts, index=_idx("status"), key=f"map_status_{file_sig}")

    # 구입처 열이 사실상 한 곳(=사업비 계좌 같은 지급처)이면 경고
    if c_vendor != "(선택 안 함)" and c_vendor in raw_df.columns:
        _vv = raw_df[c_vendor].dropna().astype(str).str.strip()
        _vv = _vv[(_vv != "") & (_vv.str.lower() != "nan")]
        if len(_vv) >= 5:
            _top = _vv.value_counts()
            if _top.iloc[0] / len(_vv) >= 0.8:
                st.warning(
                    f"⚠️ '{c_vendor}' 열은 {_top.iloc[0] / len(_vv):.0%}가 '{_top.index[0]}' 한 곳입니다. "
                    "사업비 계좌 같은 **지급처** 열일 수 있습니다. 실제로 물품·서비스를 산 **구입처** 열을 선택하거나, "
                    "구입처 열이 없으면 '(선택 안 함)'으로 두세요."
                )

    cat_df = st.session_state.get("categories", pd.DataFrame())
    default_triple = (
        cat_df.iloc[0]["비목"] if not cat_df.empty else "운영비",
        cat_df.iloc[0]["보조비목"] if not cat_df.empty else "일반수용비",
        cat_df.iloc[0]["보조세목"] if not cat_df.empty else "일반수용비(3)"
    )

    extra1, extra2, extra3 = st.columns([1.2, 1.2, 1.6])
    with extra1:
        c_note = st.selectbox("📎 비고 / 증빙유형 (선택)", col_opts, index=_idx("note"), key=f"map_note_{file_sig}")
    with extra2:
        default_status = st.selectbox("기본 지급상태 (미기재 시)", ["지급완료", "결재대기", "보완요청"], key=f"bulk_def_status_{file_sig}")
    with extra3:
        cat_labels = [f"{r['비목']} > {r['보조비목']} > {r['보조세목']}" for _, r in cat_df.iterrows()] if not cat_df.empty else ["운영비 > 일반수용비 > 일반수용비(3)"]
        sel_def_cat = st.selectbox("미매핑 시 기본 적용 세목", cat_labels, key=f"bulk_def_cat_{file_sig}")
        parts = [p.strip() for p in sel_def_cat.split(">")]
        if len(parts) == 3:
            default_triple = (parts[0], parts[1], parts[2])

    if c_amt == "(선택 안 함)":
        st.warning("⚠️ **[지출액]** 컬럼을 선택해야 변환 미리보기를 생성할 수 있습니다.")
        return

    o1, o2 = st.columns(2)
    with o1:
        block_nodate = st.checkbox(
            "이체일자가 없는 건은 '지급완료'로 등록하지 않기", value=True, key=f"bulk_block_nodate_{file_sig}",
            help="이체일자가 비어 있으면 아직 지출이 나가지 않은 신청·임시저장 건으로 보고, 지출액에 잡히지 않는 '지출예정(품의중)'으로 등록합니다.")
    with o2:
        auto_convert = st.checkbox(
            "이미 등록된 신청·임시저장 건이 지급완료로 올라오면 기존 건을 전환하기", value=True, key=f"bulk_auto_convert_{file_sig}",
            help="같은 과제·금액·적요의 '지출예정(품의중)' 건이 있으면 새로 등록하지 않고 기존 건을 지급완료로 바꾸고 지출일자를 갱신합니다(이중 등록 방지).")

    # ----------------------------------------------------
    # STEP 4: 변환, 중복 검사 및 최종 검수
    # ----------------------------------------------------
    existing_exp = st.session_state.get("expenses", pd.DataFrame())
    exist_keys = set()
    if not existing_exp.empty:
        ex_sub = existing_exp[
            (existing_exp["사업명"] == cur_b) &
            (existing_exp["집행차수"] == selected_year_str) &
            (existing_exp["과제/사업단명"] == target_proj)
        ]
        for _, r in ex_sub.iterrows():
            exist_keys.add((
                str(r.get("과제/사업단명", "")).strip(),
                str(r.get("지출일자", "")).strip(),
                int(pd.to_numeric(r.get("지출액", 0), errors="coerce") or 0),
                str(r.get("지출처/적요", "")).strip()
            ))

    exist_planned = {}
    if not existing_exp.empty:
        _pl = existing_exp[
            (existing_exp["사업명"] == cur_b) & (existing_exp["집행차수"] == selected_year_str) &
            (existing_exp["과제/사업단명"] == target_proj) & (existing_exp["지급상태"] == UNPAID_STATUS)
        ]
        for _, r in _pl.iterrows():
            _k3 = (str(r.get("과제/사업단명", "")).strip(),
                   int(pd.to_numeric(r.get("지출액", 0), errors="coerce") or 0),
                   str(r.get("지출처/적요", "")).strip())
            exist_planned.setdefault(_k3, r.get("No"))
    convert_map = {}
    used_conv = set()
    parsed_rows = []
    skipped_cnt = 0
    summary_words = ("합계", "소계", "총계", "누계", "계")

    for _, row in raw_df.iterrows():
        first_cell = str(row.iloc[0]).strip() if len(row) > 0 and pd.notna(row.iloc[0]) else ""
        row_text_sample = " ".join(str(x).strip() for x in row.tolist()[:4] if pd.notna(x))
        if first_cell in summary_words or any(w in row_text_sample for w in ("합계", "총계", "소계")):
            skipped_cnt += 1
            continue

        amt = _parse_amount(row[c_amt])
        if amt <= 0:
            skipped_cnt += 1
            continue

        if c_date != "(선택 안 함)":
            dt_parsed = _parse_date(row[c_date])
            has_date = bool(dt_parsed)
            dt_str = dt_parsed or str(datetime.now().date())
        else:
            has_date = True
            dt_str = str(datetime.now().date())

        desc_val = str(row[c_desc]).strip() if (c_desc != "(선택 안 함)" and pd.notna(row[c_desc])) else ""
        vend_val = str(row[c_vendor]).strip() if (c_vendor != "(선택 안 함)" and pd.notna(row[c_vendor])) else ""
        if vend_val and desc_val and vend_val not in desc_val:
            full_desc = f"[{vend_val}] {desc_val}"
        else:
            full_desc = desc_val or vend_val or "(적요 미기재)"

        raw_b = row[c_bimok] if c_bimok != "(선택 안 함)" else ""
        raw_bb = row[c_bbimok] if c_bbimok != "(선택 안 함)" else ""
        raw_bs = row[c_bsemok] if c_bsemok != "(선택 안 함)" else ""
        b_m, bb_m, bs_m, map_tag = _match_category(raw_b, raw_bb, raw_bs, cat_df, default_triple)

        raw_st = row[c_status] if c_status != "(선택 안 함)" else ""
        if raw_st is not None and not isinstance(raw_st, str) and pd.isna(raw_st):
            raw_st = ""
        stat_val, stage = _map_status_ex(raw_st, default_status, has_date, block_nodate)
        if stat_val == UNPAID_STATUS and not has_date:
            dt_str = ""          # 신청·임시저장은 아직 지출 전이므로 지출일을 비워 둡니다
        note_val = str(row[c_note]).strip() if (c_note != "(선택 안 함)" and pd.notna(row[c_note])) else "엑셀일괄업로드"
        if stage:
            note_val = f"[{stage}{'' if has_date else '·이체일자 없음'}] {note_val}"

        dup_key = (target_proj, dt_str, amt, full_desc)
        k3 = (target_proj, amt, full_desc)
        is_dup = dup_key in exist_keys
        dup_label = "⚠️ 중복의심"
        conv = False
        if stat_val == UNPAID_STATUS:
            if k3 in exist_planned:               # 업로드일자가 매번 달라져도 같은 신청건을 잡습니다
                is_dup = True
                dup_label = "⚠️ 중복의심(기존 신청·품의중 건)"
        elif (not is_dup) and auto_convert and stat_val == "지급완료" and k3 in exist_planned \
                and exist_planned[k3] not in used_conv:
            conv = True
            convert_map[len(parsed_rows)] = exist_planned[k3]
            used_conv.add(exist_planned[k3])

        parsed_rows.append({
            "등록": not is_dup,
            "반영과제": target_proj,
            "중복여부": dup_label if is_dup else ("🔁 신청건 지급확정" if conv else "신규"),
            "진행구분": stage,
            "매핑결과": map_tag,
            "재원구분": target_fund,
            "지출일자": dt_str,
            "비목": b_m,
            "보조비목": bb_m,
            "보조세목": bs_m,
            "지출액": amt,
            "지출처/적요": full_desc,
            "지급상태": stat_val,
            "비고": note_val
        })

    if not parsed_rows:
        st.warning("변환된 유효 지출 행이 없습니다. '헤더 시작 행' 또는 '지출액' 컬럼 매핑을 확인해 주세요.")
        return

    preview_df = pd.DataFrame(parsed_rows)
    new_cnt = int((preview_df["중복여부"] == "신규").sum())
    dup_cnt = int(preview_df["중복여부"].str.startswith("⚠️").sum())
    conv_cnt = len(convert_map)
    unpaid_df = preview_df[(preview_df["지급상태"] == UNPAID_STATUS) & preview_df["등록"]]
    unpaid_cnt, unpaid_sum = len(unpaid_df), int(unpaid_df["지출액"].sum())
    check_cnt = int(preview_df["매핑결과"].str.contains("확인|미매핑").sum())
    sel_sum = int(preview_df[preview_df["등록"]]["지출액"].sum())

    st.divider()
    st.markdown(
        f"##### 4️⃣ 변환 미리보기 및 최종 검수 — 대상 과제: **`{target_proj}`**\n"
        f"신규 **{new_cnt}건** · 신청건 지급확정 **{conv_cnt}건** · 중복의심 **{dup_cnt}건** · 세목확인/미매핑 **{check_cnt}건** · 제외(합계/0원) **{skipped_cnt}건** | "
        f"등록 예정 합계: **{won_fn(sel_sum)}**"
    )
    if unpaid_cnt > 0:
        st.info(f"🕓 **신청·임시저장 {unpaid_cnt}건 ({won_fn(unpaid_sum)})** 은 아직 지출이 나가지 않은 건이라 '지출예정(품의중)'으로 등록되며, "
                "지출액·잔액 계산에는 들어가지 않습니다. 지출일자는 업로드일로 임시 표기되고, 비고에 진행구분이 기록됩니다.")
    if conv_cnt > 0:
        st.success(f"🔁 {conv_cnt}건은 이미 등록된 신청·임시저장 건과 같은 내역입니다. 새로 만들지 않고 기존 건을 '지급완료'로 전환합니다.")
    if check_cnt > 0:
        st.info("💡 `🔹 세목확인필요` 또는 `⚠️ 미매핑` 행은 아래 표에서 `보조세목`을 확인·수정하신 뒤 등록해 주세요.")

    # 매핑 설정이나 과제가 바뀌면 미리보기 에디터도 즉시 새로고침되도록 해시 키 생성
    editor_sig = hashlib.md5(
        f"{file_sig}|{target_proj}|{target_fund}|{c_date}|{c_amt}|{c_desc}|{c_vendor}|{c_bimok}|{c_bbimok}|{c_bsemok}|{c_status}|{c_note}|{default_status}|{sel_def_cat}|{block_nodate}|{auto_convert}".encode("utf-8")
    ).hexdigest()[:10]

    edited_preview = st.data_editor(
        preview_df,
        use_container_width=True,
        hide_index=True,
        height=390,
        disabled=["반영과제", "중복여부", "매핑결과", "진행구분"],
        column_config={
            "등록": st.column_config.CheckboxColumn("등록", default=True),
            "반영과제": st.column_config.TextColumn("반영될 세부과제"),
            "재원구분": st.column_config.SelectboxColumn("재원구분", options=["당해 배정액", "전년 이월금"]),
            "비목": st.column_config.SelectboxColumn("비목", options=get_bimok_list_fn()),
            "보조비목": st.column_config.SelectboxColumn("보조비목", options=all_bojo_bimoks),
            "보조세목": st.column_config.SelectboxColumn("보조세목", options=all_bojo_semoks),
            "지출액": st.column_config.NumberColumn("지출액(원)", format="₩%,d", min_value=0, step=1000),
            "지급상태": st.column_config.SelectboxColumn("지급상태", options=["지급완료", "결재대기", "보완요청", UNPAID_STATUS, "지급취소"])
        },
        key=f"bulk_preview_editor_{editor_sig}"
    )

    to_add = edited_preview[edited_preview["등록"] == True].copy()
    final_cnt = len(to_add)
    final_sum = int(pd.to_numeric(to_add["지출액"], errors="coerce").fillna(0).sum()) if not to_add.empty else 0

    b_col1, b_col2 = st.columns([1.3, 1.7])
    with b_col1:
        skip_budget_check = st.checkbox(
            "예산 초과 검증 건너뛰기 (과거 실적 선등록 시에만 체크)",
            value=False,
            key=f"bulk_skip_limit_{editor_sig}"
        )
    with b_col2:
        if st.button(
            f"🚀 [{target_proj}]에 선택한 {final_cnt}건 ({won_fn(final_sum)}) 일괄 등록",
            disabled=(final_cnt == 0),
            use_container_width=True
        ):
            main_e = st.session_state["expenses"].copy()
            max_no = int(main_e["No"].max()) if not main_e.empty else 0

            conv_rows = [(i, r) for i, r in to_add.iterrows() if auto_convert and i in convert_map]
            conv_idx = {i for i, _ in conv_rows}
            for i, r in conv_rows:                       # 기존 신청·임시저장 건을 지급 확정으로 전환
                mask = main_e["No"] == convert_map[i]
                if mask.any():
                    old_note = str(main_e.loc[mask, "비고"].iloc[0] or "").strip()
                    main_e.loc[mask, "지출일자"] = str(r["지출일자"]).strip()
                    main_e.loc[mask, "지급상태"] = str(r["지급상태"]).strip()
                    main_e.loc[mask, "비고"] = (old_note + " / " if old_note else "") + "엑셀 업로드로 지급 확정"
            new_records = []
            for i, r in to_add.iterrows():
                if i in conv_idx:
                    continue
                amt_val = int(pd.to_numeric(r["지출액"], errors="coerce") or 0)
                if amt_val <= 0:
                    continue
                max_no += 1
                new_records.append({
                    "No": max_no,
                    "집행차수": selected_year_str,
                    "재원구분": str(r["재원구분"]).strip(),
                    "지출일자": str(r["지출일자"]).strip(),
                    "사업명": cur_b,
                    "과제/사업단명": target_proj,
                    "비목": str(r["비목"]).strip(),
                    "보조비목": str(r["보조비목"]).strip(),
                    "보조세목": str(r["보조세목"]).strip(),
                    "지출액": amt_val,
                    "지출처/적요": str(r["지출처/적요"]).strip(),
                    "지급상태": str(r["지급상태"]).strip(),
                    "비고": str(r["비고"]).strip()
                })

            if not new_records and not conv_rows:
                st.warning("등록할 유효 지출 내역이 없습니다.")
            else:
                cand_main_e = pd.concat([main_e, pd.DataFrame(new_records)], ignore_index=True)
                if not skip_budget_check:
                    is_valid, errs = validate_fn(
                        cand_main_e,
                        apply_proj_hist_fn(st.session_state["budget_projects"], st.session_state["budget_history"]),
                        apply_bd_hist_fn(st.session_state["budget_details"], st.session_state["budget_history"])
                    )
                else:
                    is_valid, errs = True, []

                if not is_valid:
                    st.error("🚫 **[예산 초과로 등록 중단]** 아래 항목이 잔액을 초과합니다. 예산 전용 후 등록하거나 필요 시 '예산 초과 검증 건너뛰기'를 체크하세요.\n\n" + "\n".join(errs))
                else:
                    st.session_state["expenses"] = clean_expenses_fn(cand_main_e, cur_b)
                    save_and_sync_fn(f"✅ [{target_proj}]에 {len(new_records)}건 등록 · {len(conv_rows)}건 지급확정 전환 (합계 {won_fn(final_sum)})")
                    st.rerun()