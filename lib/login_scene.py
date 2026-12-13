import base64
import random
from functools import lru_cache
from pathlib import Path

BASE_Y = 805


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
    c = "#3a2b30"
    p.append(f'<rect x="{x}" y="{y - 22}" width="14" height="16" fill="{c}"/>')
    p.append(f'<polygon points="{x - 1},{y - 22} {x + 15},{y - 22} {x + 7},{y - 30}" fill="{c}"/>')
    p.append(f'<rect x="{x + 2}" y="{y - 6}" width="2" height="6" fill="{c}"/>')
    p.append(f'<rect x="{x + 10}" y="{y - 6}" width="2" height="6" fill="{c}"/>')


def _tower(p, rnd, cx, tiers, base, fill, chance, spire=0, tank=False, garden=False):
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
    _tower(p, rnd, 560, [(40, 250)], base, fill, 0.30)
    _tower(p, rnd, 1005, [(30, 300)], base, fill, 0.30, spire=20)
    cx = 640
    _tower(p, rnd, cx, [(84, 170), (66, 56), (50, 40)], base, fill, 0.45)
    top = base - 266
    for i, (r, col) in enumerate([(24, "#9fb0cc"), (18, "#c9d6ea"), (12, "#e6eef9"), (7, "#ffffff")]):
        y = top - i * 14
        p.append(f'<path d="M{cx - r},{y} Q{cx},{y - r * 1.6:.0f} {cx + r},{y} Z" fill="{col}" opacity="0.92"/>')
    p.append(f'<rect x="{cx - 1.2}" y="{top - 95}" width="2.4" height="44" fill="#dfe8f6"/>')
    p.append(f'<circle class="qa-blink" cx="{cx}" cy="{top - 95}" r="2.5" fill="#ff4d4d"/>')
    p.append(f'<circle cx="{cx}" cy="{top - 28}" r="48" fill="#cfe0ff" opacity="0.07"/>')
    cx = 780
    _tower(p, rnd, cx, [(130, 150), (106, 60), (82, 50), (60, 44), (40, 28), (24, 26)],
           base, fill, 0.45, spire=75)
    p.append(f'<rect x="{cx - 20}" y="{base - 332}" width="40" height="28" fill="#ff9d6a" opacity="0.45"/>')
    p.append(f'<rect x="{cx - 12}" y="{base - 358}" width="24" height="26" fill="#ff9d6a" opacity="0.45"/>')
    cx = 930
    t = base - 400
    p.append(f'<polygon points="{cx - 36},{base} {cx + 36},{base} {cx + 26},{t} {cx - 26},{t}" fill="#1f2f63"/>')
    p.append(f'<polygon points="{cx + 4},{base} {cx + 36},{base} {cx + 26},{t} {cx + 4},{t}" fill="#2c4182" opacity="0.85"/>')
    p.append(f'<polygon points="{cx - 26},{t} {cx + 26},{t} {cx},{t - 24}" fill="#2c4182"/>')
    p.append(f'<rect x="{cx - 1.5}" y="{t - 134}" width="3" height="110" fill="#c9d6ea"/>')
    p.append(f'<circle class="qa-blink" cx="{cx}" cy="{t - 134}" r="3" fill="#ff4d4d"/>')
    _windows(p, rnd, cx - 26, t, 52, base, 0.18)


def _bridge(p):
    c = "#0f1a3a"
    t1, t2, top, deck = 1260, 1600, 565, 790
    p.append(f'<rect x="1040" y="{deck}" width="840" height="6" fill="{c}"/>')
    for tx in (t1, t2):
        p.append(f'<rect x="{tx - 16}" y="{top}" width="32" height="{deck - top + 18}" fill="{c}"/>')
        p.append(f'<rect x="{tx - 20}" y="{top - 6}" width="40" height="8" fill="{c}"/>')
        p.append(f'<path d="M{tx - 11},{deck - 4} v-60 q11,-26 22,0 v60 z" fill="#25345f" opacity="0.6"/>')
        p.append(f'<path d="M{tx - 11},{deck - 110} v-50 q11,-26 22,0 v50 z" fill="#25345f" opacity="0.6"/>')
    p.append(f'<path d="M{t1},{top} Q{(t1 + t2) // 2},900 {t2},{top}" fill="none" stroke="{c}" stroke-width="3"/>')
    p.append(f'<path d="M{t1},{top} L1040,{deck}" fill="none" stroke="{c}" stroke-width="2.5"/>')
    p.append(f'<path d="M{t2},{top} L1880,{deck}" fill="none" stroke="{c}" stroke-width="2.5"/>')
    for x in range(t1 + 14, t2 - 8, 16):
        tt = (x - t1) / (t2 - t1)
        y = (1 - tt) ** 2 * top + 2 * tt * (1 - tt) * 900 + tt * tt * top
        p.append(f'<line x1="{x}" y1="{y:.0f}" x2="{x}" y2="{deck}" stroke="{c}" stroke-width="1" opacity="0.8"/>')
    for i in range(10):
        p.append(f'<line x1="{t1}" y1="{top + 10}" x2="{t1 - 24 - i * 18}" y2="{deck}" stroke="{c}" stroke-width="1" opacity="0.55"/>')
        p.append(f'<line x1="{t2}" y1="{top + 10}" x2="{t2 + 24 + i * 18}" y2="{deck}" stroke="{c}" stroke-width="1" opacity="0.55"/>')
    for x in range(1060, 1880, 34):
        p.append(f'<circle cx="{x}" cy="{deck - 2}" r="1.8" fill="#ffd98a" opacity="0.85"/>')


