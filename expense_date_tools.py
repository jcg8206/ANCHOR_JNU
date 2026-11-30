# -*- coding: utf-8 -*-
"""
expense_date_tools.py  ―  지출일(결재일) 지정 · 일괄 변경
=====================================================================
[이 파일이 해주는 일]
 - 산단 엑셀의 '신청 / 임시저장' 건은 아직 지출이 안 나간 상태라 지출일이 비어 있습니다.
 - 지출일(이체일·결재일)이 정해지면 이 화면에서 날짜를 고르고, 여러 건을 한 번에 바꿀 수 있습니다.
 - 이미 오늘 날짜로 들어가 버린 신청·임시저장 건은 '지출일 비우기'로 정리할 수 있습니다.
[사용 위치] 📒 전체 지출 장부 화면의 '💾 전체 지출 장부 변경사항 저장' 버튼 아래 (app.py 에서 호출)
"""
from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

PLANNED = "지출예정(품의중)"
PAID = "지급완료"
MODE_SET = "📅 지출일(결재일) 지정"
MODE_CLEAR = "🧹 지출일 비우기 (신청·임시저장 상태로 되돌림)"
MONEY_FMT = "₩%,d"      # 콤마가 안 보이면 "localized" 로 바꿔 보세요


def _rerun():
    (getattr(st, "rerun", None) or st.experimental_rerun)()


def apply_date_change(all_df, nos, business, mode, new_date=None, also_paid=True):
    """장부(all_df)에서 nos(No 목록) 건의 지출일을 바꾼 새 표와 처리 결과를 돌려줍니다(화면과 무관한 계산)."""
    df = all_df.copy()
    nos = [int(x) for x in nos]
    no_col = pd.to_numeric(df["No"], errors="coerce").fillna(-1).astype(int)
    mine = no_col.isin(nos) & (df["사업명"].astype(str) == str(business))
    info = {"selected": len(nos), "changed": 0, "paid": 0, "skipped": 0}
    if mode == MODE_CLEAR:
        m = mine & (df["지급상태"].astype(str) == PLANNED)
        df.loc[m, "지출일자"] = ""
        info["changed"] = int(m.sum())
        info["skipped"] = int(mine.sum() - m.sum())      # 이미 지급완료 등 → 날짜를 비울 수 없음
    else:
        df.loc[mine, "지출일자"] = str(new_date)
        info["changed"] = int(mine.sum())
        if also_paid:
            mp = mine & (df["지급상태"].astype(str) == PLANNED)
            df.loc[mp, "지급상태"] = PAID
            info["paid"] = int(mp.sum())
    return df, info


