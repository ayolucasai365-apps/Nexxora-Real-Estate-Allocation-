import random
import traceback

import streamlit as st

from lib.db import get_client
from lib.ui import apply_theme, hero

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


# =====================================================================
# LOGIN PAGE LOOK: no sidebar, animated skyline with gardens, brand title
# =====================================================================
def _skyline_tile(rnd, tile_id, base_y, h_min, h_max, fill, window_chance):
    """One 1600-wide strip of towers with garden terraces. Drawn once, reused twice."""
    p = [f'<g id="{tile_id}">']
    x = 8
    while x < 1500:
        w = min(rnd.randint(70, 130), 1592 - x)
        if w < 50:
            break
        h = rnd.randint(h_min, h_max)
        y = base_y - h
        p.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>')
        # windows
        for wy in range(y + 14, base_y - 10, 18):
            for wx in range(x + 8, x + w - 10, 16):
                if rnd.random() < window_chance:
                    twinkle = ' class="qa-tw" style="animation-delay:-%.1fs"' % rnd.uniform(0, 8) if rnd.random() < 0.3 else ""
                    p.append(f'<rect x="{wx}" y="{wy}" width="6" height="8" fill="#ffd98a" opacity="0.55"{twinkle}/>')
        # garden terraces down the tower
        ty = y + rnd.randint(30, 50)
        while ty < base_y - 30:
            p.append(f'<rect x="{x - 5}" y="{ty}" width="{w + 10}" height="5" fill="#2f7d4f"/>')
            for sx in range(x - 2, x + w + 2, 13):
                p.append(f'<circle cx="{sx + 5}" cy="{ty - 1}" r="{rnd.randint(4, 6)}" fill="#3f9a62"/>')
            ty += rnd.randint(55, 80)
        # rooftop garden
        for sx in range(x + 8, x + w - 6, 17):
            p.append(f'<circle cx="{sx}" cy="{y - 3}" r="{rnd.randint(7, 10)}" fill="#3a8f5c"/>')
        x += w + rnd.randint(8, 28)
    p.append("</g>")
    return "".join(p)


def _cloud_tile(rnd):
    p = ['<g id="qa-clouds" fill="#ffffff" opacity="0.14">']
    for cx in range(120, 1600, 420):
        cy = rnd.randint(110, 330)
        p.append(f'<ellipse cx="{cx}" cy="{cy}" rx="90" ry="20"/>')
        p.append(f'<ellipse cx="{cx + 50}" cy="{cy - 14}" rx="60" ry="18"/>')
        p.append(f'<ellipse cx="{cx - 50}" cy="{cy - 8}" rx="50" ry="14"/>')
    p.append("</g>")
    return "".join(p)


def _foreground_trees(rnd):
    p = ['<g class="qa-sway">']
    for x in range(-20, 1640, 34):
        r = rnd.randint(22, 34)
        y = rnd.randint(868, 892)
        p.append(f'<rect x="{x - 2}" y="{y}" width="4" height="40" fill="#1c3b2b"/>')
        p.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#1f5a3a"/>')
        p.append(f'<circle cx="{x + 12}" cy="{y + 8}" r="{int(r * 0.7)}" fill="#2a6f48"/>')
    p.append("</g>")
    return "".join(p)


def _login_scene() -> str:
    rnd = random.Random(2026)
    svg = (
        '<svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice" '
        'xmlns="http://www.w3.org/2000/svg" width="100%" height="100%">'
        "<defs>"
        + _cloud_tile(rnd)
        + _skyline_tile(rnd, "qa-far", 900, 250, 480, "#17406a", 0.10)
        + _skyline_tile(rnd, "qa-near", 900, 160, 380, "#0c2a4a", 0.14)
        + "</defs>"
        '<circle cx="1180" cy="560" r="150" fill="#ffd9a0" opacity="0.18"/>'
        '<g class="qa-clouds"><use href="#qa-clouds"/><use href="#qa-clouds" x="1600"/></g>'
        '<g class="qa-far" opacity="0.7"><use href="#qa-far"/><use href="#qa-far" x="1600"/></g>'
        '<g class="qa-near"><use href="#qa-near"/><use href="#qa-near" x="1600"/></g>'
        + _foreground_trees(rnd)
        + "</svg>"
    )
    return f'<div class="qa-scene">{svg}</div>'


_LOGIN_CSS = """
<style>
[data-testid="stSidebar"],
[data-testid="stSidebarNav"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"],
[data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapseButton"] { display: none !important; }
.stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] { background: transparent !important; }
[data-testid="stMain"] { position: relative; z-index: 0; background: transparent !important; }
.qa-scene { position: fixed; inset: 0; z-index: -1; pointer-events: none; overflow: hidden;
  background: linear-gradient(180deg, #0b1d3f 0%, #1c4f7a 50%, #6fa8a0 80%, #e8b27a 100%); }
.qa-scene svg { display: block; }
.qa-far { animation: qa-drift 160s linear infinite; }
.qa-near { animation: qa-drift 90s linear infinite; }
.qa-clouds { animation: qa-drift 260s linear infinite; }
.qa-sway { animation: qa-sway 7s ease-in-out infinite alternate; }
.qa-tw { animation: qa-twinkle 6s ease-in-out infinite; }
@keyframes qa-drift { from { transform: translateX(0); } to { transform: translateX(-1600px); } }
@keyframes qa-sway { from { transform: translateX(-3px); } to { transform: translateX(3px); } }
@keyframes qa-twinkle { 0%, 100% { opacity: 0.15; } 50% { opacity: 0.95; } }
@media (prefers-reduced-motion: reduce) { .qa-far, .qa-near, .qa-clouds, .qa-sway, .qa-tw { animation: none; } }
.qa-brand { background: rgba(255,255,255,0.93); border-radius: 22px; padding: 26px 28px; margin-bottom: 16px;
  box-shadow: 0 10px 30px rgba(0,0,0,0.30); text-align: center; }
.qa-brand h1 { margin: 0; padding: 0; font-weight: 800; letter-spacing: -0.5px; line-height: 1.1;
  font-size: clamp(1.9rem, 8vw, 2.8rem); }
.qa-brand p { margin: 10px 0 0 0; color: #334155; font-size: 0.98rem; }
[data-testid="stForm"] { background: rgba(12,24,48,0.80); backdrop-filter: blur(10px);
  border: 1px solid rgba(255,255,255,0.15); border-radius: 18px; }
[data-testid="stCaptionContainer"] { color: #f1f5f9 !important; text-shadow: 0 1px 3px rgba(0,0,0,0.6); }
</style>
"""


def _login_style() -> str:
    css = " ".join(line.strip() for line in _LOGIN_CSS.splitlines() if line.strip())
    return css + _login_scene()


def _brand_header() -> str:
    return (
        '<div class="qa-brand"><h1>'
        f'<span style="color:{BRAND_WINE}">Quick</span>'
        f'<span style="color:{BRAND_BLUE}">Allocation</span>'
        f"</h1><p>{APP_SUBTITLE}</p></div>"
    )


def login_form():
    apply_theme()
    st.markdown(_login_style(), unsafe_allow_html=True)
    left, mid, right = st.columns([1, 2, 1])
    with mid:
        st.markdown(_brand_header(), unsafe_allow_html=True)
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