def _city_svg() -> str:
    rnd = random.Random(1812)
    p = [
        "<defs>"
        '<radialGradient id="qa-glow" cx="0.5" cy="1" r="0.6">'
        '<stop offset="0" stop-color="#ffb870" stop-opacity="0.75"/>'
        '<stop offset="1" stop-color="#ffb870" stop-opacity="0"/></radialGradient>'
        '<linearGradient id="qa-water" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#1b2a5a"/><stop offset="1" stop-color="#060c1e"/></linearGradient>'
        "</defs>"
    ]
    p.append('<ellipse cx="800" cy="790" rx="950" ry="430" fill="url(#qa-glow)"/>')
    for _ in range(45):
        p.append(
            f'<circle class="qa-tw" cx="{rnd.randint(0, 1600)}" cy="{rnd.randint(20, 420)}" '
            f'r="{rnd.uniform(0.8, 1.6):.1f}" fill="#ffffff" style="animation-delay:-{rnd.uniform(0, 8):.1f}s"/>'
        )
    for _ in range(8):
        cy = rnd.randint(70, 400)
        dur = rnd.randint(70, 130)
        op = rnd.uniform(0.10, 0.20)
        p.append(
            f'<g class="qa-cloud" style="animation-duration:{dur}s;animation-delay:-{rnd.uniform(0, dur):.1f}s" '
            f'fill="#ffffff" opacity="{op:.2f}">'
            f'<ellipse cx="0" cy="{cy}" rx="110" ry="22"/>'
            f'<ellipse cx="60" cy="{cy - 16}" rx="70" ry="20"/>'
            f'<ellipse cx="-60" cy="{cy - 9}" rx="56" ry="15"/></g>'
        )
    p.append('<g class="qa-pan">')
    p.append('<g opacity="0.75">')
    _filler(p, rnd, BASE_Y, -300, 1900, 120, 300, 50, 100, (2, 14), "#3a4b82", 0.04)
    p.append("</g>")
    _filler(p, rnd, BASE_Y, -300, 1900, 150, 340, 60, 110, (0, 10), "#1b2850", 0.30,
            center_cap=210, garden_p=0.15, tank_p=0.25)
    _landmarks(p, rnd)
    _filler(p, rnd, BASE_Y, -300, 1040, 80, 210, 56, 100, (6, 22), "#0a1330", 0.38,
            garden_p=0.35, tank_p=0.35)
    _filler(p, rnd, BASE_Y, 1850, 1950, 80, 210, 56, 100, (6, 22), "#0a1330", 0.38,
            garden_p=0.35, tank_p=0.35)
    p.append(f'<rect x="-400" y="{BASE_Y}" width="2400" height="320" fill="url(#qa-water)"/>')
    for _ in range(70):
        col = "#ffd98a" if rnd.random() < 0.6 else "#9bb8ff"
        p.append(
            f'<rect class="qa-shim" x="{rnd.randint(-200, 1800)}" y="{rnd.randint(812, 895)}" '
            f'width="{rnd.randint(20, 90)}" height="1.6" fill="{col}" opacity="0.3" '
            f'style="animation-delay:-{rnd.uniform(0, 6):.1f}s"/>'
        )
    for _ in range(4):
        by = rnd.randint(BASE_Y + 40, BASE_Y + 85)
        dur = rnd.randint(55, 95)
        p.append(
            f'<g class="qa-boat" style="animation-duration:{dur}s;animation-delay:-{rnd.uniform(0, dur):.1f}s">'
            f'<rect x="0" y="{by}" width="46" height="7" fill="#0a1330"/>'
            f'<rect x="12" y="{by - 9}" width="20" height="9" fill="#14204a"/>'
            f'<circle cx="4" cy="{by - 2}" r="2.4" fill="#ff5c5c"/>'
            f'<circle cx="42" cy="{by - 2}" r="2.4" fill="#5cff9a"/>'
            f'<circle cx="22" cy="{by - 11}" r="2.4" fill="#ffd98a"/></g>'
        )
    p.append('<g class="qa-sway">')
    for x in range(-300, 1950, 24):
        if 1040 < x < 1850:
            continue
        r = rnd.randint(13, 21)
        y = BASE_Y - 2 + rnd.randint(-6, 4)
        p.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#143824"/>')
        p.append(f'<circle cx="{x + 7}" cy="{y - 5}" r="{int(r * 0.65)}" fill="#1f5a3a"/>')
    p.append("</g>")
    _bridge(p)
    for i in range(6):
        d = i * 14 / 6
        p.append(
            f'<g class="qa-car" style="animation-delay:-{d:.1f}s">'
            '<circle cx="1060" cy="785" r="2.2" fill="#fff6d0"/>'
            '<circle cx="1067" cy="785" r="2.2" fill="#fff6d0"/></g>'
        )
        d2 = i * 16 / 6 + 1.3
        p.append(
            f'<g class="qa-carr" style="animation-delay:-{d2:.1f}s">'
            '<circle cx="1880" cy="781" r="2.2" fill="#ff5c5c"/>'
            '<circle cx="1873" cy="781" r="2.2" fill="#ff5c5c"/></g>'
        )
    p.append("</g>")
    return (
        '<svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice" '
        'xmlns="http://www.w3.org/2000/svg" width="100%" height="100%" style="overflow:visible">'
        + "".join(p)
        + "</svg>"
    )