def render_date_bulk_panel(cur_b, base_df, clean_fn, validate_fn, save_fn):
    """base_df: 지금 화면에 보이는 지출 목록(No, 지출일자, 지급상태 … 포함)
    clean_fn(df, 사업명) : app.py 의 clean_expenses
    validate_fn(df) -> (통과 여부, 오류목록) : 예산 초과 검사
    save_fn(메시지) : app.py 의 save_and_sync_all"""
    with st.expander("📅 지출일(결재일) 지정 · 일괄 변경  (신청·임시저장 건이 확정되었을 때 / 여러 건 한 번에)", expanded=False):
        st.caption("신청·임시저장 건은 지출일이 비어 있고 지출액·잔액에 들어가지 않습니다(지출예정(품의중)). "
                   "지출일이 정해지면 건을 선택해 날짜를 지정하세요. **표에서 수정 중인 내용이 있으면 먼저 위의 [저장] 버튼을 누르세요.**")
        if base_df is None or len(base_df) == 0:
            st.info("대상 지출 내역이 없습니다.")
            return

        scope = st.radio("대상 목록", [f"{PLANNED} 건만", "위 필터에 보이는 전체 건"], horizontal=True, key=f"dtb_scope_{cur_b}")
        df = base_df.copy()
        if scope.startswith(PLANNED):
            df = df[df["지급상태"].astype(str) == PLANNED]
        df = df.reset_index(drop=True)
        if df.empty:
            st.info("대상 건이 없습니다.")
            return

        nos = pd.to_numeric(df["No"], errors="coerce").fillna(-1).astype(int).tolist()
        sig = str(abs(hash(tuple(nos))))
        sk = f"dtb_bulk_{cur_b}"
        bulk = st.session_state.get(sk) or {}
        if bulk.get("sig") != sig:                       # 목록이 바뀌면 선택을 비웁니다
            bulk = {"sig": sig, "all": False, "n": bulk.get("n", 0)}
        b1, b2, _sp = st.columns([1.2, 1.2, 5])
        clicked = None
        with b1:
            if st.button("☑ 전체 선택", key=f"dtb_all_{cur_b}", use_container_width=True):
                clicked = True
        with b2:
            if st.button("☐ 전체 해제", key=f"dtb_none_{cur_b}", use_container_width=True):
                clicked = False
        if clicked is not None:
            st.session_state[sk] = {"sig": sig, "all": clicked, "n": bulk.get("n", 0) + 1}
            _rerun()

        cols = [c for c in ["지출일자", "과제/사업단명", "보조세목", "지출액", "지출처/적요", "지급상태", "비고"] if c in df.columns]
        show = df[cols].copy()
        show.insert(0, "✔ 선택", bool(bulk["all"]))
        edited = st.data_editor(
            show, hide_index=True, use_container_width=True, height=min(420, 60 + 35 * len(show)),
            disabled=[c for c in show.columns if c != "✔ 선택"],
            column_config={
                "✔ 선택": st.column_config.CheckboxColumn("✔ 선택", help="날짜를 바꿀 건에 체크"),
                "지출액": st.column_config.NumberColumn("지출액", format=MONEY_FMT),
            },
            key=f"dtb_ed_{cur_b}_{sig}_{bulk['n']}_{len(scope)}",
        )
        picked = edited["✔ 선택"].fillna(False).astype(bool).to_numpy()
        sel_nos = [n for n, p in zip(nos, picked) if p]

        c1, c2 = st.columns([2.2, 1.6])
        with c1:
            mode = st.radio("작업", [MODE_SET, MODE_CLEAR], key=f"dtb_mode_{cur_b}")
        new_date = None
        also_paid = False
        with c2:
            if mode == MODE_SET:
                new_date = st.date_input("📅 지출일(결재일)", value=datetime.now().date(), key=f"dtb_date_{cur_b}")
        if mode == MODE_SET:
            also_paid = st.checkbox(f"'{PLANNED}' 건은 '{PAID}'로 함께 변경 (지출액·잔액에 반영됩니다)", value=True, key=f"dtb_paid_{cur_b}")
        go = st.button(f"✅ 선택 {len(sel_nos)}건에 적용", disabled=(len(sel_nos) == 0), type="primary", key=f"dtb_go_{cur_b}")
        if not go:
            return

        all_df = st.session_state["expenses"]
        new_df, info = apply_date_change(all_df, sel_nos, cur_b, mode, new_date, also_paid)
        if info["changed"] == 0:
            st.warning("바뀐 건이 없습니다. " + ("지출일을 비울 수 있는 건은 '지출예정(품의중)' 건뿐입니다." if mode == MODE_CLEAR else ""))
            return
        if info["paid"] > 0:                             # 지출로 잡히는 건이 늘어나므로 예산 초과를 검사합니다
            ok, errs = validate_fn(new_df)
            if not ok:
                st.error("🚫 **[지출 초과 오류]** 지급완료로 바꾸면 재원 한도를 초과합니다!\n\n" + "\n".join(errs))
                return
        try:
            st.session_state["expenses"] = clean_fn(new_df, cur_b)
            if mode == MODE_CLEAR:
                msg = f"🧹 {info['changed']}건의 지출일을 비웠습니다." + (f" (지급완료 {info['skipped']}건은 제외)" if info["skipped"] else "")
            else:
                msg = f"✅ {info['changed']}건의 지출일을 {new_date}로 지정했습니다." + (f" (그중 {info['paid']}건 지급완료 전환)" if info["paid"] else "")
            save_fn(msg)
        except Exception as ex:
            st.error(f"저장하지 못했습니다: {ex}")
            return
        _rerun()
