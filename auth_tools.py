# -*- coding: utf-8 -*-
"""
auth_tools.py  ―  로그인 · 사업별 권한 · 동시 저장 보호
=====================================================================
[하는 일]
 1) 개인별 아이디/비밀번호 로그인 (비밀번호는 암호화해서 users.json 에 저장)
 2) 역할 2가지
      · 관리자 : 모든 사업 / 사용자 관리 / 기준표·백업 / GitHub 동기화
      · 담당자 : 배정받은 사업만 보고 입력 (다른 사업 데이터는 화면에 아예 불러오지 않음)
 3) 여러 명이 동시에 쓸 때 서로의 저장 내용을 덮어쓰지 않도록 보호
      · 저장할 때 "내가 실제로 바꾼 사업"만 파일에 반영하고, 나머지는 파일의 최신 내용을 유지
      · 같은 사업을 두 사람이 동시에 고친 경우 경고 + 자동 백업
 4) 접속·저장 기록(audit_log.csv), 하루 1회 자동 백업(auto_backup 폴더)

[만들어지는 파일 - 모두 app.py 와 같은 폴더]
  users.json      계정 정보 (비밀번호는 암호화됨)      ※ 깃허브에 올리지 마세요
  audit_log.csv   접속·저장 기록
  auto_backup/    날짜별 자동 백업(최근 30일)
"""
import base64
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import time
from datetime import datetime

import pandas as pd
import streamlit as st

USERS_FILE = "users.json"
AUDIT_FILE = "audit_log.csv"
BACKUP_ROOT = "auto_backup"
KEEP_BACKUP_DAYS = 30

ROLE_ADMIN = "admin"
ROLE_STAFF = "staff"
ROLE_LABEL = {ROLE_ADMIN: "관리자", ROLE_STAFF: "담당자"}

# 담당자에게는 숨기는 메뉴 (app.py 의 NAV_OPTIONS 글자와 똑같아야 합니다)
ADMIN_ONLY_MENUS = ["⚙️ 기준표 · 백업/복원", "👥 사용자 · 권한 관리"]
SESSION_KEY = "_auth_user"

PBKDF2_ITERS = 200_000
MIN_PW_LEN = 8
MAX_FAILS = 5
LOCK_SECONDS = 600
ID_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,30}$")

BIZ_COL = "사업명"
SCOPED_TABLES = [
    ("businesses.csv", "businesses"),
    ("budget_projects.csv", "budget_projects"),
    ("expenses.csv", "expenses"),
    ("budget_details.csv", "budget_details"),
    ("kpi_details.csv", "kpi_details"),
    ("budget_history.csv", "budget_history"),
]
ALL_CSV = SCOPED_TABLES + [("categories.csv", "categories"), ("kpis.csv", "kpis")]

_FAILS = {}          # 아이디별 로그인 실패 시각 (서버가 켜져 있는 동안 유지)
_DUMMY = {"h": None}


# ─────────────────────────────────────────────
# 1. 비밀번호
# ─────────────────────────────────────────────
def _b64(b):
    return base64.b64encode(b).decode("ascii")


def hash_password(pw, iters=PBKDF2_ITERS):
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, iters)
    return f"pbkdf2_sha256${iters}${_b64(salt)}${_b64(dk)}"


def verify_password(pw, stored):
    try:
        algo, it, salt, dk = str(stored).split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), base64.b64decode(salt), int(it))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False


def password_problem(pw):
    """비밀번호가 규칙에 맞지 않으면 이유를, 괜찮으면 None 을 돌려줍니다."""
    if len(pw or "") < MIN_PW_LEN:
        return f"비밀번호는 {MIN_PW_LEN}자 이상이어야 합니다."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "비밀번호에는 영문과 숫자가 모두 들어가야 합니다."
    return None


def make_temp_password():
    alphabet = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
    pw = [secrets.choice(alphabet) for _ in range(7)] + [secrets.choice("23456789") for _ in range(3)]
    secrets.SystemRandom().shuffle(pw)
    return "".join(pw)


# ─────────────────────────────────────────────
# 2. 사용자 파일
# ─────────────────────────────────────────────
def load_users():
    if not os.path.exists(USERS_FILE):
        return {"users": {}}
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not isinstance(data.get("users"), dict):
            raise ValueError("bad format")
        return data
    except Exception:
        st.error("⚠️ `users.json` 파일을 읽을 수 없습니다. 파일이 손상되었을 수 있습니다. "
                 "백업본으로 되돌리거나 파일을 확인해 주세요. (임의로 지우면 첫 실행 화면으로 돌아갑니다)")
        st.stop()


def save_users(data):
    tmp = USERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, USERS_FILE)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _active_admins(users, exclude=None):
    return [k for k, v in users.items()
            if k != exclude and v.get("role") == ROLE_ADMIN and v.get("active", True)]


def create_user(uid, name, role, businesses, password, must_change=True):
    uid = (uid or "").strip().lower()
    name = (name or "").strip()
    if not ID_RE.match(uid):
        return False, "아이디는 영문·숫자·_ . - 로 3~30자여야 합니다."
    if not name:
        return False, "이름을 입력해 주세요."
    if role not in ROLE_LABEL:
        return False, "역할이 올바르지 않습니다."
    problem = password_problem(password)
    if problem:
        return False, problem
    biz = [str(b) for b in (businesses or [])]
    if role == ROLE_STAFF and not biz:
        return False, "담당자는 담당 사업을 1개 이상 선택해야 합니다."
    data = load_users()
    if uid in data["users"]:
        return False, "이미 있는 아이디입니다."
    data["users"][uid] = {
        "name": name, "role": role, "pw": hash_password(password),
        "businesses": [] if role == ROLE_ADMIN else biz,
        "active": True, "must_change": bool(must_change),
        "created": _now(), "last_login": "",
    }
    save_users(data)
    return True, "등록되었습니다."


