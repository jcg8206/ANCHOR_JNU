# -*- coding: utf-8 -*-
"""
settlement_tools.py  ―  정산 점검 · 마감(이월) 시뮬레이터
=====================================================================
전남대 앵커사업단 예산·지출·성과 통합관리 시스템에 붙이는 "정산 관리" 모듈입니다.
(기존 파일은 건드리지 않고, 이 파일을 app.py 와 같은 폴더에 두면 됩니다.)

[이 파일이 해주는 일]
 1) 🔎 정산 자동 점검  : 지출 장부에서 정산 때 지적받기 쉬운 항목을 자동으로 찾아줍니다.
      - 중복 의심 / 쪼개기(분할결제) 의심 / 적요·세목·일자 누락
      - 결재대기·보완요청이 오래 방치된 건 / 품의중인데 날짜가 지난 건
      - 세목 예산 초과 / 예산이 없는 세목에 지출한 건
      - 주말 집행, 미래 일자, 차수 기간 밖 일자
 2) 📦 연말 마감 · 이월 시뮬레이터 : 과제별 잔액을 계산하고, 이월 예정액을 입력하면
      반납(불용) 예정액이 자동 계산됩니다. (※ 장부를 바꾸지 않는 '계산용' 화면입니다)

[주의] 점검 기준(쪼개기 금액, 방치 일수 등)은 예시 기본값입니다.
       기관 회계규정·사업 협약서에 맞게 화면에서 직접 조정하세요.
"""
import hashlib
import io
import json
import os
import re
from datetime import date, datetime

import numpy as np
import pandas as pd
import streamlit as st

# ----------------------------------------------------
# 색상 / 표시 형식 (필요하면 여기만 고치세요)
# ----------------------------------------------------
CNU_DARK = "#003D22"
CNU_PRIMARY = "#006837"
CNU_GOLD = "#B8860B"
CNU_DANGER = "#DC2626"

# 숫자에 콤마(,)가 안 보이면 아래 값을 "localized" 로 바꿔 보세요.
MONEY_FMT = "₩%,d"

STATUS_CANCEL = "지급취소"
STATUS_PLANNED = "지출예정(품의중)"
STATUS_PENDING = ("결재대기", "보완요청")
CARRY_FUND = "전년 이월금"

SEV_HIGH = "🔴 중대"
SEV_MID = "🟠 확인"
SEV_LOW = "🟡 참고"
SEV_ORDER = {SEV_HIGH: 0, SEV_MID: 1, SEV_LOW: 2}

EXPENSE_COLS = [
    "No", "집행차수", "재원구분", "지출일자", "사업명", "과제/사업단명",
    "비목", "보조비목", "보조세목", "지출액", "지출처/적요", "지급상태", "비고",
]
RESULT_COLS = [
    "심각도", "점검항목", "과제/사업단명", "지출일자", "비목", "보조세목",
    "지출액", "지출처/적요", "지급상태", "안내", "No",
]
_SRC_COLS = ["No", "과제/사업단명", "지출일자", "비목", "보조세목", "지출액", "지출처/적요", "지급상태"]


# ====================================================
# 공통 도우미 (home_dashboard.py 도 이 함수들을 가져다 씁니다)
# ====================================================
def parse_period(period_text, fallback_year=None):
    """'2025.03.01 ~ 2026.02.28' 같은 문자열에서 (시작일, 종료일)을 뽑습니다.
    못 읽으면 올해 1/1 ~ 12/31 로 대신합니다."""
    found = re.findall(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", str(period_text or ""))
    dates = []
    for y, m, d in found:
        try:
            dates.append(date(int(y), int(m), int(d)))
        except ValueError:
            pass
    if len(dates) >= 2 and dates[0] < dates[-1]:
        return dates[0], dates[-1]
    y = fallback_year or date.today().year
    return date(y, 1, 1), date(y, 12, 31)


def prepare_expenses(e_df):
    """지출 장부를 계산하기 좋게 정리합니다(빈칸·숫자·날짜 처리)."""
    if e_df is None or len(e_df) == 0:
        df = pd.DataFrame(columns=EXPENSE_COLS)
    else:
        df = e_df.copy()
    for c in EXPENSE_COLS:
        if c not in df.columns:
            df[c] = ""
    for c in EXPENSE_COLS:
        if c in ("No", "지출액"):
            continue
        df[c] = df[c].fillna("").astype(str).str.strip()
        df[c] = df[c].replace({"nan": "", "None": "", "NaT": ""})
    df["지출액"] = pd.to_numeric(df["지출액"], errors="coerce").fillna(0).astype("int64")
    df.loc[df["재원구분"] == "", "재원구분"] = "당해 배정액"
    df["_dt"] = pd.to_datetime(df["지출일자"], errors="coerce")
    return df.reset_index(drop=True)


def split_expenses(df):
    """(실제 집행건, 품의중 건) 으로 나눕니다. 지급취소는 둘 다에서 빠집니다."""
    valid = df[~df["지급상태"].isin([STATUS_CANCEL, STATUS_PLANNED])]
    planned = df[df["지급상태"] == STATUS_PLANNED]
    return valid, planned


def _nat_key(text):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(text))]


