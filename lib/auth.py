import base64
import random
import traceback
from functools import lru_cache
from pathlib import Path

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
# LOGIN PAGE LOOK: no sidebar, New York style city at dusk, brand title
# =====================================================================
BASE_Y = 805  # waterline / street level in the 1600 x 900 scene


def _windows(p, rnd, x, top, w, bottom, chance):
    for wy in range(int(top) + 12, int(bottom) - 8, 15):
        for wx in range(int(x) + 7, int(x + w) - 9, 13):
            if rnd.random() < chance:
                tw = (
                    f' class="qa-tw" style="animation-delay:-{rnd.uniform(0, 8):.1f}s"'
                    if rnd.random() < 0.25
                    else ""
                )
                p.append(f'<rect x="{wx}" y="{wy}" width="5" height="7" fill="#ffd98a" opacity="0.6"{tw}/>')


def _tank(p, x, y):
    """Classic New York rooftop water tank."""
    c = "#3a2b30"
    p.append(f'<rect x="{x}" y="{y - 22}" width="14" height="16" fill="{c}"/>')
    p.append(f'<polygon points="{x - 1},{y - 22} {x + 15},{y - 22} {x + 7},{y - 30}" fill="{c}"/>')
    p.append(f'<rect x="{x + 2}" y="{y - 6}" width="2" height="6" fill="{c}"/>')
    p.append(f'<rect x="{x + 10}" y="{y - 6}" width="2" height="6" fill="{c}"/>')


def _tower(p, rnd, cx, tiers, base, fill, chance, spire=0, tank=False, garden=False):
    """Stacked setback tower. tiers = [(width, height), ...] from the bottom up."""
    cum = 0
    for w, h in tiers:
        x = cx - w / 2
        top = base - cum - h
        p.append(f'<rect x="{x:.0f}" y="{top:.0f}" width="{w}" height="{h + 1}" fill="{fill}"/>')
        _windows(p, rnd, x, top, w, base - cum, chance)
        cum += h
    top = base - cum
    w = tiers[-1][0]
    if spire:
        p.append(f'<rect x="{cx - 1.5}" y="{top - spire}" width="3" height="{spire}" fill="{fill}"/>')
        p.append(f'<circle class="qa-blink" cx="{cx}" cy="{top - spire}" r="2.5" fill="#ff4d4d"/>')
    if tank:
        _tank(p, int(cx) - 7 + rnd.randint(-int(w // 4), int(w // 4)), top)
    if garden:
        for sx in range(int(cx - w / 2) + 6, int(cx + w / 2) - 4, 14):
            p.append(f'<circle cx="{sx}" cy="{top - 3}" r="{rnd.randint(6, 9)}" fill="#2f7d4f"/>')


def _filler(p, rnd, base, x0, x1, hmin, hmax, wmin, wmax, gap, fill, chance,
            center_cap=None, garden_p=0.0, tank_p=0.0):
    x = x0
    while x < x1:
        w = rnd.randint(wmin, wmax)
        h = rnd.randint(hmin, hmax)
        if center_cap and 520 < x < 1060:
            h = min(h, center_cap)
        tiers = [(w, h)]
        if h > 180 and rnd.random() < 0.5:
            h1 = int(h * 0.6)
            tiers = [(w, h1), (int(w * 0.7), h - h1)]
        spire = rnd.randint(15, 35) if h > 260 and rnd.random() < 0.3 else 0
        _tower(p, rnd, x + w / 2, tiers, base, fill, chance, spire=spire,
               tank=rnd.random() < tank_p, garden=rnd.random() < garden_p)
        x += w + rnd.randint(gap[0], gap[1])


def _landmarks(p, rnd):
    base = BASE_Y
    fill = "#16224a"

    # Slim "pencil" towers
    _tower(p, rnd, 560, [(40, 250)], base, fill, 0.30)
    _tower(p, rnd, 1005, [(30, 300)], base, fill, 0.30, spire=20)

    # Chrysler style tower with a silver crown
    cx = 640
    _tower(p, rnd, cx, [(84, 170), (66, 56), (50, 40)], base, fill, 0.45)
    top = base - 266
    for i, (r, col) in enumerate([(24, "#9fb0cc"), (18, "#c9d6ea"), (12, "#e6eef9"), (7, "#ffffff")]):
        y = top - i * 14
        p.append(f'<path d="M{cx - r},{y} Q{cx},{y - r * 1.6:.0f} {cx + r},{y} Z" fill="{col}" opacity="0.92"/>')
    p.append(f'<rect x="{cx - 1.2}" y="{top - 95}" width="2.4" height="44" fill="#dfe8f6"/>')
    p.append(f'<circle class="qa-blink" cx="{cx}" cy="{top - 95}" r="2.5" fill="#ff4d4d"/>')
    p.append(f'<circle cx="{cx}" cy="{top - 28}" r="48" fill="#cfe0ff" opacity="0.07"/>')

    # Empire State style stepped tower with a lit crown
    cx = 780
    _tower(p, rnd, cx, [(130, 150), (106, 60), (82, 50), (60, 44), (40, 28), (24, 26)],
           base, fill, 0.45, spire=75)
    p.append(f'<rect x="{cx - 20}" y="{base - 332}" width="40" height="28" fill="#ff9d6a" opacity="0.45"/>')
    p.append(f'<rect x="{cx - 12}" y="{base - 358}" width="24" height="26" fill