def update_user(uid, name=None, role=None, businesses=None, active=None, password=None, must_change=None):
    data = load_users()
    users = data["users"]
    if uid not in users:
        return False, "없는 사용자입니다."
    u = users[uid]
    new_role = role if role is not None else u["role"]
    new_active = u.get("active", True) if active is None else bool(active)
    if u["role"] == ROLE_ADMIN and u.get("active", True):
        if (new_role != ROLE_ADMIN or not new_active) and not _active_admins(users, exclude=uid):
            return False, "마지막 남은 관리자는 해제하거나 비활성화할 수 없습니다."
    if name is not None:
        if not name.strip():
            return False, "이름을 입력해 주세요."
        u["name"] = name.strip()
    u["role"] = new_role
    u["active"] = new_active
    if businesses is not None:
        u["businesses"] = [] if new_role == ROLE_ADMIN else [str(b) for b in businesses]
    if new_role == ROLE_STAFF and not u.get("businesses"):
        return False, "담당자는 담당 사업을 1개 이상 선택해야 합니다."
    if password is not None:
        problem = password_problem(password)
        if problem:
            return False, problem
        u["pw"] = hash_password(password)
    if must_change is not None:
        u["must_change"] = bool(must_change)
    save_users(data)
    return True, "저장되었습니다."


def delete_user(uid, acting_uid=None):
    data = load_users()
    users = data["users"]
    if uid not in users:
        return False, "없는 사용자입니다."
    if uid == acting_uid:
        return False, "자기 자신은 삭제할 수 없습니다."
    if users[uid].get("role") == ROLE_ADMIN and not _active_admins(users, exclude=uid):
        return False, "마지막 남은 관리자는 삭제할 수 없습니다."
    del users[uid]
    save_users(data)
    return True, "삭제되었습니다."


def on_business_renamed(old, new):
    """사업명이 바뀌면 담당자 배정(과 국비/지방비 비율)도 새 이름으로 따라가게 합니다."""
    try:
        data = load_users()
        changed = False
        for u in data["users"].values():
            if old in u.get("businesses", []):
                u["businesses"] = [new if b == old else b for b in u["businesses"]]
                changed = True
        if changed:
            save_users(data)
    except Exception:
        pass
    try:
        import portfolio_settlement
        portfolio_settlement.rename_business(old, new)
    except Exception:
        pass
    log_event("사업명 변경", f"{old} → {new}")


# ─────────────────────────────────────────────
# 3. 기록
# ─────────────────────────────────────────────
def log_event(action, detail="", uid=None, name=None):
    try:
        u = st.session_state.get(SESSION_KEY) or {}
        new = not os.path.exists(AUDIT_FILE)
        with open(AUDIT_FILE, "a", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["시각", "아이디", "이름", "구분", "내용"])
            w.writerow([_now(), uid or u.get("uid", ""), name or u.get("name", ""), action, str(detail)[:300]])
    except Exception:
        pass


# ─────────────────────────────────────────────
# 4. 로그인 / 로그아웃
# ─────────────────────────────────────────────
def _session_user(uid, u):
    return {"uid": uid, "name": u.get("name", uid), "role": u.get("role", ROLE_STAFF),
            "businesses": list(u.get("businesses", []))}


def authenticate(uid, password):
    """(사용자정보 또는 None, 사유) 를 돌려줍니다. 사유: ok / bad / locked"""
    uid = (uid or "").strip().lower()
    now = time.time()
    fails = [t for t in _FAILS.get(uid, []) if now - t < LOCK_SECONDS]
    if len(fails) >= MAX_FAILS:
        _FAILS[uid] = fails
        return None, "locked"
    data = load_users()
    u = data["users"].get(uid)
    if _DUMMY["h"] is None:
        _DUMMY["h"] = hash_password("dummy-password-1")
    ok = verify_password(password or "", u["pw"] if u else _DUMMY["h"])
    if ok and u and u.get("active", True):
        _FAILS.pop(uid, None)
        u["last_login"] = _now()
        try:
            save_users(data)
        except Exception:
            pass
        return _session_user(uid, u), "ok"
    fails.append(now)
    _FAILS[uid] = fails
    return None, "bad"


def logout():
    log_event("로그아웃")
    for k in list(st.session_state.keys()):
        del st.session_state[k]


def current_user():
    return st.session_state.get(SESSION_KEY)


def is_admin():
    u = current_user()
    return bool(u and u.get("role") == ROLE_ADMIN)


def filter_menus(options):
    if is_admin():
        return list(options)
    return [m for m in options if m not in ADMIN_ONLY_MENUS]


def _login_banner():
    st.markdown(
        """<div style="text-align:center;padding:28px 0 6px 0;">
        <div style="font-size:13px;font-weight:700;color:#006837;">🏛️ 전남대학교 앵커사업단</div>
        <div style="font-size:22px;font-weight:800;color:#003D22;margin-top:4px;">예산 · 지출 · 성과 통합관리 시스템</div>
        </div>""", unsafe_allow_html=True)