def _vendor_key(desc):
    m = re.match(r"^\[([^\]]+)\]", str(desc))
    return m.group(1).strip() if m else str(desc).strip()


def _payee_from_valid(valid, share=0.6, min_rows=5):
    """거의 모든 건에 똑같이 붙은 [이름]은 '구입처'가 아니라 '지급처'(사업비 계좌 등)로 봅니다."""
    if valid is None or len(valid) < min_rows:
        return []
    names = []
    for d in valid["지출처/적요"]:
        m = re.match(r"^\[([^\]]+)\]", str(d))
        if m:
            names.append(m.group(1).strip())
    if not names:
        return []
    cnt = pd.Series(names).value_counts()
    return [n for n, c in cnt.items() if c >= min_rows and c / len(valid) >= share]


def detect_payee_names(e_df, share=0.6, min_rows=5):
    """지출 장부에서 '지급처'로 보이는 이름(거의 모든 건에 같은 이름)을 찾아 목록으로 돌려줍니다."""
    valid, _ = split_expenses(prepare_expenses(e_df))
    return _payee_from_valid(valid, share, min_rows)


def _no_text(x):
    try:
        if x == "" or pd.isna(x):
            return ""
        return str(int(float(x)))
    except Exception:
        return str(x)


def _to_excel_bytes(sheets):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=name[:30], index=False)
    return buf.getvalue()

# ====================================================
# 확인 완료(문제없음) 처리 — 담당자가 확인한 점검 결과를 목록에서 숨깁니다
# ====================================================
# 기록은 settlement_reviews.json 에 사업별로 저장됩니다(누가·언제·왜 확인했는지 포함).
# 그 건의 금액·일자·적요 등이 바뀌면 '다른 건'으로 보고 점검 목록에 다시 나타납니다.
REVIEW_FILE = "settlement_reviews.json"
AUTH_SESSION_KEY = "_auth_user"
_KEY_COLS = ["점검항목", "No", "과제/사업단명", "지출일자", "비목", "보조세목", "지출액", "지출처/적요"]


def _amt_text(x):
    try:
        return str(int(float(x)))
    except Exception:
        return str(x)


def review_keys(res):
    """점검 결과의 각 줄에 '지문'을 만듭니다. 내용이 같으면 같은 값, 금액·일자·적요가 바뀌면 다른 값."""
    if res is None or len(res) == 0:
        return pd.Series(dtype="object")
    joined = None
    for c in _KEY_COLS:
        if c in res.columns:
            s = res[c].map(_amt_text) if c == "지출액" else res[c].fillna("").astype(str).str.strip()
        else:
            s = pd.Series([""] * len(res), index=res.index)
        joined = s if joined is None else joined + "|" + s
    return joined.map(lambda t: hashlib.sha1(t.encode("utf-8")).hexdigest()[:16])


def _sig(keys):
    return hashlib.md5("|".join(keys).encode("utf-8")).hexdigest()[:10]


def load_reviews():
    try:
        with open(REVIEW_FILE, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_reviews(d):
    tmp = REVIEW_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, REVIEW_FILE)


def _reviewer():
    u = st.session_state.get(AUTH_SESSION_KEY) or {}
    return str(u.get("name") or u.get("uid") or "담당자"), str(u.get("uid") or "")


def _audit(event, detail):
    try:
        import auth_tools
        auth_tools.log_event(event, detail)
    except Exception:
        pass


def mark_reviewed(business, rows, memo=""):
    """rows(점검 결과의 일부)를 '확인 완료'로 저장하고 처리한 건수를 돌려줍니다."""
    if rows is None or len(rows) == 0:
        return 0
    name, uid = _reviewer()
    keys = review_keys(rows).tolist()
    data = load_reviews()   # 저장 직전에 최신 내용을 다시 읽어, 다른 담당자의 처리가 사라지지 않게 합니다
    biz = data.setdefault(str(business), {})
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    for k, (_, r) in zip(keys, rows.iterrows()):
        biz[k] = {
            "점검항목": str(r.get("점검항목", "")), "심각도": str(r.get("심각도", "")),
            "과제/사업단명": str(r.get("과제/사업단명", "")), "지출일자": str(r.get("지출일자", "")),
            "지출액": int(float(r.get("지출액", 0) or 0)), "지출처/적요": str(r.get("지출처/적요", "")),
            "No": str(r.get("No", "")),
            "확인자": name, "확인자ID": uid, "확인일시": now, "사유": str(memo or "").strip(),
        }
    _save_reviews(data)
    _audit("정산점검 확인완료", f"{business} {len(keys)}건")
    return len(keys)


def unmark_reviewed(business, keys):
    """확인 완료를 취소해 다시 점검 목록에 나타나게 합니다."""
    data = load_reviews()
    biz = data.get(str(business), {})
    n = 0
    for k in keys:
        if k in biz:
            del biz[k]
            n += 1
    if n:
        _save_reviews(data)
        _audit("정산점검 확인취소", f"{business} {n}건")
    return n


