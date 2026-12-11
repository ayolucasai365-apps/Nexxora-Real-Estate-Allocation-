"""Coloured folder cards used by Land and Allocation."""
import html
import re

import streamlit as st


def safe_color(value, default="#0FB5A8") -> str:
    return value if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else default


def _rgba(hex_color: str, alpha: float) -> str:
    h = safe_color(hex_color).lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def folder_card(title: str, color: str, lines, subtitle: str = ""):
    """A coloured folder tile. lines: list of (label, value) pairs."""
    color = safe_color(color)
    body = "".join(
        f'<div style="font-size:.9rem;margin-top:3px;"><span style="opacity:.7;">{html.escape(str(a))}</span> '
        f'<b>{html.escape(str(b))}</b></div>'
        for a, b in lines
    )
    sub = f'<div style="font-size:.8rem;opacity:.7;margin-top:2px;">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f'<div style="background:{_rgba(color, 0.12)};border-left:9px solid {color};border-radius:14px;'
        f'padding:14px 16px;margin-bottom:6px;">'
        f'<div style="font-weight:700;font-size:1.2rem;">📁 {html.escape(title)}</div>{sub}{body}</div>',
        unsafe_allow_html=True,
    )


def state_bar(name: str, color: str):
    """A thin coloured heading bar for a state."""
    color = safe_color(color)
    st.markdown(
        f'<div style="border-left:9px solid {color};background:{_rgba(color, 0.12)};border-radius:10px;'
        f'padding:8px 14px;font-weight:700;font-size:1.3rem;margin:4px 0 10px;">📁 {html.escape(name)}</div>',
        unsafe_allow_html=True,
    )