def _render_first_admin_setup():
    _login_banner()
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        st.info("처음 실행입니다. 시스템 전체를 관리할 **관리자 계정**을 먼저 만들어 주세요.")
        with st.form("first_admin_form"):
            uid = st.text_input("관리자 아이디", value="admin")
            name = st.text_input("이름")
            pw1 = st.text_input("비밀번호 (8자 이상, 영문+숫자)", type="password")
            pw2 = st.text_input("비밀번호 확인", type="password")
            go = st.form_submit_button("관리자 계정 만들기", use_container_width=True)
        if go:
            if pw1 != pw2:
                st.error("비밀번호 확인이 일치하지 않습니다.")
            else:
                ok, msg = create_user(uid, name, ROLE_ADMIN, [], pw1, must_change=False)
                if ok:
                    user, _ = authenticate(uid, pw1)
                    if user:
                        st.session_state[SESSION_KEY] = user
                        log_event("최초 관리자 생성", uid)
                    st.rerun()
                else:
                    st.error(msg)


def _render_login(notice=None):
    _login_banner()
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        if notice:
            st.warning(notice)
        st.markdown("##### 🔐 로그인")
        with st.form("login_form"):
            uid = st.text_input("아이디")
            pw = st.text_input("비밀번호", type="password")
            go = st.form_submit_button("로그인", use_container_width=True)
        if go:
            user, why = authenticate(uid, pw)
            if user:
                st.session_state[SESSION_KEY] = user
                log_event("로그인", "", uid=user["uid"], name=user["name"])
                st.rerun()
            elif why == "locked":
                st.error(f"로그인 실패가 {MAX_FAILS}회 넘었습니다. {LOCK_SECONDS // 60}분 뒤에 다시 시도해 주세요.")
            else:
                log_event("로그인 실패", (uid or "")[:30], uid=(uid or "")[:30], name="")
                st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
        st.caption("계정이 없거나 비밀번호를 잊었다면 관리자에게 문의하세요.")


def _render_force_change(uid):
    _login_banner()
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid:
        st.warning("임시 비밀번호로 로그인했습니다. 본인만 아는 비밀번호로 먼저 바꿔 주세요.")
        with st.form("force_change_form"):
            pw1 = st.text_input("새 비밀번호 (8자 이상, 영문+숫자)", type="password")
            pw2 = st.text_input("새 비밀번호 확인", type="password")
            go = st.form_submit_button("비밀번호 변경", use_container_width=True)
        if go:
            if pw1 != pw2:
                st.error("비밀번호 확인이 일치하지 않습니다.")
            else:
                ok, msg = update_user(uid, password=pw1, must_change=False)
                if ok:
                    log_event("비밀번호 변경", "최초 변경")
                    st.rerun()
                else:
                    st.error(msg)
        if st.button("로그아웃", key="force_change_logout"):
            logout()
            st.rerun()


def require_login():
    """로그인이 안 되어 있으면 로그인 화면을 보여 주고 여기서 멈춥니다."""
    users = load_users()["users"]
    if not users:
        _render_first_admin_setup()
        st.stop()
    cur = st.session_state.get(SESSION_KEY)
    notice = None
    if cur:
        u = users.get(cur.get("uid"))
        if (not u or not u.get("active", True) or u.get("role") != cur.get("role")
                or sorted(u.get("businesses", [])) != sorted(cur.get("businesses", []))):
            for k in list(st.session_state.keys()):
                del st.session_state[k]
            cur = None
            notice = "계정 정보나 권한이 바뀌어 다시 로그인이 필요합니다."
    if not cur:
        _render_login(notice)
        st.stop()
    if users[cur["uid"]].get("must_change"):
        _render_force_change(cur["uid"])
        st.stop()
    if cur["role"] == ROLE_STAFF and not cur["businesses"]:
        st.warning("배정된 관리사업이 없습니다. 관리자에게 권한을 요청해 주세요.")
        if st.button("로그아웃", key="no_biz_logout"):
            logout()
            st.rerun()
        st.stop()
    return cur


def render_account_box():
    """사이드바 맨 위: 내 정보 / 로그아웃 / 비밀번호 변경"""
    u = current_user()
    if not u:
        return
    st.markdown(f"👤 **{u['name']}** · {ROLE_LABEL.get(u['role'], '')}")
    if u["role"] == ROLE_STAFF:
        st.caption("담당 사업: " + ", ".join(u["businesses"]))
    c1, c2 = st.columns(2)
    if c1.button("로그아웃", key="btn_logout", use_container_width=True):
        logout()
        st.rerun()
    with st.expander("🔑 비밀번호 변경"):
        with st.form("pw_change_form", clear_on_submit=True):
            old = st.text_input("현재 비밀번호", type="password")
            n1 = st.text_input("새 비밀번호", type="password")
            n2 = st.text_input("새 비밀번호 확인", type="password")
            go = st.form_submit_button("변경", use_container_width=True)
        if go:
            users = load_users()["users"]
            me = users.get(u["uid"], {})
            if not verify_password(old, me.get("pw", "")):
                st.error("현재 비밀번호가 맞지 않습니다.")
            elif n1 != n2:
                st.error("새 비밀번호 확인이 일치하지 않습니다.")
            else:
                ok, msg = update_user(u["uid"], password=n1)
                if ok:
                    log_event("비밀번호 변경")
                    st.success("비밀번호가 변경되었습니다.")
                else:
                    st.error(msg)
    st.divider()