def apply_reviews(res, business):
    """점검 결과를 (아직 확인 안 한 건, 확인 완료한 건) 으로 나눕니다.
    전체 사업 현황 등 다른 화면에서도 이 함수를 쓰면 같은 기준으로 건수가 맞습니다."""
    if res is None or len(res) == 0:
        return res, pd.DataFrame(columns=list(getattr(res, "columns", RESULT_COLS)))
    done = load_reviews().get(str(business), {})
    keys = review_keys(res)
    mask = keys.isin(set(done))
    opened = res[~mask].copy().reset_index(drop=True)
    opened.attrs.update(res.attrs)
    reviewed = res[mask].copy().reset_index(drop=True)
    rk = keys[mask].tolist()
    for col in ("확인자", "확인일시", "사유"):
        reviewed[col] = [done[k].get(col, "") for k in rk]
    return opened, reviewed


def rename_review_business(old, new):
    """사업명이 바뀌면 확인 완료 기록도 새 이름으로 옮깁니다."""
    if old == new:
        return
    data = load_reviews()
    if old in data:
        data.setdefault(new, {}).update(data.pop(old))
        _save_reviews(data)




# ====================================================
# 1. 정산 자동 점검 (계산 부분 — 화면과 분리되어 있어 다른 곳에서도 재사용)
# ====================================================
def run_settlement_checks(e_df, bd_df=None, today=None, period=None,
                          pending_days=14, split_limit=3_000_000,
                          check_weekend=True, check_memo=False,
                          payee_names=None, auto_payee=True):
    """지출 장부를 점검해 '문제 목록' 표를 돌려줍니다. 문제가 없으면 빈 표."""
    df = prepare_expenses(e_df)
    today_ts = pd.Timestamp(today or date.today()).normalize()
    frames = []

    def add(sub, sev, rule, msg):
        if sub is None or len(sub) == 0:
            return
        out = sub[_SRC_COLS].copy()
        out["심각도"] = sev
        out["점검항목"] = rule
        out["안내"] = msg
        frames.append(out)

    live = df[df["지급상태"] != STATUS_CANCEL]
    valid, planned = split_expenses(df)

    # (1) 필수값 누락
    miss = live[(live["비목"] == "") | (live["보조세목"] == "") | (live["_dt"].isna())]
    add(miss, SEV_HIGH, "필수값 누락", "비목·보조세목·지출일자 중 비어 있거나 날짜 형식이 아닌 칸이 있습니다")

    # (2) 적요 부실
    desc = live["지출처/적요"]
    bad_desc = live[desc.isin(["", "-", "(적요 미기재)"]) | (desc.str.len() < 3)]
    add(bad_desc, SEV_MID, "적요 미기재·부실", "집행 목적을 알 수 있도록 적요를 구체적으로 적어 주세요")

    # (3) 중복 의심
    if len(valid):
        key = ["과제/사업단명", "지출일자", "지출액", "지출처/적요"]
        cnt = valid.groupby(key)["지출액"].transform("size")
        dup = valid[cnt > 1]
        add(dup, SEV_HIGH, "중복 의심",
            cnt[cnt > 1].map(lambda n: f"동일 과제·일자·금액·적요가 {n}건입니다 — 이중 등록인지 확인"))

    # (4) 쪼개기(분할결제) 의심 — 같은 날 같은 '구입처' 합계로 판단
    #     적요 앞의 [이름]을 구입처로 봅니다. 사업비 계좌처럼 모든 건에 똑같이 붙은 이름(지급처)은 제외합니다.
    split_skipped = 0
    payee_used = []
    if len(valid):
        v = valid.copy()
        v["_vk"] = v["지출처/적요"].map(_vendor_key)
        v = v[~v["_vk"].isin(["", "-", "(적요 미기재)"])]
        skip_names = {str(x).strip() for x in (payee_names or []) if str(x).strip()}
        if auto_payee:
            skip_names |= set(_payee_from_valid(valid))
        is_payee = v["_vk"].isin(skip_names)
        payee_used = sorted(set(v.loc[is_payee, "_vk"]))
        split_skipped = int(is_payee.sum())
        v = v[~is_payee]
        keys = ["과제/사업단명", "지출일자", "_vk"]
        if len(v):
            g = v.groupby(keys)["지출액"].agg(["size", "sum", "max"]).reset_index()
            hit = g[(g["size"] >= 2) & (g["sum"] > split_limit) & (g["max"] <= split_limit)]
            if len(hit):
                merged = v.merge(hit[keys + ["sum"]], on=keys, how="inner")
                add(merged, SEV_MID, "쪼개기 의심",
                    merged["sum"].map(lambda s: f"같은 날 같은 구입처 합계 {int(s):,}원 — 건별 기준({split_limit:,}원) 이하로 나눠 결제했는지 확인"))

    # (5) 결재대기·보완요청 방치
    pend = live[live["지급상태"].isin(STATUS_PENDING) & live["_dt"].notna()]
    if len(pend):
        days = (today_ts - pend["_dt"]).dt.days
        old = pend[days >= pending_days]
        add(old, SEV_MID, "결재·보완 장기 대기",
            days[days >= pending_days].map(lambda d: f"{int(d)}일째 처리되지 않았습니다 — 결재 독촉 또는 보완 필요"))

    # (6) 품의중인데 날짜 지남
    if len(planned):
        late = planned[planned["_dt"].notna() & (planned["_dt"] < today_ts)]
        add(late, SEV_MID, "품의중 기한 경과",
            (today_ts - late["_dt"]).dt.days.map(lambda d: f"예정일이 {int(d)}일 지났습니다 — 지급 완료 또는 취소 처리하세요"))

    # (7) 미래 일자로 '지급완료'
    paid = valid[valid["지급상태"] == "지급완료"]
    fut = paid[paid["_dt"] > today_ts]
    add(fut, SEV_MID, "미래 일자 지급완료", "오늘 이후 날짜인데 지급완료로 되어 있습니다 — 일자 오입력 확인")

    # (8) 주말 집행
    if check_weekend and len(paid):
        wk = paid[paid["_dt"].notna() & (paid["_dt"].dt.dayofweek >= 5)]
        add(wk, SEV_LOW, "주말 집행", "토·일요일 일자입니다 — 사유(행사 등)가 맞는지 참고용으로 확인")

    # (9) 차수 기간 밖 일자
    if period and len(valid):
        s, e = pd.Timestamp(period[0]), pd.Timestamp(period[1])
        out_p = valid[valid["_dt"].notna() & ((valid["_dt"] < s) | (valid["_dt"] > e))]
        add(out_p, SEV_LOW, "차수 기간 밖 일자",
            f"이 차수 기간({s:%Y-%m-%d} ~ {e:%Y-%m-%d})을 벗어난 일자입니다")

    # (10) 비고(증빙) 비어 있음 — 선택
    if check_memo and len(valid):
        add(valid[valid["비고"] == ""], SEV_LOW, "비고·증빙 미기재", "증빙유형·결의번호 등을 비고에 남기면 정산이 쉬워집니다")

    # (11) 세목 예산 초과 / 미편성 세목 지출 (세목 단위 결과)
    if bd_df is not None and len(bd_df) and len(valid):
        b = bd_df.copy()
        keys = ["과제/사업단명", "비목", "보조비목", "보조세목"]
        for k in keys:
            if k not in b.columns:
                b[k] = ""
            b[k] = b[k].fillna("").astype(str).str.strip()
        for c in ["최초배정액", "예산증감액", "이월금"]:
            if c in b.columns:
                b[c] = pd.to_numeric(b[c], errors="coerce").fillna(0).astype("int64")
            else:
                b[c] = 0
        b["가용"] = b["최초배정액"] + b["예산증감액"] + b["이월금"]
        bsum = b.groupby(keys, as_index=False)["가용"].sum()
        sp = valid.groupby(keys, as_index=False)["지출액"].sum()
        m = sp.merge(bsum, on=keys, how="left")
        m["가용"] = m["가용"].fillna(-1)
        over = m[m["지출액"] > m["가용"].clip(lower=0)].copy()
        if len(over):
            rows = []
            for _, r in over.iterrows():
                if r["가용"] < 0:
                    rule, msg = "예산 미편성 세목 지출", "예산이 편성되지 않은 세목에 지출이 있습니다 — 전용 또는 세목 정정 필요"
                else:
                    rule, msg = "세목 예산 초과", f"가용예산 {int(r['가용']):,}원을 {int(r['지출액'] - r['가용']):,}원 초과했습니다 — 예산 전용 필요"
                rows.append({
                    "No": "", "과제/사업단명": r["과제/사업단명"], "지출일자": "", "비목": r["비목"],
                    "보조세목": r["보조세목"], "지출액": int(r["지출액"]), "지출처/적요": "(세목 합계)",
                    "지급상태": "", "심각도": SEV_HIGH, "점검항목": rule, "안내": msg,
                })
            frames.append(pd.DataFrame(rows))

    def _finish(out):
        out.attrs["split_skipped"] = split_skipped
        out.attrs["payee_names"] = payee_used
        return out

    if not frames:
        return _finish(pd.DataFrame(columns=RESULT_COLS))

    res = pd.concat(frames, ignore_index=True)
    res["No"] = res["No"].map(_no_text)
    res["_s"] = res["심각도"].map(SEV_ORDER)
    res = res.sort_values(["_s", "점검항목", "과제/사업단명", "지출일자"]).drop(columns=["_s"]).reset_index(drop=True)
    return _finish(res[RESULT_COLS])