@lru_cache(maxsize=1)
def _photo_html() -> str:
    """If assets/login_city.jpg (or .png / .webp) exists, use it as a real photo background."""
    folder = Path(__file__).resolve().parent.parent / "assets"
    for name, mime in (
        ("login_city.jpg", "image/jpeg"),
        ("login_city.jpeg", "image/jpeg"),
        ("login_city.png", "image/png"),
        ("login_city.webp", "image/webp"),
    ):
        f = folder / name
        if f.is_file():
            try:
                data = base64.b64encode(f.read_bytes()).decode()
            except Exception:
                continue
            return (
                f'<div class="qa-photo" style="background-image:url(data:{mime};base64,{data})"></div>'
                '<div class="qa-shade"></div>'
            )
    return ""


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
  background: linear-gradient(180deg, #070f26 0%, #16255a 35%, #5a4a7e 62%, #d4785f 82%, #f4b068 100%); }
.qa-scene svg { display: block; }
.qa-pan { animation: qa-pan 45s ease-in-out infinite alternate; }
.qa-cloud { animation: qa-cloud 100s linear infinite; }
.qa-boat { animation: qa-boat 70s linear infinite; }
.qa-car { animation: qa-car 14s linear infinite; }
.qa-carr { animation: qa-carr 16s linear infinite; }
.qa-sway { animation: qa-sway 4s ease-in-out infinite alternate; }
.qa-tw { animation: qa-twinkle 6s ease-in-out infinite; }
.qa-blink { animation: qa-blink 2.4s steps(1) infinite; }
.qa-shim { animation: qa-shim 5s ease-in-out infinite alternate; }
.qa-photo { position: absolute; inset: -5%; background-size: cover; background-position: center;
  animation: qa-ken 50s ease-in-out infinite alternate; }
.qa-shade { position: absolute; inset: 0; background: linear-gradient(180deg, rgba(5,10,25,0.35), rgba(5,10,25,0.60)); }
@keyframes qa-pan { from { transform: translateX(260px); } to { transform: translateX(-260px); } }
@keyframes qa-cloud { from { transform: translateX(-500px); } to { transform: translateX(2100px); } }
@keyframes qa-boat { from { transform: translateX(-300px); } to { transform: translateX(1900px); } }
@keyframes qa-car { from { transform: translateX(0); } to { transform: translateX(820px); } }
@keyframes qa-carr { from { transform: translateX(0); } to { transform: translateX(-820px); } }
@keyframes qa-sway { from { transform: translateX(-6px); } to { transform: translateX(6px); } }
@keyframes qa-twinkle { 0%, 100% { opacity: 0.15; } 50% { opacity: 0.95; } }
@keyframes qa-blink { 0%, 55% { opacity: 1; } 56%, 100% { opacity: 0.15; } }
@keyframes qa-shim { from { transform: translateX(-12px); opacity: 0.1; } to { transform: translateX(12px); opacity: 0.45; } }
@keyframes qa-ken { from { transform: scale(1) translate(0, 0); } to { transform: scale(1.12) translate(-1.5%, -1%); } }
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


def login_style() -> str:
    """CSS plus the animated background. Put this in st.markdown(..., unsafe_allow_html=True)."""
    css = " ".join(line.strip() for line in _LOGIN_CSS.splitlines() if line.strip())
    return css + '<div class="qa-scene">' + (_photo_html() or _city_svg()) + "</div>"


def brand_header(subtitle: str, wine: str, blue: str) -> str:
    return (
        '<div class="qa-brand"><h1>'
        f'<span style="color:{wine}">Quick</span>'
        f'<span style="color:{blue}">Allocation</span>'
        f"</h1><p>{subtitle}</p></div>"
    )