# ─────────────────────────────────────────────
# 5. 사용자 관리 화면 (관리자 전용)
# ─────────────────────────────────────────────
def render_user_admin(business_names):
    if not is_admin():
        st.error("관리자만 사용할 수 있는 메뉴입니다.")
        return
    st.markdown('<div class="sec-title">👥 사용자 · 권한 관리</div>', unsafe_allow_html=True)
    notice = st.session_state.pop("_pw_notice", None)
    if notice:
        st.success(f"✅ **{notice[0]}** 님의 임시 비밀번호: `{notice[1]}`  — 지금만 보이니 전달해 주세요. (처음 로그인할 때 바꾸게 됩니다)")

    me = current_user()["uid"]
    names = sorted({str(n) for n in business_names if str(n).strip()})
    data = load_users()
    users = data["users"]
    t1, t2, t3, t4, t5 = st.tabs(["👤 사용자 목록 · 수정", "➕ 사용자 등록", "🕘 접속 · 저장 기록", "🆕 가입 승인", "⚙️ 회원가입 설정"])

    with t1:
        rows = []
        for k, v in users.items():
            rows.append({
                "아이디": k, "이름": v.get("name", ""), "역할": ROLE_LABEL.get(v.get("role"), ""),
                "담당 사업": "전체" if v.get("role") == ROLE_ADMIN else ", ".join(v.get("businesses", [])),
                "상태": "승인 대기" if v.get("status") == "pending" else ("사용" if v.get("active", True) else "중지"),
                "최근 로그인": v.get("last_login", ""),
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        orphan = sorted({b for v in users.values() for b in v.get("businesses", []) if b not in names})
        if orphan:
            st.warning("담당 사업으로 지정됐지만 현재 목록에 없는 사업명: " + ", ".join(orphan)
                       + " (사업명이 바뀌었거나 삭제된 경우입니다. 아래에서 다시 지정해 주세요.)")
        if users:
            sel = st.selectbox("수정할 사용자", list(users.keys()),
                               format_func=lambda k: f"{k} ({users[k].get('name', '')})", key="ua_sel")
            u = users[sel]
            with st.form(f"ua_edit_{sel}"):
                e_name = st.text_input("이름", value=u.get("name", ""))
                e_role = st.radio("역할", [ROLE_STAFF, ROLE_ADMIN], format_func=lambda r: ROLE_LABEL[r],
                                  index=0 if u.get("role") == ROLE_STAFF else 1, horizontal=True)
                opts = sorted(set(names) | set(u.get("businesses", [])))
                e_biz = st.multiselect("담당 사업 (담당자만 해당)", opts,
                                       default=[b for b in u.get("businesses", []) if b in opts])
                e_active = st.checkbox("사용 중", value=u.get("active", True))
                go = st.form_submit_button("💾 변경 저장", use_container_width=True)
            if go:
                ok, msg = update_user(sel, name=e_name, role=e_role, businesses=e_biz, active=e_active)
                if ok:
                    log_event("사용자 수정", sel)
                    st.rerun()
                else:
                    st.error(msg)
            c1, c2 = st.columns(2)
            if c1.button("🔑 임시 비밀번호 다시 발급", key=f"ua_reset_{sel}", use_container_width=True):
                tmp = make_temp_password()
                ok, msg = update_user(sel, password=tmp, must_change=True)
                if ok:
                    st.session_state["_pw_notice"] = (sel, tmp)
                    log_event("비밀번호 초기화", sel)
                    st.rerun()
                else:
                    st.error(msg)
            with c2:
                sure = st.checkbox("삭제 확인", key=f"ua_del_chk_{sel}")
                if st.button("🗑️ 사용자 삭제", key=f"ua_del_{sel}", disabled=not sure, use_container_width=True):
                    ok, msg = delete_user(sel, acting_uid=me)
                    if ok:
                        log_event("사용자 삭제", sel)
                        st.rerun()
                    else:
                        st.error(msg)
        st.caption("※ 권한을 바꾸면 해당 사용자는 다음 화면 이동 때 자동으로 로그아웃되어 다시 로그인합니다.")

    with t2:
        tmp_key = "_new_tmp_pw"
        if tmp_key not in st.session_state:
            st.session_state[tmp_key] = make_temp_password()
        with st.form("ua_add", clear_on_submit=False):
            n_id = st.text_input("아이디 (영문·숫자, 3자 이상)")
            n_name = st.text_input("이름")
            n_role = st.radio("역할", [ROLE_STAFF, ROLE_ADMIN], format_func=lambda r: ROLE_LABEL[r], horizontal=True)
            n_biz = st.multiselect("담당 사업 (담당자는 필수)", names)
            n_pw = st.text_input("임시 비밀번호", value=st.session_state[tmp_key])
            go = st.form_submit_button("➕ 등록", use_container_width=True)
        if go:
            ok, msg = create_user(n_id, n_name, n_role, n_biz, n_pw, must_change=True)
            if ok:
                log_event("사용자 등록", n_id)
                st.session_state["_pw_notice"] = (n_id.strip().lower(), n_pw)
                st.session_state[tmp_key] = make_temp_password()
                st.rerun()
            else:
                st.error(msg)
        st.caption("등록한 임시 비밀번호는 본인에게 따로 전달해 주세요. 처음 로그인하면 새 비밀번호로 바꾸게 됩니다.")

    with t3:
        if os.path.exists(AUDIT_FILE):
            try:
                lg = pd.read_csv(AUDIT_FILE, dtype=str, keep_default_na=False, encoding="utf-8-sig")
                who = st.selectbox("사용자 필터", ["전체"] + sorted(lg["아이디"].unique().tolist()), key="ua_log_who")
                if who != "전체":
                    lg = lg[lg["아이디"] == who]
                st.dataframe(lg.iloc[::-1].head(300), use_container_width=True, hide_index=True)
                st.download_button("📥 전체 기록 내려받기", data=open(AUDIT_FILE, "rb").read(),
                                   file_name="audit_log.csv", mime="text/csv")
            except Exception as ex:
                st.error(f"기록을 읽을 수 없습니다: {ex}")
        else:
            st.info("아직 기록이 없습니다.")

    _render_signup_tabs(t4, t5, names)


# ─────────────────────────────────────────────
# 6. 사업별 데이터 범위 (담당자는 자기 사업 데이터만 불러옴)
# ─────────────────────────────────────────────


def allowed_set(ss=None):
    ss = st.session_state if ss is None else ss
    u = ss.get(SESSION_KEY) or {}
    if u.get("role") == ROLE_ADMIN:
        return None
    return {str(b) for b in u.get("businesses", [])}


def _restrict(ss, allowed):
    if allowed is None:
        return
    for _, key in SCOPED_TABLES:
        df = ss.get(key)
        if isinstance(df, pd.DataFrame) and BIZ_COL in df.columns:
            ss[key] = df[df[BIZ_COL].fillna("").astype(str).isin(allowed)].reset_index(drop=True)


def _norm_cell(v):
    s = "" if v is None or (isinstance(v, float) and v != v) else str(v).strip()
    if re.fullmatch(r"-?\d+\.0+", s):
        s = s.split(".")[0]
    return s


def _as_text_df(df):
    if not isinstance(df, pd.DataFrame) or df.empty or len(df.columns) == 0:
        return pd.DataFrame()
    t = pd.read_csv(io.StringIO(df.to_csv(index=False)), dtype=str, keep_default_na=False)
    return t.apply(lambda col: col.map(_norm_cell))


def _read_disk_text(fname):
    if not os.path.exists(fname):
        return pd.DataFrame()
    try:
        t = pd.read_csv(fname, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except Exception:
        return pd.DataFrame()
    return t.apply(lambda col: col.map(_norm_cell))


def _group_hashes(tdf):
    """사업명별로 '내용 지문'을 만듭니다. (행 순서·빈 칸·1000 과 1000.0 차이는 무시)"""
    if tdf is None or tdf.empty or BIZ_COL not in tdf.columns:
        return {}
    cols = list(tdf.columns)
    out = {}
    for name, g in tdf.groupby(BIZ_COL, sort=False):
        rows = []
        for rec in g.itertuples(index=False, name=None):
            rows.append("\x1f".join(f"{c}={v}" for c, v in sorted(zip(cols, rec)) if v != ""))
        rows.sort()
        out[str(name)] = hashlib.sha1("\x1e".join(rows).encode("utf-8")).hexdigest()
    return out


def refresh_snapshots(ss):
    snap_s, snap_d = {}, {}
    for fname, key in SCOPED_TABLES:
        snap_s[key] = _group_hashes(_as_text_df(ss.get(key)))
        snap_d[key] = _group_hashes(_read_disk_text(fname))
    ss["_snap_sess"] = snap_s
    ss["_snap_disk"] = snap_d


def scope_session_data(ss=None):
    """로그인 직후 데이터를 처음 읽어 온 뒤 한 번 호출합니다."""
    ss = st.session_state if ss is None else ss
    _restrict(ss, allowed_set(ss))
    refresh_snapshots(ss)


def _backup_files(tag):
    dest = os.path.join(BACKUP_ROOT, tag)
    os.makedirs(dest, exist_ok=True)
    for fname, _ in ALL_CSV:
        if os.path.exists(fname):
            shutil.copy2(fname, os.path.join(dest, fname))


def _daily_backup():
    try:
        tag = datetime.now().strftime("%Y%m%d")
        if not os.path.isdir(os.path.join(BACKUP_ROOT, tag)):
            _backup_files(tag)
            days = sorted(d for d in os.listdir(BACKUP_ROOT)
                          if re.fullmatch(r"\d{8}", d) and os.path.isdir(os.path.join(BACKUP_ROOT, d)))
            for old in days[:-KEEP_BACKUP_DAYS]:
                shutil.rmtree(os.path.join(BACKUP_ROOT, old), ignore_errors=True)
    except Exception:
        pass


def begin_save(ss=None, note=""):
    """저장 직전: '내가 바꾼 사업'만 내 화면 데이터를 쓰고, 나머지는 파일의 최신 내용을 유지하도록 합칩니다."""
    ss = st.session_state if ss is None else ss
    allowed = allowed_set(ss)
    snap_s = ss.get("_snap_sess")
    snap_d = ss.get("_snap_disk")
    conflicts = []
    try:
        _daily_backup()
        merged_plan = {}
        for fname, key in SCOPED_TABLES:
            cur = ss.get(key)
            if not isinstance(cur, pd.DataFrame) or BIZ_COL not in cur.columns:
                continue
            sess_h = _group_hashes(_as_text_df(cur))
            if snap_s is None or key not in snap_s:
                touched = set(sess_h)
            else:
                old = snap_s[key]
                touched = {n for n in (set(sess_h) | set(old)) if sess_h.get(n) != old.get(n)}
            if allowed is not None:
                touched &= allowed
            if not os.path.exists(fname):
                continue
            try:
                disk_raw = pd.read_csv(fname, encoding="utf-8-sig")
            except Exception:
                continue
            if disk_raw.empty or BIZ_COL not in disk_raw.columns:
                continue
            disk_h = _group_hashes(_read_disk_text(fname))
            if snap_d is not None and key in snap_d:
                for n in touched:
                    if disk_h.get(n) != snap_d[key].get(n):
                        conflicts.append(n)
            merged_plan[key] = (disk_raw, cur, touched)
        if conflicts:
            _backup_files("conflict_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
        for key, (disk_raw, cur, touched) in merged_plan.items():
            tl = list(touched)
            keep = disk_raw[~disk_raw[BIZ_COL].fillna("").astype(str).isin(tl)]
            mine = cur[cur[BIZ_COL].fillna("").astype(str).isin(tl)]
            parts = [p for p in (keep, mine) if len(p)]
            ss[key] = pd.concat(parts, ignore_index=True) if parts else cur.iloc[0:0].copy()
    except Exception as ex:
        log_event("저장 보호 오류", str(ex)[:200])
    if conflicts:
        names = ", ".join(sorted(set(conflicts)))
        log_event("저장 충돌", names)
        try:
            st.toast(f"⚠️ [{names}] 사업을 다른 사용자도 방금 수정했습니다. 내 내용으로 저장했고, 이전 파일은 auto_backup 에 보관했습니다.", icon="⚠️")
        except Exception:
            pass
    log_event("저장", note)
    return conflicts


def end_save(ss=None):
    """저장 직후: 담당자 화면은 다시 자기 사업 범위로 되돌리고, 기준 지문을 새로 만듭니다."""
    ss = st.session_state if ss is None else ss
    try:
        _restrict(ss, allowed_set(ss))
        refresh_snapshots(ss)
    except Exception as ex:
        log_event("저장 후처리 오류", str(ex)[:200])



# =====================================================================
# 회원가입 · 가입 승인 · 전남대 로그인 화면  (아래는 뒤에 덧붙인 부분입니다)
# =====================================================================
SIGNUP_FILE = "signup_settings.json"
ST_PENDING = "pending"
MAX_PENDING = 30          # 승인 대기 최대 인원
SIGNUP_WINDOW = 600       # 가입 신청 속도 제한(초)
SIGNUP_LIMIT = 20         # 위 시간 안에 받을 최대 신청 수
_SIGNUPS = []
_LOGO_NAMES = ["cnu_logo.png", "cnu_logo.jpg", "cnu_logo.jpeg", "cnu_logo.webp", "cnu_logo.svg", "logo.png"]
_LOGO_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".webp": "image/webp", ".svg": "image/svg+xml"}


def load_signup_settings():
    d = {"enabled": True, "code": ""}
    try:
        with open(SIGNUP_FILE, "r", encoding="utf-8") as fh:
            d.update(json.load(fh))
    except Exception:
        pass
    d["enabled"] = bool(d.get("enabled", True))
    d["code"] = str(d.get("code", "") or "").strip()
    return d


def save_signup_settings(enabled, code):
    tmp = SIGNUP_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"enabled": bool(enabled), "code": (code or "").strip()}, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, SIGNUP_FILE)


def pending_users():
    return {k: v for k, v in load_users()["users"].items() if v.get("status") == ST_PENDING}


def request_signup(uid, name, affil, pw, pw2, code=""):
    """회원가입 신청을 '승인 대기' 상태로 저장합니다. (성공여부, 안내문) 반환."""
    s = load_signup_settings()
    if not s["enabled"]:
        return False, "현재 회원가입 신청을 받지 않습니다. 관리자에게 문의해 주세요."
    now = time.time()
    _SIGNUPS[:] = [t for t in _SIGNUPS if now - t < SIGNUP_WINDOW]
    if len(_SIGNUPS) >= SIGNUP_LIMIT:
        return False, "가입 신청이 몰리고 있습니다. 잠시 후 다시 시도해 주세요."
    if s["code"] and not hmac.compare_digest(str(code or "").strip().encode("utf-8"), s["code"].encode("utf-8")):
        return False, "가입 코드가 올바르지 않습니다. 관리자에게 코드를 문의해 주세요."
    uid = (uid or "").strip().lower()
    name = (name or "").strip()
    affil = (affil or "").strip()
    if not name:
        return False, "이름을 입력해 주세요."
    if not affil:
        return False, "소속·담당 업무(희망 관리사업)를 입력해 주세요. 관리자가 사업 권한을 정할 때 참고합니다."
    if not ID_RE.match(uid):
        return False, "아이디는 영문·숫자·_ . - 로 3~30자여야 합니다."
    if pw != pw2:
        return False, "비밀번호 확인이 일치하지 않습니다."
    problem = password_problem(pw)
    if problem:
        return False, problem
    data = load_users()
    users = data["users"]
    if uid in users:
        return False, "이미 사용 중인 아이디입니다. 다른 아이디를 입력해 주세요."
    if sum(1 for v in users.values() if v.get("status") == ST_PENDING) >= MAX_PENDING:
        return False, "승인 대기 인원이 많아 지금은 신청할 수 없습니다. 관리자에게 문의해 주세요."
    users[uid] = {
        "name": name, "role": ROLE_STAFF, "pw": hash_password(pw), "businesses": [],
        "active": False, "status": ST_PENDING, "affil": affil[:100],
        "must_change": False, "created": _now(), "last_login": "",
    }
    save_users(data)
    _SIGNUPS.append(now)
    log_event("가입 신청", affil[:100], uid=uid, name=name)
    return True, "가입 신청이 접수되었습니다. 관리자가 승인하면 로그인할 수 있습니다."


def approve_signup(uid, role, businesses):
    data = load_users()
    u = data["users"].get(uid)
    if not u or u.get("status") != ST_PENDING:
        return False, "승인 대기 중인 신청이 아닙니다."
    if role not in ROLE_LABEL:
        return False, "역할이 올바르지 않습니다."
    biz = [str(b) for b in (businesses or [])]
    if role == ROLE_STAFF and not biz:
        return False, "담당자로 승인하려면 담당 사업을 1개 이상 선택해 주세요."
    u["role"] = role
    u["businesses"] = [] if role == ROLE_ADMIN else biz
    u["active"] = True
    u.pop("status", None)
    save_users(data)
    log_event("가입 승인", f"{uid} / {ROLE_LABEL[role]} / {', '.join(biz) or '전체'}")
    return True, "승인되었습니다."


def reject_signup(uid):
    data = load_users()
    u = data["users"].get(uid)
    if not u or u.get("status") != ST_PENDING:
        return False, "승인 대기 중인 신청이 아닙니다."
    del data["users"][uid]
    save_users(data)
    log_event("가입 거절", uid)
    return True, "거절(삭제)했습니다."


# ---- 로그인 검사: 승인 대기 계정은 비밀번호가 맞아도 'pending' 으로 알려 줌
_authenticate_base = authenticate


def authenticate(uid, password):
    key = (uid or "").strip().lower()
    u = load_users()["users"].get(key)
    if u and u.get("status") == ST_PENDING:
        now = time.time()
        fails = [t for t in _FAILS.get(key, []) if now - t < LOCK_SECONDS]
        if len(fails) >= MAX_FAILS:
            return None, "locked"
        if verify_password(password or "", u["pw"]):
            return None, "pending"
    return _authenticate_base(uid, password)


# ---- 전남대 색상 · 로고
def _logo_data():
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.getcwd(), here):
        for nm in _LOGO_NAMES:
            p = os.path.join(base, nm)
            if os.path.isfile(p):
                try:
                    with open(p, "rb") as fh:
                        return base64.b64encode(fh.read()).decode("ascii"), _LOGO_MIME.get(os.path.splitext(nm)[1], "image/png")
                except Exception:
                    pass
    return None, None


