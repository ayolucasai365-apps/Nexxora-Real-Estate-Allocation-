import traceback

import streamlit as st

from lib.db import get_client
from lib.ui import apply_theme, hero

# The login background lives in its own file. If it ever fails to load,
# the login page still works, just without the scene.
try:
    from lib.login_scene import brand_header, login_style
except Exception as _scene_err:
    print(f"[login] scene not loaded: {_scene_err!r}")
    brand_header = None
    login_style = None

APP_TITLE = "Payments and Land Allocation"
APP_SUBTITLE = "Record payments, allocate them to land and plots, and track every balance"

# Brand colours for the login page
BRAND_WINE = "#7B1E3A"
BRAND_BLUE = "#1E5BD8"

# Set to False once login works, to hide technical details from users
SHOW_TECHNICAL_ERRORS = True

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

_HIDE_SIDEBAR = (
    "<style>"
    '[data-testid="stSidebar"], [data-testid="stSidebarNav"], '
    '[data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"], '
    '[data-testid="stExpandSidebarButton"], [data-testid="stSidebarCollapseButton"] '
    "{ display: none !important; }"
    "</style>"
)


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


def describe_error(e: Exception) -> str:
    """Pull every useful field out of a Supabase auth or PostgREST error."""
    parts = [type(e).__name__]
    for attr in ("status", "code", "message", "details", "hint"):
        val = getattr(e, attr, None)
        if val:
            parts.append(f"{attr}={val}")
    if len(parts) == 1:  # no structured fields, fall back to plain text
        parts.append(str(e))
    return " | ".join(parts)


def _load_profile(sb, user_id):
    """Returns (profile_or_None, problem_text_or_None).

    Does not use .single(), so "no row found" is reported clearly
    instead of raising a vague error.
    """
    try:
        res = (
            sb.table("profiles")
            .select("*, branches(name)")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )
    except Exception as e:
        # Most common cause: the branches join fails (no foreign key, or
        # more than one). Retry without it to isolate the cause.
        join_err = describe_error(e)
        print(f"[login] profile query with branches join failed: {join_err}")
        try:
            res = (
                sb.table("profiles")
                .select("*")
                .eq("id", user_id)
                .limit(1)
                .execute()
            )
        except Exception as e2:
            plain_err = describe_error(e2)
            print(f"[login] plain profile query failed: {plain_err}")
            return None, f"Profile query failed even without the join: {plain_err}"
        rows = res.data or []
        if not rows:
            return None, (
                "Profile query with the branches join failed AND no profile row "
                f"was returned. Join error: {join_err}"
            )
        return rows[0], f"Profile loaded but the branches join failed: {join_err}"

    rows = res.data or []
    if not rows:
        return None, (
            "Signed in OK, but no row in 'profiles' was returned for this user id "
            f"({user_id}). Either the row does not exist, its id differs from the "
            "auth user id, or row level security is blocking the read."
        )
    return rows[0], None


def _plain_header() -> str:
    return (
        '<h1 style="text-align:center;font-weight:800;margin-bottom:0">'
        f'<span style="color:{BRAND_WINE}">Quick</span>'
        f'<span style="color:{BRAND_BLUE}">Allocation</span></h1>'
        f'<p style="text-align:center">{APP_SUBTITLE}</p>'
    )


def login_form():
    apply_theme()

    scene_ok = False
    if login_style is not None:
        try:
            st.markdown(login_style(), unsafe_allow_html=True)
            scene_ok = True
        except Exception as e:
            print(f"[login] scene failed: {e!r}")
    if not scene_ok:
        st.markdown(_HIDE_SIDEBAR, unsafe_allow_html=True)

    left, mid, right = st.columns([1, 2, 1])
    with mid:
        if scene_ok:
            st.markdown(brand_header(APP_SUBTITLE, BRAND_WINE, BRAND_BLUE), unsafe_allow_html=True)
        else:
            st.markdown(_plain_header(), unsafe_allow_html=True)
        with st.form("login"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            go = st.form_submit_button("Sign in", type="primary")
        st.caption("Forgot your password? Ask an Admin to reset it for you.")
        st.caption("Powered by Nexxora Business Brain")

    if not go:
        return

    def fail(message: str, technical: str = ""):
        with mid:
            st.error(message)
            if technical and SHOW_TECHNICAL_ERRORS:
                st.code(technical, language="text")

    # Stage 0: create the client
    try:
        sb = get_client()
    except Exception as e:
        print(f"[login] get_client failed: {traceback.format_exc()}")
        fail(
            "The app could not connect to the database.",
            f"STAGE 0 (get_client): {describe_error(e)}\n"
            "Check SUPABASE_URL and SUPABASE_KEY in your secrets.",
        )
        return

    # Stage 1: authenticate
    try:
        res = sb.auth.sign_in_with_password(
            {"email": email.strip(), "password": password}
        )
        if not res or not res.user:
            fail("Sign in returned no user.", "STAGE 1 (auth): empty response")
            return
    except Exception as e:
        print(f"[login] auth failed: {traceback.format_exc()}")
        fail(
            "We couldn't sign you in. Check your email and password and try again.",
            f"STAGE 1 (auth): {describe_error(e)}",
        )
        return

    # Stage 2: load the profile (password was correct if we got here)
    profile, problem = _load_profile(sb, res.user.id)
    if profile is None:
        try:
            sb.auth.sign_out()
        except Exception:
            pass
        fail(
            "Your password was accepted, but we could not load your profile.",
            f"STAGE 2 (profile): {problem}",
        )
        return
    if problem and SHOW_TECHNICAL_ERRORS:
        with mid:
            st.warning(f"STAGE 2 warning: {problem}")

    # Stage 3: account must be active
    if not profile.get("is_active"):
        try:
            sb.auth.sign_out()
        except Exception:
            pass
        fail(
            "This account is not active. Please contact an Admin.",
            f"STAGE 3 (is_active): value was {profile.get('is_active')!r}",
        )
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
                    print(f"[change password] {describe_error(e)}")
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
        st.caption(f"{access_summary(p)} - {branch_name(p)}")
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
    except Exception as e:
        print(f"[audit_log] {describe_error(e)}")
