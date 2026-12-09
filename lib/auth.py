import streamlit as st

from lib.db import get_client
from lib.ui import apply_theme, hero

APP_TITLE = "Payments and Land Allocation"
APP_SUBTITLE = "Record payments, allocate them to land and plots, and track every balance"

# Core roles (same idea as the Chambers app)
GLOBAL_ROLES = ("admin",)
ROLE_LABELS = {"admin": "Admin", "staff": "Staff"}

# Real estate access levels, switched on or off per person in Staff and Access
ACCESS_LABELS = {
    "enter": "Enter payments",
    "approve": "Approve payments",
    "check": "Check payments",
    "accounts": "Add accounts remarks",
}


def is_admin(p) -> bool:
    return p.get("role") in GLOBAL_ROLES


is_global = is_admin  # name used by the other Nexxora apps


def has_access(p, level: str) -> bool:
    return is_admin(p) or level in (p.get("access") or [])


def can_see_money(p) -> bool:
    return is_admin(p) or any(a in (p.get("access") or []) for a in ACCESS_LABELS)


def access_summary(p) -> str:
    if is_admin(p):
        return "Admin"
    labels = [ACCESS_LABELS[a] for a in ACCESS_LABELS if a in (p.get("access") or [])]
    return ", ".join(labels) if labels else "General staff (no payment access)"


def branch_name(p) -> str:
    b = p.get("branches") or {}
    if b.get("name"):
        return b["name"]
    return "All branches" if is_admin(p) else "No branch yet"


def _load_profile(sb, user_id):
    res = (
        sb.table("profiles")
        .select("*, branches(name)")
        .eq("id", user_id)
        .single()
        .execute()
    )
    return res.data


def login_form():
    apply_theme()
    left, mid, right = st.columns([1, 2, 1])
    with mid:
        hero(APP_TITLE, APP_SUBTITLE)
        with st.form("login"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            go = st.form_submit_button("Sign in", type="primary")
        st.caption("Forgot your password? Ask an Admin to reset it for you.")
        st.caption("Powered by Nexxora Business Brain")
    if go:
        sb = get_client()
        try:
            res = sb.auth.sign_in_with_password(
                {"email": email.strip(), "password": password}
            )
            profile = _load_profile(sb, res.user.id)
        except Exception as e:
            print(f"[login] {e}")
            with mid:
                st.error("We couldn't sign you in. Check your email and password and try again.")
                st.caption(f"Technical detail (temporary): {type(e).__name__}: {e}")
            return
        if not profile or not profile.get("is_active"):
            try:
                sb.auth.sign_out()
            except Exception:
                pass
            with mid:
                st.error("This account is not active. Please contact an Admin.")
            return
        st.session_state["profile"] = profile
        st.rerun()


def logout():
    try:
        get_client().auth.sign_out()
    except Exception:
        pass
    st.session_state.clear()
    st.rerun()


def _change_password():
    with st.expander("Change my password"):
        with st.form("change_pw", clear_on_submit=True):
            p1 = st.text_input("New password", type="password")
            p2 = st.text_input("Repeat new password", type="password")
            go = st.form_submit_button("Update password")
        if go:
            if len(p1) < 8:
                st.error("Use at least 8 characters.")
            elif p1 != p2:
                st.error("The two passwords don't match.")
            else:
                try:
                    get_client().auth.update_user({"password": p1})
                    st.success("Password updated.")
                except Exception as e:
                    print(f"[change password] {e}")
                    st.error("Could not update the password. Please sign out, sign in again and retry.")


def require_login():
    """Call at the top of every page. Shows the login form if needed."""
    apply_theme()
    if "profile" not in st.session_state:
        login_form()
        st.stop()
    p = st.session_state["profile"]
    with st.sidebar:
        st.markdown(f"**{p.get('full_name') or p.get('email')}**")
        st.caption(f"{access_summary(p)} · {branch_name(p)}")
        _change_password()
        if st.button("Sign out"):
            logout()
    return p


def get_branches():
    res = get_client().table("branches").select("id, name").order("name").execute()
    return res.data or []


def log_action(action: str, detail: str = ""):
    try:
        get_client().table("audit_log").insert(
            {"action": action, "detail": detail}
        ).execute()
    except Exception:
        pass