_CNU_CSS = """
<style>
.stApp{background:linear-gradient(160deg,#002A18 0%,#003D22 28%,#006837 68%,#2E8B57 100%) !important;}
[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],[data-testid="stHeader"],[data-testid="stToolbar"]{display:none !important;}
.block-container{padding-top:2rem !important;}
.cnu-hero{text-align:center;padding:10px 0 14px 0;}
.cnu-plate{width:104px;height:104px;margin:0 auto 14px auto;background:#fff;border-radius:50%;
  display:flex;align-items:center;justify-content:center;box-shadow:0 6px 22px rgba(0,0,0,.35);}
.cnu-plate img{width:74px;height:74px;object-fit:contain;}
.cnu-mark{font-size:24px;font-weight:900;color:#006837;letter-spacing:1px;}
.cnu-sub{font-size:14px;font-weight:700;color:#CFEBD9;letter-spacing:2px;}
.cnu-title{font-size:25px;font-weight:800;color:#FFFFFF;margin-top:5px;}
.cnu-gold{width:56px;height:3px;background:#E0B84A;margin:12px auto 0 auto;border-radius:2px;}
.stTabs,[data-testid="stTabs"]{background:#FFFFFF;border-radius:16px;padding:14px 24px 22px 24px;box-shadow:0 10px 34px rgba(0,0,0,.35);}
[data-testid="stForm"]{background:#FFFFFF;border:none !important;padding:0 !important;}
.stTabs [data-baseweb="tab"]{font-weight:700;}
.stTabs [aria-selected="true"]{color:#006837 !important;}
.stTabs [data-baseweb="tab-highlight"]{background-color:#006837 !important;}
.stFormSubmitButton button,[data-testid="stFormSubmitButton"] button{background:#006837 !important;color:#FFFFFF !important;border:none !important;font-weight:700;}
.stFormSubmitButton button:hover,[data-testid="stFormSubmitButton"] button:hover{background:#004D29 !important;}
.cnu-foot{text-align:center;color:#CFEBD9;font-size:12px;margin-top:16px;}
</style>
"""