# ====================================================
# 2. 마감 · 이월 계산 (과제별 잔액표)
# ====================================================
def build_closing_table(b_p_df, e_df):
    """과제별 [당해 배정/지출/잔액] · [이월금/지출/잔액] · 품의중 표를 만듭니다."""
    if b_p_df is None or len(b_p_df) == 0:
        return pd.DataFrame()
    p = b_p_df.copy().reset_index(drop=True)
    for c in ["과제코드", "책임자"]:
        if c not in p.columns:
            p[c] = ""
    for c in ["최초배정액", "예산증감액", "이월금"]:
        p[c] = pd.to_numeric(p[c] if c in p.columns else 0, errors="coerce").fillna(0).astype("int64")

    df = prepare_expenses(e_df)
    valid, planned = split_expenses(df)
    carry = valid[valid["재원구분"] == CARRY_FUND]
    alloc = valid[valid["재원구분"] != CARRY_FUND]

    def sums(x):
        return x.groupby("과제/사업단명")["지출액"].sum() if len(x) else pd.Series(dtype="int64")

    out = pd.DataFrame({
        "과제코드": p["과제코드"].fillna("").astype(str),
        "과제/사업단명": p["과제/사업단명"].astype(str),
        "책임자": p["책임자"].fillna("").astype(str),
        "당해배정액": p["최초배정액"] + p["예산증감액"],
        "이월금": p["이월금"],
    })
    name = out["과제/사업단명"]
    out["당해지출"] = name.map(sums(alloc)).fillna(0).astype("int64")
    out["이월지출"] = name.map(sums(carry)).fillna(0).astype("int64")
    out["품의중"] = name.map(sums(planned)).fillna(0).astype("int64")
    out["당해잔액"] = out["당해배정액"] - out["당해지출"]
    out["이월잔액"] = out["이월금"] - out["이월지출"]
    order = sorted(range(len(out)), key=lambda i: _nat_key(out.iloc[i]["과제코드"]))
    return out.iloc[order].reset_index(drop=True)


