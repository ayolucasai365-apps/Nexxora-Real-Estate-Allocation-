"""Look and feel for the whole app: theme CSS, banner, stat cards, badges, money format."""
import html

import streamlit as st

_CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
.stApp { font-family: 'Inter', sans-serif; }
h1, h2, h3 { font-weight: 700; }
.block-container { padding-top: 1.4rem; max-width: 1100px; }
footer { visibility: hidden; }
[data-testid="stSidebar"] { border-right: 1px solid rgba(128,128,128,.3); }
[data-testid="stExpander"] { background: transparent; border: 1px solid rgba(128,128,128,.35); border-radius: 12px; }
[data-testid="stDataFrame"] { border: 1px solid rgba(128,128,128,.35); border-radius: 12px; overflow: hidden; }
.stButton > button, [data-testid="stFormSubmitButton"] > button { border-radius: 10px; font-weight: 600; }
[data-testid="stForm"] { background: transparent; border: 1px solid rgba(128,128,128,.35); border-radius: 14px; }

.hero { background: linear-gradient(135deg, #0A2559 0%, #123A7A 100%); border-radius: 16px; padding: 22px 24px; color: #FFFFFF; margin-bottom: 6px; }
.hero-title { font-size: 1.7rem; font-weight: 700; line-height: 1.2; }
.hero-sub { color: #9FE6DE; font-size: .9rem; margin-top: 6px; }

.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 14px 0 18px; }
.stat { background: #FFFFFF; border: 1px solid #D5DFEE; border-top: 3px solid #0FB5A8; border-radius: 14px; padding: 14px 16px; }
.stat.warn { border-top-color: #F59E0B; }
.stat.alert { border-top-color: #DC2626; }
.stat-label { font-size: .72rem; text-transform: uppercase; letter-spacing: .07em; color: #5B6B8C; }
.stat-value { font-size: 1.7rem; font-weight: 700; color: #0A2559; line-height: 1.25; }
.stat-hint { font-size: .75rem; color: #5B6B8C; }

.badge { display: inline-block; font-size: .72rem; font-weight: 600; padding: 2px 10px; border-radius: 999px; }
.badge.ok { background: #D7F5E4; color: #0B6B3A; }
.badge.pending { background: #FEF0CC; color: #8A5A00; }
.badge.neutral { background: #E5ECF8; color: #0A2559; }

@media (max-width: 640px) { .hero-title { font-size: 1.35rem; } }
</style>"""


def apply_theme():
    st.markdown(_CSS, unsafe_allow_html=True)


def hero(title: str, subtitle: str = ""):
    st.markdown(
        f'<div class="hero"><div class="hero-title">{html.escape(title)}</div>'
        f'<div class="hero-sub">{html.escape(subtitle)}</div></div>',
        unsafe_allow_html=True,
    )


def stat_cards(items):
    """items: list of (label, value, hint) or (label, value, hint, tone) where tone is 'warn' or 'alert'"""
    cells = ""
    for it in items:
        label, value, hint = it[0], it[1], it[2]
        tone = it[3] if len(it) > 3 else ""
        cells += (
            f'<div class="stat {html.escape(tone)}"><div class="stat-label">{html.escape(str(label))}</div>'
            f'<div class="stat-value">{html.escape(str(value))}</div>'
            f'<div class="stat-hint">{html.escape(str(hint))}</div></div>'
        )
    st.markdown(f'<div class="stats">{cells}</div>', unsafe_allow_html=True)


def naira(x) -> str:
    try:
        v = float(x or 0)
    except (TypeError, ValueError):
        v = 0.0
    return f"₦{v:,.0f}" if v == int(v) else f"₦{v:,.2f}"