def _logo_html():
    b64, mime = _logo_data()
    if b64:
        inner = f'<img src="data:{mime};base64,{b64}" alt="전남대학교">'
    else:
        inner = '<div class="cnu-mark">CNU</div>'
    return f'<div class="cnu-plate">{inner}</div>'


def _login_banner():
    st.markdown(_CNU_CSS, unsafe_allow_html=True)
    st.markdown(
        '<div class="cnu-hero">' + _logo_html()
        + '<div class="cnu-sub">전남대학교 앵커사업단</div>'
        + '<div class="cnu-title">예산 · 지출 · 성과 통합관리 시스템</div>'
        + '<div class="cnu-gold"></div></div>', unsafe_allow_html=True)


def _render_login(notice=None):
    _login_banner()
    sset = load_signup_settings()
    _, mid, _ = st.columns([1, 1.5, 1])
    with mid:
        if notice:
            st.warning(notice)
        flash = st.session_state.pop("_signup_done", None)
        if flash:
            st.success(flash)
        labels = ["🔐 로그인"] + (["📝 회원가입"] if sset["enabled"] else [])
        tabs = st.tabs(labels)
        with tabs[0]:
            with st.form("login_form"):
                uid = st.text_input("아이디")
                pw = st.text_input("비밀번호", type="password")
                go = st.form_submit_button("로그인", use_container_width=True)
            if go:
                user, why = authenticate(uid, pw)
                if user:
                    st.session_state[SESSION_KEY] = user
                    log_event("로그인", "", uid=user["uid"], name=user["name"])
                    st.rerun()
                elif why == "pending":
                    st.info("⏳ 가입 신청이 접수되어 **관리자 승인 대기 중**입니다. 승인되면 로그인할 수 있습니다.")
                elif why == "locked":
                    st.error(f"로그인 실패가 {MAX_FAILS}회 넘었습니다. {LOCK_SECONDS // 60}분 뒤에 다시 시도해 주세요.")
                else:
                    log_event("로그인 실패", (uid or "")[:30], uid=(uid or "")[:30], name="")
                    st.error("아이디 또는 비밀번호가 올바르지 않습니다.")
            st.caption("비밀번호를 잊었다면 관리자에게 문의하세요. 처음 이용하시면 '회원가입' 탭에서 신청해 주세요.")
        if sset["enabled"]:
            with tabs[1]:
                st.caption("신청 후 **관리자 승인**을 받아야 로그인할 수 있습니다. 담당 사업은 관리자가 지정합니다.")
                with st.form("signup_form"):
                    r_name = st.text_input("이름")
                    r_aff = st.text_input("소속 · 담당 업무 (희망 관리사업)", placeholder="예: 4-3 사업 담당 / ○○팀")
                    r_uid = st.text_input("아이디 (영문·숫자 3자 이상)")
                    r_pw1 = st.text_input("비밀번호 (8자 이상, 영문+숫자)", type="password")
                    r_pw2 = st.text_input("비밀번호 확인", type="password")
                    r_code = st.text_input("가입 코드", type="password",
                                           help="관리자에게 받은 코드를 입력하세요.") if sset["code"] else ""
                    r_go = st.form_submit_button("가입 신청", use_container_width=True)
                if r_go:
                    ok, msg = request_signup(r_uid, r_name, r_aff, r_pw1, r_pw2, r_code)
                    if ok:
                        st.session_state["_signup_done"] = "✅ " + msg
                        st.rerun()
                    else:
                        st.error(msg)
    st.markdown('<div class="cnu-foot">© Chonnam National University Anchor Project</div>', unsafe_allow_html=True)