# ====================================================
# 3. 화면 (app.py 에서 이 함수 하나만 부르면 됩니다)
# ====================================================
def render_settlement_center(cur_b, selected_year_str, year_period, b_p_df, b_e_df, bd_df, won_fn):
    st.markdown(f'<div class="sec-title">🧾 [{cur_b}] {selected_year_str} 정산 점검 · 마감 준비</div>', unsafe_allow_html=True)
    tab_chk, tab_close = st.tabs(["🔎 정산 자동 점검", "📦 연말 마감 · 이월 시뮬레이터"])
    with tab_chk:
        _render_check_tab(cur_b, selected_year_str, year_period, b_e_df, bd_df, won_fn)
    with tab_close:
        _render_close_tab(cur_b, selected_year_str, b_p_df, b_e_df, won_fn)


def _render_check_tab(cur_b, selected_year_str, year_period, b_e_df, bd_df, won_fn):
    st.caption("💡 지출 장부를 훑어 **정산 때 지적받기 쉬운 항목**을 자동으로 찾아줍니다. 장부는 바꾸지 않으니 마음 놓고 눌러 보세요.")
    if b_e_df is None or len(b_e_df) == 0:
        st.info("아직 등록된 지출 내역이 없습니다.")
        return

    with st.expander("⚙️ 점검 기준 조정 (기관 규정에 맞게 바꾸세요)", expanded=False):
        c1, c2, c3 = st.columns(3)
        with c1:
            pending_days = st.number_input("결재·보완 대기 허용 일수", min_value=1, max_value=120, value=14, step=1, key="stl_pending_days")
        with c2:
            split_limit = st.number_input("쪼개기 판단 기준금액(원)", min_value=100000, value=3_000_000, step=100000, key="stl_split_limit",
                                          help="같은 날 같은 구입처 합계가 이 금액을 넘는데, 건별로는 이 금액 이하이면 '쪼개기 의심'")
        with c3:
            check_weekend = st.checkbox("주말 집행 표시", value=True, key="stl_weekend")
            check_memo = st.checkbox("비고(증빙) 비어 있는 건도 표시", value=False, key="stl_memo")
        auto_payee = st.checkbox(
            "지급처 자동 제외 (거의 모든 건에 같은 이름이 붙어 있으면 구입처가 아니라 지급처로 보고 쪼개기 점검에서 뺍니다)",
            value=True, key="stl_auto_payee")
        payee_txt = st.text_input(
            "지급처로 직접 지정할 이름 (쉼표로 구분, 선택)", value="", key="stl_payee_names",
            help="사업비가 들어왔다 나가는 계좌 이름처럼 구입처가 아닌 이름을 적으면 쪼개기 점검에서 제외합니다. 예: 전남대학교산학협력단")
    payee_list = [x.strip() for x in re.split(r"[,，\n]", payee_txt or "") if x.strip()]

    period = parse_period(year_period)
    res_all = run_settlement_checks(
        b_e_df, bd_df=bd_df, period=period, pending_days=int(pending_days),
        split_limit=int(split_limit), check_weekend=bool(check_weekend), check_memo=bool(check_memo),
        payee_names=payee_list, auto_payee=bool(auto_payee),
    )
    _pn = res_all.attrs.get("payee_names", [])
    _skipped = res_all.attrs.get("split_skipped", 0)
    res, done_df = apply_reviews(res_all, cur_b)   # 담당자가 '확인 완료'한 건은 res 에서 빠집니다
    ver = st.session_state.get("stl_rv_ver", 0)
    _msg = st.session_state.pop("stl_rv_msg", None)
    if _msg:
        st.success(_msg)

    n_high = int((res["심각도"] == SEV_HIGH).sum())
    n_mid = int((res["심각도"] == SEV_MID).sum())
    n_low = int((res["심각도"] == SEV_LOW).sum())
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🔴 중대 (먼저 해결)", f"{n_high}건")
    m2.metric("🟠 확인 필요", f"{n_mid}건")
    m3.metric("🟡 참고", f"{n_low}건")
    m4.metric("점검 대상 지출", f"{int((b_e_df['지급상태'] != STATUS_CANCEL).sum()) if '지급상태' in b_e_df.columns else len(b_e_df)}건")
    if len(done_df):
        st.caption(f"✅ 담당자가 확인 완료한 **{len(done_df)}건**은 아래 목록에서 숨겼습니다. 맨 아래 '확인 완료한 건'에서 다시 볼 수 있습니다.")
    if _pn:
        st.caption(f"ℹ️ 쪼개기 점검에서 **지급처로 보고 제외한 이름**: {', '.join(_pn)} "
                   f"(해당 {_skipped}건은 구입처 정보가 없어 쪼개기 점검에서 빠졌습니다. "
                   "지출 업로드 때 '구입처명' 열을 연결하면 점검 대상이 됩니다.)")

    if res.empty:
        if len(done_df):
            st.success(f"✅ 확인이 필요한 항목이 남아 있지 않습니다. (확인 완료 {len(done_df)}건)")
        else:
            st.success("✅ 점검 항목에서 걸린 건이 없습니다. 정산 준비가 잘 되어 있습니다!")
    else:
        if n_high:
            st.error(f"🔴 중대 {n_high}건이 있습니다. 정산 전에 먼저 정리해 주세요.")
        f1, f2, f3 = st.columns([1.3, 1.6, 1.4])
        with f1:
            sev_sel = st.multiselect("심각도", [SEV_HIGH, SEV_MID, SEV_LOW], default=[SEV_HIGH, SEV_MID, SEV_LOW], key="stl_sev_filter")
        with f2:
            rule_opts = sorted(res["점검항목"].unique().tolist())
            rule_sel = st.multiselect("점검항목 (비우면 전체)", rule_opts, default=[], key="stl_rule_filter")
        with f3:
            proj_opts = ["전체 과제"] + sorted([x for x in res["과제/사업단명"].unique().tolist() if x])
            proj_sel = st.selectbox("과제", proj_opts, key="stl_proj_filter")

        view = res[res["심각도"].isin(sev_sel)]
        if rule_sel:
            view = view[view["점검항목"].isin(rule_sel)]
        if proj_sel != "전체 과제":
            view = view[view["과제/사업단명"] == proj_sel]
        view = view.reset_index(drop=True)
        vkeys = review_keys(view).tolist()

        st.markdown(f"##### 📋 점검 결과 ({len(view)}건)")
        st.caption("✔ 확인 칸에 체크하고 아래 **[확인 완료]** 를 누르면, 담당자가 확인해 **문제없는 건**으로 기록되고 이 목록에서 사라집니다. "
                   "아래 버튼으로 **지금 보이는 목록**을 한 번에 선택할 수 있습니다(필터를 바꾸면 선택은 초기화됩니다).")

        # ── 일괄 선택 버튼 ──────────────────────────────
        bulk_key = f"stl_rv_bulk_{cur_b}"
        cur_sig = _sig(vkeys)
        bulk = st.session_state.get(bulk_key) or {}
        if bulk.get("sig") != cur_sig:          # 목록(필터·내용)이 바뀌었으면 선택 상태를 비웁니다
            bulk = {"sig": cur_sig, "mode": "none", "n": bulk.get("n", 0)}
        bc1, bc2, bc3, _bsp = st.columns([1.2, 1.2, 2.2, 3])
        clicked = None
        with bc1:
            if st.button("☑ 전체 선택", key=f"stl_rv_all_{cur_b}_{ver}", use_container_width=True, disabled=(len(view) == 0)):
                clicked = "all"
        with bc2:
            if st.button("☐ 전체 해제", key=f"stl_rv_none_{cur_b}_{ver}", use_container_width=True, disabled=(len(view) == 0)):
                clicked = "none"
        with bc3:
            if st.button("☑ 🔴 중대 제외 전체 선택", key=f"stl_rv_nohigh_{cur_b}_{ver}", use_container_width=True, disabled=(len(view) == 0),
                         help="중대 건은 사유를 적어야 하므로, 나머지만 먼저 한꺼번에 선택할 때 쓰세요."):
                clicked = "nohigh"
        if clicked:
            st.session_state[bulk_key] = {"sig": cur_sig, "mode": clicked, "n": bulk.get("n", 0) + 1}
            (getattr(st, "rerun", None) or st.experimental_rerun)()

        if bulk["mode"] == "all":
            init_check = np.full(len(view), True)
        elif bulk["mode"] == "nohigh":
            init_check = (view["심각도"] != SEV_HIGH).to_numpy()
        else:
            init_check = np.full(len(view), False)

        show = view.copy()
        show.insert(0, "✔ 확인", init_check)
        edited = st.data_editor(
            show, use_container_width=True, hide_index=True, height=420,
            disabled=[c for c in show.columns if c != "✔ 확인"],
            column_config={
                "✔ 확인": st.column_config.CheckboxColumn("✔ 확인", help="문제없음을 확인한 건에 체크"),
                "지출액": st.column_config.NumberColumn("지출액", format=MONEY_FMT),
            },
            key=f"stl_rv_ed_{cur_b}_{ver}_{cur_sig}_{bulk['n']}",   # 필터·내용·일괄선택이 바뀌면 체크 상태를 새로 시작
        )
        picked = edited["✔ 확인"].fillna(False).astype(bool).to_numpy()
        n_pick = int(picked.sum())
        p1, p2 = st.columns([3, 1.3])
        with p1:
            memo = st.text_input("확인 사유 / 메모 (🔴 중대 건은 필수)", key=f"stl_rv_memo_{cur_b}_{ver}",
                                 placeholder="예: 행사 2회분으로 구입처가 다름 — 증빙 확인함")
        with p2:
            st.write("")
            go_rv = st.button(f"✅ 확인 완료 ({n_pick}건)", disabled=(n_pick == 0), key=f"stl_rv_go_{cur_b}_{ver}",
                              use_container_width=True, type="primary")
        if go_rv:
            sel = view[picked]
            if (sel["심각도"] == SEV_HIGH).any() and not memo.strip():
                st.error("🔴 중대 건이 포함되어 있어 확인 사유를 적어야 합니다.")
            else:
                try:
                    n_ok = mark_reviewed(cur_b, sel, memo)
                except Exception as ex:
                    st.error(f"저장하지 못했습니다: {ex}")
                else:
                    st.session_state["stl_rv_ver"] = ver + 1
                    st.session_state["stl_rv_msg"] = f"✅ {n_ok}건을 확인 완료로 처리했습니다."
                    (getattr(st, "rerun", None) or st.experimental_rerun)()
        st.caption("※ `No` 는 [💼 과제별 예산·지출 워크스페이스]의 지출 목록에서 해당 건을 찾는 번호입니다. 비어 있으면 세목 합계 기준 점검입니다.")

        summary = pd.crosstab(res["과제/사업단명"].replace("", "(세목 단위)"), res["심각도"]).reset_index()
        with st.expander("📊 과제별 점검 건수 요약", expanded=False):
            st.dataframe(summary, use_container_width=True, hide_index=True)

        _sheets = {"정산점검결과": res, "과제별요약": summary}
        if len(done_df):
            _sheets["확인완료내역"] = done_df
        st.download_button(
            "📥 점검 결과 엑셀 다운로드 (.xlsx)",
            data=_to_excel_bytes(_sheets),
            file_name=f"정산점검결과_{cur_b}_{selected_year_str}_{date.today():%Y%m%d}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            key="stl_dl_check",
        )

    if len(done_df):
        with st.expander(f"✅ 확인 완료한 건 ({len(done_df)}건) — 잘못 눌렀으면 되돌릴 수 있습니다", expanded=False):
            dkeys = review_keys(done_df).tolist()
            dshow = done_df[["심각도", "점검항목", "과제/사업단명", "지출일자", "지출액", "지출처/적요",
                             "확인자", "확인일시", "사유", "No"]].copy()
            dshow.insert(0, "↩ 되돌리기", False)
            ded = st.data_editor(
                dshow, use_container_width=True, hide_index=True,
                disabled=[c for c in dshow.columns if c != "↩ 되돌리기"],
                column_config={
                    "↩ 되돌리기": st.column_config.CheckboxColumn("↩ 되돌리기", help="체크하면 다시 점검 목록에 나타납니다"),
                    "지출액": st.column_config.NumberColumn("지출액", format=MONEY_FMT),
                },
                key=f"stl_rv_undo_{cur_b}_{ver}_{_sig(dkeys)}",
            )
            upicked = ded["↩ 되돌리기"].fillna(False).astype(bool).to_numpy()
            if st.button(f"↩ 선택 {int(upicked.sum())}건을 점검 목록으로 되돌리기", disabled=(int(upicked.sum()) == 0),
                         key=f"stl_rv_undo_go_{cur_b}_{ver}"):
                try:
                    n_un = unmark_reviewed(cur_b, [k for k, p in zip(dkeys, upicked) if p])
                except Exception as ex:
                    st.error(f"저장하지 못했습니다: {ex}")
                else:
                    st.session_state["stl_rv_ver"] = ver + 1
                    st.session_state["stl_rv_msg"] = f"↩ {n_un}건을 점검 목록으로 되돌렸습니다."
                    (getattr(st, "rerun", None) or st.experimental_rerun)()

    with st.expander("📖 어떤 항목을 점검하나요?", expanded=False):
        st.markdown(
            "- 🔴 **필수값 누락 · 중복 의심 · 세목 예산 초과 · 예산 미편성 세목 지출**\n"
            "- 🟠 **적요 부실 · 쪼개기 의심 · 결재/보완 장기 대기 · 품의중 기한 경과 · 미래 일자 지급완료**\n"
            "- 🟡 **주말 집행 · 차수 기간 밖 일자 · 비고(증빙) 미기재**\n\n"
            "※ 쪼개기 의심은 적요 앞의 [구입처] 기준입니다. 사업비 계좌처럼 거의 모든 건에 똑같이 붙은 이름은 지급처로 보고 자동 제외합니다.\n"
            "※ 공휴일 판정은 하지 않습니다(주말만 표시). 자동 점검은 *참고용*이며 최종 판단은 담당자가 합니다.\n"
            "※ [확인 완료]로 처리한 건은 목록에서 숨겨지고 확인자·일시·사유가 기록됩니다. 그 건의 금액·일자·적요가 바뀌면 다시 나타납니다."
        )


def _render_close_tab(cur_b, selected_year_str, b_p_df, b_e_df, won_fn):
    st.caption("💡 연말에 **과제별로 얼마가 남았는지**, 그중 얼마를 이월하고 얼마를 반납(불용)할지 미리 계산해 보는 화면입니다. **장부는 바뀌지 않습니다.**")
    tbl = build_closing_table(b_p_df, b_e_df)
    if tbl.empty:
        st.info("등록된 과제가 없습니다.")
        return

    tbl["이월예정액"] = (tbl["당해잔액"] - tbl["품의중"]).clip(lower=0).astype("int64")
    show_cols = ["과제코드", "과제/사업단명", "당해배정액", "당해지출", "당해잔액", "품의중", "이월금", "이월지출", "이월잔액", "이월예정액"]
    money = {c: st.column_config.NumberColumn(c, format=MONEY_FMT) for c in show_cols[2:9]}
    money["이월예정액"] = st.column_config.NumberColumn("✏️ 다음 차수 이월 예정액", format=MONEY_FMT, min_value=0, step=10000,
                                                      help="기본값 = 당해잔액 − 품의중. 사업 지침에 따라 직접 수정하세요.")
    edited = st.data_editor(
        tbl[show_cols], use_container_width=True, hide_index=True,
        disabled=show_cols[:9], column_config=money,
        key=f"stl_close_editor_{cur_b}_{selected_year_str}",
    )

    ed = edited.copy()
    ed["이월예정액"] = pd.to_numeric(ed["이월예정액"], errors="coerce").fillna(0).astype("int64")
    ed["반납·불용예정액"] = ed["당해잔액"] + ed["이월잔액"] - ed["품의중"] - ed["이월예정액"]
    bad = ed[ed["반납·불용예정액"] < 0]

    t1, t2, t3, t4 = st.columns(4)
    t1.metric("총 잔액 (당해+이월금)", won_fn(int((ed["당해잔액"] + ed["이월잔액"]).sum())))
    t2.metric("품의중(예정) 합계", won_fn(int(ed["품의중"].sum())))
    t3.metric("이월 예정 합계", won_fn(int(ed["이월예정액"].sum())))
    t4.metric("반납·불용 예정 합계", won_fn(int(ed.loc[ed["반납·불용예정액"] > 0, "반납·불용예정액"].sum())))

    if len(bad):
        st.error("🚫 이월 예정액이 잔액보다 큰 과제가 있습니다: " + ", ".join(bad["과제/사업단명"].tolist()))
    neg = ed[(ed["당해잔액"] < 0) | (ed["이월잔액"] < 0)]
    if len(neg):
        st.warning("⚠️ 잔액이 마이너스인 과제가 있습니다(예산 초과): " + ", ".join(neg["과제/사업단명"].tolist()))

    st.dataframe(
        ed[["과제코드", "과제/사업단명", "당해잔액", "이월잔액", "품의중", "이월예정액", "반납·불용예정액"]],
        use_container_width=True, hide_index=True,
        column_config={c: st.column_config.NumberColumn(c, format=MONEY_FMT) for c in ["당해잔액", "이월잔액", "품의중", "이월예정액", "반납·불용예정액"]},
    )
    st.caption("※ 이월·반납 가능 여부와 비율은 사업 협약서·지침에 따릅니다. 전년 이월금의 미사용분은 재이월되지 않고 반납·불용 처리되는 경우가 많으니 반드시 확인하세요.")
    st.download_button(
        "📥 마감 시뮬레이션 엑셀 다운로드 (.xlsx)",
        data=_to_excel_bytes({"마감시뮬레이션": ed}),
        file_name=f"마감시뮬레이션_{cur_b}_{selected_year_str}_{date.today():%Y%m%d}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
        key="stl_dl_close",
    )