# ---- 관리자 화면: 가입 승인 / 회원가입 설정
def _render_signup_tabs(t4, t5, names):
    with t4:
        pend = pending_users()
        if not pend:
            st.info("승인 대기 중인 가입 신청이 없습니다.")
        flash = st.session_state.pop("_su_flash", None)
        if flash:
            st.success(flash)
        for k, v in pend.items():
            with st.expander(f"{v.get('name', '')} ({k}) · {v.get('affil', '')} · 신청 {v.get('created', '')}", expanded=True):
                st.caption("신청자가 적은 소속·담당 업무를 보고 역할과 담당 사업을 정해 주세요. 승인 사실은 직접 알려 주셔야 합니다.")
                with st.form(f"su_form_{k}"):
                    role = st.radio("역할", [ROLE_STAFF, ROLE_ADMIN], format_func=lambda r: ROLE_LABEL[r],
                                    horizontal=True, key=f"su_role_{k}")
                    biz = st.multiselect("담당 사업 (담당자는 1개 이상)", names, key=f"su_biz_{k}")
                    c1, c2 = st.columns(2)
                    ok = c1.form_submit_button("✅ 승인", use_container_width=True)
                    no = c2.form_submit_button("🗑️ 거절(삭제)", use_container_width=True)
                if ok:
                    done, msg = approve_signup(k, role, biz)
                    if done:
                        st.session_state["_su_flash"] = f"✅ {k} 님을 승인했습니다."
                        st.rerun()
                    else:
                        st.error(msg)
                if no:
                    done, msg = reject_signup(k)
                    if done:
                        st.session_state["_su_flash"] = f"🗑️ {k} 님의 신청을 거절(삭제)했습니다."
                        st.rerun()
                    else:
                        st.error(msg)
    with t5:
        cfg = load_signup_settings()
        with st.form("su_settings"):
            en = st.checkbox("회원가입 신청 받기", value=cfg["enabled"])
            cd = st.text_input("가입 코드 (비우면 코드 없이 신청 가능)", value=cfg["code"],
                               help="팀원에게만 알려 주는 코드입니다. 외부인의 무분별한 신청을 줄입니다.")
            sv = st.form_submit_button("설정 저장", use_container_width=True)
        if sv:
            save_signup_settings(en, cd)
            log_event("회원가입 설정 변경", f"받기={'예' if en else '아니오'}, 코드={'있음' if (cd or '').strip() else '없음'}")
            st.success("저장했습니다.")
        st.caption("가입 신청자는 승인 전까지 어떤 사업 데이터도 볼 수 없습니다.")


# ---- 사이드바: 승인 대기 알림 (관리자)
_render_account_box_base = render_account_box


def render_account_box(*args, **kwargs):
    res = _render_account_box_base(*args, **kwargs)
    try:
        if is_admin():
            n = len(pending_users())
            if n:
                st.sidebar.warning(f"🆕 가입 승인 대기 {n}명 — '👥 사용자 · 권한 관리' ▶ '가입 승인'")
    except Exception:
        pass
    return res
