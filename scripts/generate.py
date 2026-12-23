#!/usr/bin/env python3
"""Regenerate README.md and assets/*.svg from config.json and the GitHub GraphQL API.

Standard library only. If the API is unavailable, the last good data in data/stats.json is kept.
"""
import argparse, base64, datetime as dt, json, math, os, random, re, urllib.request
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Apple HIG-inspired neutral palette with blue for links, data and key highlights.
# #5E5CE6 and #64D2FF appear only as faint glows and in the hero gradient.
DARK = {
    "name": "dark",
    "card": "#1C1C1E",
    "raised": "#2C2C2E",
    "text": "#F5F5F7",
    "secondary": "#A1A1A6",
    "accent": "#0A84FF",
    "border": "#38383A",
    "grid": "#3A3A3C",
    "muted_fill": "#48484A",
    "shadow": "#000000",
    "shadow_op": "0.35",
    "glass_bg": "#2C2C2E",
    "glass_op": "0.72",
    "edge_top": "#FFFFFF",
    "edge_op": "0.24",
    "inner_op": "0.08",
    "glow1": "#5E5CE6",
    "glow2": "#64D2FF",
    "glow_op": "0.14",
}

LIGHT = {
    "name": "light",
    "card": "#FFFFFF",
    "raised": "#F5F5F7",
    "text": "#1D1D1F",
    "secondary": "#6E6E73",
    "accent": "#0071E3",
    "border": "#D2D2D7",
    "grid": "#D1D1D6",
    "muted_fill": "#AEAEB2",
    "shadow": "#1D1D1F",
    "shadow_op": "0.08",
    "glass_bg": "#FFFFFF",
    "glass_op": "0.78",
    "edge_top": "#FFFFFF",
    "edge_op": "0.90",
    "inner_op": "0.45",
    "glow1": "#5E5CE6",
    "glow2": "#64D2FF",
    "glow_op": "0.10",
}

EASE = "cubic-bezier(0.22,1,0.36,1)"
SERIF = "'Times New Roman',Tinos,serif"
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif"

# ---------- helpers ----------
W_ = {**dict.fromkeys("ijlt.,:;·' ", 265), **dict.fromkeys("fr-()I!", 335), **dict.fromkeys("sJ", 390),
      **dict.fromkeys("acez?", 444), **dict.fromkeys("FPS", 556), **dict.fromkeys("ELTZ", 611),
      **dict.fromkeys("BCR", 667), **dict.fromkeys("ADGHKNOQUVXYw", 722), **dict.fromkeys("m&", 790),
      "M": 889, "W": 944, "+": 564}

def tw(s, size, bold=False):
    # 10% safety margin so wrapped text never clips or touches an edge
    return sum(W_.get(c, 540) for c in s) * size / 1000 * (1.16 if bold else 1.10)

def wrap(s, size, width, bold=False):
    lines = [""]
    for word in s.split():
        cand = (lines[-1] + " " + word).strip()
        if tw(cand, size, bold) <= width or not lines[-1]:
            lines[-1] = cand
        else:
            lines.append(word)
    return lines

def text(x, y, s, size=18, fill=DARK["text"], weight=400, italic=False, anchor="start", serif=False, extra=""):
    a = f' font-weight="{weight}"' if weight != 400 else ""
    a += ' font-style="italic"' if italic else ""
    a += f' text-anchor="{anchor}"' if anchor != "start" else ""
    a += ' class="serif"' if serif and "class=" not in extra else ""
    if serif and "class=" in extra:
        extra = extra.replace('class="', 'class="serif ')
    return f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{fill}"{a}{extra}>{escape(s)}</text>'

BASE_CSS = f"""text{{font-family:{SANS}}}
.serif{{font-family:{SERIF}}}
.r{{animation:rise .6s {EASE} backwards}}
.run{{animation:run 7s linear infinite}}
@keyframes run{{to{{stroke-dashoffset:-100}}}}
@keyframes rise{{from{{opacity:0;transform:translateY(12px)}}}}
@keyframes fade{{from{{opacity:0}}}}
@keyframes draw{{from{{stroke-dashoffset:1}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}"""

def svg(w, h, body, label, th, css=""):
    defs = (f'<defs>'
            f'<radialGradient id="g1"><stop stop-color="{th["glow1"]}" stop-opacity="{th["glow_op"]}"/><stop offset="1" stop-color="{th["glow1"]}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="g2"><stop stop-color="{th["glow2"]}" stop-opacity="{th["glow_op"]}"/><stop offset="1" stop-color="{th["glow2"]}" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="herograd" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{th["glow1"]}" stop-opacity="0.14"/>'
            f'<stop offset="0.5" stop-color="{th["accent"]}" stop-opacity="0.06"/>'
            f'<stop offset="1" stop-color="{th["glow2"]}" stop-opacity="0.14"/></linearGradient>'
            f'<linearGradient id="runlight" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="#64D2FF"/>'
            f'<stop offset="0.5" stop-color="{th["accent"]}"/>'
            f'<stop offset="1" stop-color="#5E5CE6"/></linearGradient>'
            f'<filter id="shadow" x="-.08" y="-.08" width="1.16" height="1.24">'
            f'<feDropShadow dy="4" stdDeviation="6" flood-color="{th["shadow"]}" flood-opacity="{th["shadow_op"]}"/></filter>'
            f'</defs>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{escape(label)}">'
            f'<title>{escape(label)}</title><style>{BASE_CSS}{css}</style>{defs}{body}</svg>')

def card(x, y, w, h, th, key="0", under="", r=24, delay=0):
    """Liquid glass card with aesthetic liquid background, inner highlight, and dynamic outer running light."""
    x, y, w, h = x + 1, y + 1, w - 2, h - 2
    shape = f'x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"'
    rad = max(min(w, h) * 0.75, 72)
    inner_r = max(r - 1, 4)
    liquid = (f'<rect {shape} fill="url(#herograd)"/>'
              f'<circle cx="{x+w*0.14}" cy="{y+h*0.18}" r="{rad}" fill="url(#g1)"/>'
              f'<circle cx="{x+w*0.86}" cy="{y+h*0.84}" r="{rad}" fill="url(#g2)"/>')
    return (f'<rect {shape} fill="{th["card"]}" filter="url(#shadow)"/>'
            f'<clipPath id="c{key}"><rect {shape}/></clipPath>'
            f'<g clip-path="url(#c{key})">{liquid}{under}</g>'
            f'<rect {shape} fill="none" stroke="{th["border"]}" stroke-width="1"/>'
            f'<rect x="{x+1}" y="{y+1}" width="{w-2}" height="{h-2}" rx="{inner_r}" fill="none" stroke="{th["edge_top"]}" stroke-opacity="{th["inner_op"]}" stroke-width="1"/>'
            f'<path d="M{x+r} {y+1}H{x+w-r}" stroke="{th["edge_top"]}" stroke-opacity="{th["edge_op"]}" stroke-width="1.1" stroke-linecap="round"/>'
            f'<rect {shape} pathLength="100" fill="none" stroke="url(#runlight)" stroke-width="1.5" stroke-dasharray="18 82" stroke-linecap="round" class="run" style="animation-delay:-{delay*0.7:.1f}s"/>')

def glass_card(x, y, w, h, th, key="0", under="", r=24, delay=0):
    """Liquid Glass-inspired panel for buttons: translucent surface, liquid glow, bright top edge, and outer running light."""
    x, y, w, h = x + 1, y + 1, w - 2, h - 2
    shape = f'x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"'
    rad = max(min(w, h) * 0.85, 80)
    inner_r = max(r - 1, 4)
    return (f'<rect {shape} fill="{th["card"]}" filter="url(#shadow)"/>'
            f'<clipPath id="c{key}"><rect {shape}/></clipPath>'
            f'<g clip-path="url(#c{key})">'
            f'<rect {shape} fill="{th["glass_bg"]}" fill-opacity="{th["glass_op"]}"/>'
            f'<rect {shape} fill="url(#herograd)"/>'
            f'<circle cx="{x+w*0.15}" cy="{y+h*0.1}" r="{rad}" fill="url(#g1)"/>'
            f'<circle cx="{x+w*0.85}" cy="{y+h*0.9}" r="{rad}" fill="url(#g2)"/>'
            f'{under}</g>'
            f'<rect {shape} fill="none" stroke="{th["border"]}" stroke-width="1"/>'
            f'<rect x="{x+1}" y="{y+1}" width="{w-2}" height="{h-2}" rx="{inner_r}" fill="none" stroke="{th["edge_top"]}" stroke-opacity="{th["inner_op"]}" stroke-width="1"/>'
            f'<path d="M{x+r} {y+1}H{x+w-r}" stroke="{th["edge_top"]}" stroke-opacity="{th["edge_op"]}" stroke-width="1.2" stroke-linecap="round"/>'
            f'<rect {shape} pathLength="100" fill="none" stroke="url(#runlight)" stroke-width="1.5" stroke-dasharray="22 78" stroke-linecap="round" class="run" style="animation-delay:-{delay*0.7:.1f}s"/>')

def rise(inner, i):
    return f'<g class="r" style="animation-delay:{i*70}ms">{inner}</g>'

STACK_COLORS = {
    "Python": ("#4B8BBE", "#FFD43B"),
    "C": ("#5E5CE6", "#64D2FF"),
    "C++": ("#00599C", "#64D2FF"),
    "Java": ("#F89820", "#EA4335"),
    "JavaScript": ("#F7DF1E", "#FF9F0A"),
    "HTML": ("#E34F26", "#FF6B4A"),
    "Azure": ("#0078D4", "#64D2FF"),
    "Docker": ("#2496ED", "#64D2FF"),
    "Kubernetes": ("#326CE5", "#5E5CE6"),
    "Linux": ("#FF9F0A", "#FFD60A"),
    "NumPy": ("#4DABCF", "#5E5CE6"),
    "Pandas": ("#5E5CE6", "#BF5AF2"),
    "Flask": ("#64D2FF", "#A1A1A6"),
    "Node.js": ("#30D158", "#64D2FF"),
    "Tailwind": ("#38BDF8", "#64D2FF"),
    "MySQL": ("#00758F", "#FF9F0A"),
    "Git": ("#F05032", "#FF375F"),
    "GitHub": ("#8E8E93", "#64D2FF"),
    "Generative AI": ("#5E5CE6", "#64D2FF"),
    "Azure integrations": ("#0A84FF", "#64D2FF"),
    "Cybersecurity": ("#30D158", "#64D2FF"),
}

def glass_icon(name, x, y, box_size, th, idx, line_name=None):
    """Premium glassy liquid squircle badge with aesthetic gradient icon."""
    c1, c2 = STACK_COLORS.get(name, (th["accent"], "#5E5CE6"))
    gid = f"gi{idx}"
    bid = f"gb{idx}"
    pad = 9
    ico_size = box_size - pad * 2
    r = 13
    bg_op = "0.20" if th["name"] == "dark" else "0.14"
    rim_op = "0.35" if th["name"] == "dark" else "0.65"
    gloss_op = "0.26" if th["name"] == "dark" else "0.55"
    defs = (
        f'<defs>'
        f'<linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient>'
        f'<linearGradient id="{bid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity="{rim_op}"/><stop offset="1" stop-color="{c2}" stop-opacity="0.45"/></linearGradient>'
        f'</defs>'
    )
    badge = (
        f'<rect x="{x:g}" y="{y:g}" width="{box_size}" height="{box_size}" rx="{r}" fill="url(#{gid})" fill-opacity="{bg_op}"/>'
        f'<rect x="{x+0.5:g}" y="{y+0.5:g}" width="{box_size-1}" height="{box_size-1}" rx="{r-0.5}" fill="none" stroke="url(#{bid})" stroke-width="1"/>'
        f'<path d="M{x+r:g} {y+1.2:g}H{x+box_size-r:g}" stroke="#FFFFFF" stroke-opacity="{gloss_op}" stroke-width="1.1" stroke-linecap="round"/>'
    )
    ix, iy = x + pad, y + pad
    if line_name and line_name in LINE_ICONS:
        glyph = (f'<path transform="translate({ix:g} {iy:g}) scale({ico_size/24:g})" d="{LINE_ICONS[line_name]}" fill="none" '
                 f'stroke="url(#{gid})" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
    else:
        f = ROOT/"scripts"/"icons"/f"{name}.svg"
        if not f.exists():
            glyph = (f'<path transform="translate({ix:g} {iy:g}) scale({ico_size/24:g})" d="{LINE_ICONS["spark"]}" fill="none" '
                     f'stroke="url(#{gid})" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
        else:
            raw = f.read_text(encoding="utf-8")
            box = re.search(r'viewBox="([^"]+)"', raw).group(1)
            paths = "".join(f'<path d="{d}"/>' for d in re.findall(r'\sd="([^"]+)"', raw))
            glyph = f'<svg x="{ix:g}" y="{iy:g}" width="{ico_size}" height="{ico_size}" viewBox="{box}" fill="url(#{gid})">{paths}</svg>'
    return defs + badge + glyph

def icon(name, x, y, size, th, color=None):
    """Single-colour logo from scripts/icons, or a thin-line glyph from LINE_ICONS."""
    c = color or th["text"]
    if name in LINE_ICONS:
        return (f'<path transform="translate({x:g} {y:g}) scale({size/24:g})" d="{LINE_ICONS[name]}" fill="none" '
                f'stroke="{c}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>')
    f = ROOT/"scripts"/"icons"/f"{name}.svg"
    if not f.exists():
        return icon("spark", x, y, size, th, c)
    raw = f.read_text(encoding="utf-8")
    box = re.search(r'viewBox="([^"]+)"', raw).group(1)
    paths = "".join(f'<path d="{d}"/>' for d in re.findall(r'\sd="([^"]+)"', raw))
    return f'<svg x="{x:g}" y="{y:g}" width="{size}" height="{size}" viewBox="{box}" fill="{c}">{paths}</svg>'

LINE_ICONS = {
    "user": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21c0-4 3.6-6 8-6s8 2 8 6",
    "compass": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM15.5 8.5l-2 5-5 2 2-5z",
    "cycle": "M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5",
    "target": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 12h.01",
    "code": "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
    "cloud": "M7 18a5 5 0 1 1 1-9.9A6 6 0 0 1 19.5 10 4 4 0 0 1 18 18z",
    "spark": "M12 3l2 7 7 2-7 2-2 7-2-7-7-2 7-2z",
    "folder": "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
    "globe": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM3 12h18M12 3c6 6 6 12 0 18M12 3c-6 6-6 12 0 18",
    "file": "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h7",
    "link": "M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1",
    "mail": "M3 6h18v12H3zM3 7l9 7 9-7",
}

# ---------- sections ----------
def heading(title, W, th):
    return svg(W, 56, text(0, 42, title, 32, th["text"], weight=700, serif=True), title, th)

def hero(cfg, W, th):
    narrow = W < 600
    H = 264 if narrow else 440
    is_dark = th["name"] == "dark"
    sky_base = "#0B0E1A" if is_dark else "#E9EFF8"
    sky_top = "#181C3A" if is_dark else "#DCE6F7"
    far_bld = "#1C1F3B" if is_dark else "#C5D0E4"
    near_bld = "#090B12" if is_dark else "#9AA8C2"
    win_col = "#A5B8D8" if is_dark else "#FFFFFF"
    star_col = "#FFFFFF" if is_dark else "#5E5CE6"

    rng = random.Random(19)
    # Subtle twinkling starfield
    stars = ""
    for i in range(42 if narrow else 85):
        sx = rng.uniform(16, W - 16)
        sy = rng.uniform(14, H * 0.72)
        sr = rng.choice((0.9, 1.2, 1.6))
        op = rng.uniform(0.25, 0.85) if is_dark else rng.uniform(0.15, 0.45)
        cls = f' class="st" style="animation-delay:{(i % 9) * 0.7:.1f}s"' if i % 3 == 0 else ""
        stars += f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="{sr}" fill="{star_col}" fill-opacity="{op:.2f}"{cls}/>'

    # Two-layer city skyline along the bottom
    skyline_far = ""
    x = -8
    while x < W + 10:
        bw = rng.randint(24, 48) if narrow else rng.randint(34, 68)
        bh = rng.randint(40, 82) if narrow else rng.randint(60, 128)
        skyline_far += f'<rect x="{x}" y="{H - bh}" width="{bw}" height="{bh + 12}" rx="4" fill="{far_bld}"/>'
        x += bw + rng.randint(3, 12)

    skyline_near = ""
    windows = ""
    x = -4
    wi = 0
    while x < W + 10:
        bw = rng.randint(22, 42) if narrow else rng.randint(32, 62)
        bh = rng.randint(24, 54) if narrow else rng.randint(32, 86)
        by = H - bh
        skyline_near += f'<rect x="{x}" y="{by}" width="{bw}" height="{bh + 12}" rx="4" fill="{near_bld}"/>'
        for _ in range(rng.randint(0, 2)):
            if bw > 26 and bh > 30:
                wx = x + rng.randint(6, bw - 10)
                wy = by + rng.randint(8, bh - 12)
                wcls = f' class="wn" style="animation-delay:{(wi % 7) * 0.9:.1f}s"' if wi % 2 == 0 else ""
                windows += f'<rect x="{wx}" y="{wy}" width="4" height="5" rx="1" fill="{win_col}" fill-opacity="0.7"{wcls}/>'
                wi += 1
        x += bw + rng.randint(2, 10)

    # Aurora / horizon glows (#5E5CE6, #64D2FF, accent)
    aurora = (
        f'<rect width="{W}" height="{H}" fill="url(#hsky)"/>'
        f'<ellipse class="au" cx="{W*0.18:.0f}" cy="{H*0.28:.0f}" rx="{W*0.35:.0f}" ry="{H*0.42:.0f}" fill="#5E5CE6" fill-opacity="{"0.34" if is_dark else "0.16"}"/>'
        f'<ellipse class="au2" cx="{W*0.86:.0f}" cy="{H*0.24:.0f}" rx="{W*0.30:.0f}" ry="{H*0.38:.0f}" fill="#8B5CF6" fill-opacity="{"0.24" if is_dark else "0.12"}"/>'
        f'<ellipse class="au" cx="{W*0.52:.0f}" cy="{H*0.76:.0f}" rx="{W*0.44:.0f}" ry="{H*0.32:.0f}" fill="#64D2FF" fill-opacity="{"0.22" if is_dark else "0.18"}"/>'
    )

    # Centered Liquid Glass panel
    gw = 392 if narrow else 520
    gh = 156 if narrow else 216
    gx = (W - gw) / 2
    gy = 38 if narrow else 86
    gr = 24 if narrow else 28
    glass_fill = "#1C1C1E" if is_dark else "#FFFFFF"
    glass_op = "0.42" if is_dark else "0.68"
    glass_border = (
        f'<linearGradient id="gbedge" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="#FFFFFF" stop-opacity="{"0.48" if is_dark else "0.95"}"/>'
        f'<stop offset="0.55" stop-color="#FFFFFF" stop-opacity="{"0.12" if is_dark else "0.35"}"/>'
        f'<stop offset="1" stop-color="#64D2FF" stop-opacity="{"0.42" if is_dark else "0.35"}"/></linearGradient>'
    )
    glass_panel = (
        f'<g class="r">'
        f'<rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="{gr}" fill="{glass_fill}" fill-opacity="{glass_op}" stroke="url(#gbedge)" stroke-width="1.2"/>'
        f'<rect x="{gx+1}" y="{gy+1}" width="{gw-2}" height="{gh-2}" rx="{gr-1}" fill="none" stroke="#FFFFFF" stroke-opacity="{"0.10" if is_dark else "0.45"}"/>'
        f'</g>'
    )

    name = cfg["name"]
    lines = ["AI & ML Engineering undergraduate", "Building with Generative AI", "Python · C++ · Azure"]
    name_size = 42 if narrow else 66
    name_y = gy + (58 if narrow else 86)
    sub_size = 18 if narrow else 24
    sub_y = gy + (90 if narrow else 128)
    div_y = gy + (106 if narrow else 148)
    motto_size = 18 if narrow else 20
    motto_y = gy + (134 if narrow else 184)

    # 3 phrases x (duration=3000ms + pause=1000ms) = 12s total cycle
    sub_color = th["text"] if is_dark else th["secondary"]
    typing_lines = "".join(
        text(W/2, sub_y, s, sub_size, sub_color, italic=True, anchor="middle", serif=True, extra=f' class="typ typ{i}"')
        for i, s in enumerate(lines)
    )

    typography = (
        f'<g class="r" style="animation-delay:120ms">'
        + text(W/2, name_y, name, name_size, th["text"], weight=700, anchor="middle", serif=True)
        + typing_lines
        + f'<rect x="{W/2 - 22}" y="{div_y}" width="44" height="3" rx="1.5" fill="#64D2FF"/>'
        + text(W/2, motto_y, "Build · Break · Rebuild", motto_size, th["secondary"] if is_dark else th["text"], anchor="middle", serif=True)
        + '</g>'
    )

    outer_r = 28
    extra_defs = (
        f'<linearGradient id="hsky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{sky_top}"/><stop offset="1" stop-color="{sky_base}"/></linearGradient>'
        + glass_border
    )
    css = (
        ".st{animation:tw 2.8s ease-in-out infinite}@keyframes tw{0%,100%{opacity:1}50%{opacity:.12}}"
        ".wn{animation:wn 3.6s ease-in-out infinite}@keyframes wn{0%,100%{opacity:.95}50%{opacity:.15}}"
        ".au{animation:au 9s ease-in-out infinite alternate}@keyframes au{to{transform:translate(36px,-18px) scale(1.06)}}"
        ".au2{animation:au2 11s ease-in-out infinite alternate}@keyframes au2{to{transform:translate(-34px,20px) scale(1.06)}}"
        ".typ{opacity:0;animation:typ 12s steps(32,end) infinite}"
        ".typ0{animation-delay:0s}.typ1{animation-delay:4s}.typ2{animation-delay:8s}"
        "@keyframes typ{0%{opacity:1;clip-path:inset(0 100% 0 0)}25%{opacity:1;clip-path:inset(0 0 0 0)}33.3%{opacity:1;clip-path:inset(0 0 0 0)}35%,100%{opacity:0;clip-path:inset(0 0 0 0)}}"
    )
    inner = (
        extra_defs
        + f'<clipPath id="heroclip"><rect x="1" y="1" width="{W-2}" height="{H-2}" rx="{outer_r}"/></clipPath>'
        + f'<g clip-path="url(#heroclip)">{aurora}{stars}{skyline_far}{skyline_near}{windows}{glass_panel}{typography}</g>'
        + f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="{outer_r}" fill="none" stroke="{th["border"]}" stroke-width="1"/>'
        + f'<rect x="1.5" y="1.5" width="{W-3}" height="{H-3}" rx="{outer_r}" pathLength="100" fill="none" stroke="url(#runlight)" stroke-width="2.2" stroke-dasharray="18 82" stroke-linecap="round" class="run"/>'
    )
    return svg(W, H, inner, f"{name}. AI & ML Engineering undergraduate. Build · Break · Rebuild.", th, css)

def button(label, ic, th):
    x = (168 - (28 + tw(label, 18, True))) / 2
    body = (glass_card(0, 0, 168, 56, th, r=28)
            + icon(ic, x, 18, 20, th, th["accent"])
            + text(x+28, 34, label, 18, th["text"], weight=600))
    return svg(168, 64, body, label, th)

def developer(W, th):
    """Animated developer desk scene with rain, rising steam, floating motes, lamp glow, and dynamic outer running light."""
    H = int(round(W * 9 / 16))
    img_b64 = base64.b64encode((ROOT / "scripts" / "developer.jpg").read_bytes()).decode("ascii")
    rng = random.Random(23)

    # Rain streaks visible through the night window (left half)
    rain = ""
    for i in range(18):
        rx = rng.uniform(0.08, 0.43) * W
        ry = rng.uniform(0.06, 0.45) * H
        rl = rng.uniform(12, 22)
        rain += (f'<line class="rn" style="animation-delay:-{(i%6)*0.4:.1f}s" '
                 f'x1="{rx:.1f}" y1="{ry:.1f}" x2="{rx-3:.1f}" y2="{ry+rl:.1f}" '
                 f'stroke="#64D2FF" stroke-opacity="0.35" stroke-width="1.1" stroke-linecap="round"/>')

    # Rising coffee steam wisps above the mug
    sx, sy = 0.692 * W, 0.72 * H
    steam = (
        f'<path class="stm" d="M{sx:.1f} {sy:.1f} q-6 -16 2 -32 t-2 -28" fill="none" stroke="#F5F5F7" stroke-opacity="0.35" stroke-width="2" stroke-linecap="round"/>'
        f'<path class="stm stm2" d="M{sx+7:.1f} {sy+2:.1f} q6 -14 -2 -28 t2 -26" fill="none" stroke="#F5F5F7" stroke-opacity="0.28" stroke-width="1.6" stroke-linecap="round"/>'
    )

    # Floating warm dust motes
    motes = ""
    for i in range(14):
        mx = rng.uniform(0.10, 0.90) * W
        my = rng.uniform(0.20, 0.88) * H
        mr = rng.choice((1.2, 1.6, 2.0))
        motes += (f'<circle class="mt" style="animation-delay:-{(i%7)*0.8:.1f}s" '
                  f'cx="{mx:.1f}" cy="{my:.1f}" r="{mr}" fill="#FFD60A" fill-opacity="0.55"/>')

    # Subtle pulsing warm lamp glow & 3000ms+1000ms laptop screen glow cycle
    lamp = f'<circle class="lmp" cx="{0.155*W:.1f}" cy="{0.355*H:.1f}" r="{0.09*W:.1f}" fill="#FFD60A" fill-opacity="0.12"/>'
    screen = f'<ellipse class="scr" cx="{0.39*W:.1f}" cy="{0.62*H:.1f}" rx="{0.09*W:.1f}" ry="{0.07*H:.1f}" fill="#64D2FF" fill-opacity="0.12"/>'

    under = (
        f'<image href="data:image/jpeg;base64,{img_b64}" x="0" y="0" width="{W}" height="{H}" preserveAspectRatio="xMidYMid slice"/>'
        + rain + steam + motes + lamp + screen
    )
    css = (
        ".rn{animation:rn 1.4s linear infinite}@keyframes rn{0%{opacity:0;transform:translate(4px,-16px)}30%{opacity:.7}100%{opacity:0;transform:translate(-6px,28px)}}"
        ".stm{animation:stm 4.2s ease-in-out infinite}@keyframes stm{0%{opacity:0;transform:translateY(8px) scaleY(.8)}45%{opacity:.6}100%{opacity:0;transform:translateY(-22px) scaleY(1.15)}}"
        ".stm2{animation-delay:-2.1s}"
        ".mt{animation:mt 5.5s ease-in-out infinite}@keyframes mt{0%,100%{opacity:.2;transform:translate(0,0)}50%{opacity:.85;transform:translate(6px,-12px)}}"
        ".lmp{animation:lmp 4s ease-in-out infinite}@keyframes lmp{0%,100%{opacity:.6}50%{opacity:1}}"
        ".scr{animation:scr 4s ease-in-out infinite}@keyframes scr{0%{opacity:.3}75%{opacity:1}100%{opacity:.3}}"
    )
    label = "Animated developer in headphones coding at a desk at night"
    return svg(W, H + 12, card(0, 0, W, H, th, under=under), label, th, css)

def about(cfg, W, th):
    narrow = W < 600
    pad = 24 if narrow else 32
    cols = 1 if narrow else 2
    gap = 20 if narrow else 24
    w = (W - gap*(cols-1)) // cols
    body_sz = 22 if narrow else 20
    lh = 32 if narrow else 30
    tiles = list(cfg["about"].items())
    wrapped = [wrap_sans(v, body_sz, w - 2*pad) for _, v in tiles]
    body, y = "", 0
    for row in range(0, len(tiles), cols):
        h = pad + 56 + lh*max(len(l) for l in wrapped[row:row+cols]) + pad - 10
        for i in range(row, min(row+cols, len(tiles))):
            x = (i % cols)*(w+gap)
            t = card(x, y, w, h, th, i) + icon(["user", "compass", "cycle", "target"][i % 4], x+pad, y+pad, 24, th, th["accent"])
            t += text(x+pad+34, y+pad+20, tiles[i][0], 26, th["text"], weight=600)
            t += "".join(text(x+pad, y+pad+56+lh*j, l, body_sz, th["secondary"]) for j, l in enumerate(wrapped[i]))
            body += rise(t, i)
        y += h + gap
    return svg(W, y - gap + 12, body, "About: " + " ".join(f"{k}: {v}" for k, v in tiles), th)

def stack(cfg, W, th):
    """Equal neutral tiles on one column grid, no outer box."""
    narrow = W < 600
    cols, gap = (4, 12) if narrow else (6, 24)
    w = (W - gap*(cols-1)) / cols
    tile_h = 84 if narrow else 108
    row_step = tile_h + (12 if narrow else 16)
    ico_sz = 32 if narrow else 46
    label_sz = 22 if narrow else 18
    body, col, y, rowh, n = "", 0, 0, 0, 0
    for group, items in cfg["stack"].items():
        learning = group == "Learning now"
        span = 2 if learning else 1
        per_row = cols // span
        rows = math.ceil(len(items)/per_row)
        used = min(len(items), per_row)*span
        need = max(used, math.ceil((tw(group, 26, True)+8)/(w+gap)))
        if col and (col + need > cols or learning):
            col, y, rowh = 0, y + rowh, 0
        body += text(col*(w+gap), y+28, group, 26, th["text"], weight=600)
        for j, name in enumerate(items):
            x = (col + (j % per_row)*span)*(w+gap)
            ty = y + 42 + (j//per_row)*row_step
            tile_w = w*span + gap*(span-1)
            tile_lbl_sz = label_sz
            if narrow and span == 1 and tw(name, label_sz) > tile_w - 6:
                tile_lbl_sz = 18
            t = card(round(x, 1), ty, round(tile_w, 1), tile_h, th, n, r=18 if narrow else 20, delay=n)
            t += glass_icon(name, x + tile_w/2 - ico_sz/2, ty + (8 if narrow else 14), ico_sz, th, n, line_name="compass" if learning else None)
            t += text(x + tile_w/2, ty + (68 if narrow else 88), name, tile_lbl_sz, th["text"], anchor="middle")
            body += rise(t, n % 12)
            n += 1
        col, rowh = col + need, max(rowh, 42 + rows*row_step + 10)
        if learning or col >= cols:
            col, y, rowh = 0, y + rowh, 0
    return svg(W, y + rowh, body, "Tech stack. " + " ".join(f"{k}: {', '.join(v)}." for k, v in cfg["stack"].items()), th)

AXES = ["Python", "C", "C++", "Java", "JavaScript", "HTML"]

def shares(langs):
    total = sum(v for _, v in langs)
    by = dict(langs)
    vals = [by.get(a, 0)/total if total else 0 for a in AXES]
    return vals, (1 - sum(vals)) if total else 0

def pct(v):
    return "0%" if not v else "<0.1%" if v < .001 else f"{v*100:.1f}%"

def radar(d, W, th):
    narrow = W < 600
    pad = 24 if narrow else 32
    R = 96 if narrow else 170
    label_sz = 22 if narrow else 18
    cx, cy = W/2, (132 if narrow else 136) + R
    H = cy + R + (164 if narrow else 140)
    vals, other = shares(d["languages"])
    has = bool(d["languages"])
    def at(i, r):
        a = math.radians(-90 + 60*i)
        return cx + r*math.cos(a), cy + r*math.sin(a)
    poly = lambda rs: "M" + "L".join("%.1f %.1f" % at(i, r) for i, r in enumerate(rs)) + "Z"
    rings = "".join(f'<path d="{poly([R*math.sqrt(q)]*6)}" fill="none" stroke="{th["grid"]}"/>' for q in (.1, .25, .5, 1))
    body = card(0, 0, W, H-8, th) + text(pad, 52, "Language radar", 26, th["text"], weight=600)
    body += f'<g class="rg">{rings}</g>'
    body += "".join(f'<path class="ax" pathLength="1" d="M{cx} {cy}L%.1f %.1f" stroke="{th["grid"]}"/>' % at(i, R) for i in range(6))
    for i, (name, v) in enumerate(zip(AXES, vals)):
        x, y = at(i, R + (10 if narrow else 18))
        anchor = "middle" if i in (0, 3) else "start" if i < 3 else "end"
        dy = {0: -26 if narrow else -22, 3: 22 if narrow else 18}.get(i, 0)
        body += text(x, y+dy, name, label_sz, th["secondary"], anchor=anchor) + text(x, y+dy+(24 if narrow else 22), pct(v) if has else "—", label_sz, th["accent"], weight=600, anchor=anchor)
    if has:
        rs = [R*math.sqrt(v) for v in vals]
        body += f'<path class="pg" d="{poly(rs)}" fill="{th["accent"]}" fill-opacity=".16"/>'
        body += f'<path class="ol" pathLength="1" d="{poly(rs)}" fill="none" stroke="{th["accent"]}" stroke-width="2" stroke-linejoin="round"/>'
        body += "".join(f'<circle class="pt" style="animation-delay:{1400+i*60}ms" cx="%.1f" cy="%.1f" r="4" fill="{th["accent"]}"/>' % at(i, r)
                        for i, r in enumerate(rs))
    caption = "Share of public code, not skill level" if has else "Awaiting first data run"
    if has and other > .0005:
        extra = f"Other languages: {pct(other)}"
        if narrow:
            body += text(cx, H-66, extra, label_sz, th["secondary"], anchor="middle")
        else:
            caption += f" · {extra}"
    body += text(cx, H-34, caption, label_sz, th["secondary"], anchor="middle")
    origin = f"transform-origin:{cx}px {cy}px"
    css = (f".rg{{animation:fade .6s {EASE} backwards}}.ax{{stroke-dasharray:1;animation:draw .6s {EASE} .3s backwards}}"
           f".pg{{{origin};animation:pg .6s {EASE} .6s backwards}}@keyframes pg{{from{{transform:scale(0)}}}}"
           f".ol{{stroke-dasharray:1;animation:draw .7s {EASE} .9s backwards}}.pt{{animation:fade .3s {EASE} backwards}}")
    label = "Share of public code, not skill level. " + (", ".join(f"{a} {pct(v)}" for a, v in zip(AXES, vals)) if has else caption)
    return svg(W, int(H), body, label, th, css)

def wrap_sans(s, size, width, bold=False, max_lines=None):
    """Conservative word-wrap for sans-serif text so lines never clip on the right."""
    lines = [""]
    for word in s.split():
        cand = (lines[-1] + " " + word).strip()
        if sum(W_.get(c, 580) for c in cand) * size / 1000 * (1.18 if bold else 1.14) <= width or not lines[-1]:
            lines[-1] = cand
        else:
            lines.append(word)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        while len(lines[-1]) > 3 and sum(W_.get(c, 580) for c in lines[-1] + "…") * size / 1000 * (1.18 if bold else 1.14) > width:
            lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else lines[-1][:-1]
        lines[-1] = lines[-1].rstrip(".,;: ") + "…"
    return lines

def project(p, W, idx, th):
    """Unified Liquid Glass project card with dynamic outer running light and zero seams."""
    narrow = W < 600
    pad = 24 if narrow else 32
    inner = W - 2*pad
    title_sz = 26
    desc_sz = 22 if narrow else 20
    desc_lh = 32 if narrow else 30
    chip_sz = 22 if narrow else 18
    res_sz = 22 if narrow else 20

    title_lines = wrap_sans(p["name"], title_sz, inner - 110, bold=True, max_lines=None if narrow else 2)
    prob_lines = wrap_sans(p["problem"], desc_sz, inner - (8 if narrow else 16), bold=False, max_lines=None if narrow else 3)
    res_txt = p.get("result", "").lstrip(" -•·")
    res_lines = wrap_sans(res_txt, res_sz, inner - 56, bold=True, max_lines=None if narrow else 2) if res_txt else []

    body = (
        glass_icon(p["name"], pad, pad - 2, 42, th, f"p{idx}", line_name="folder")
        + "".join(text(pad + 54, pad + 26 + 32 * j, ln, title_sz, th["text"], weight=700) for j, ln in enumerate(title_lines))
        + f'<rect x="{W - pad - 48}" y="{pad + 2}" width="48" height="30" rx="15" fill="{th["raised"]}" stroke="{th["border"]}"/>'
        + text(W - pad - 24, pad + 23, f"{idx:02d}", chip_sz, th["accent"], weight=600, anchor="middle")
    )

    y = pad + max(42, 32 * len(title_lines)) + 16
    tspans = "".join(
        f'<tspan x="{pad}" dy="{0 if j == 0 else desc_lh}">{escape(ln)}</tspan>'
        for j, ln in enumerate(prob_lines)
    )
    body += f'<text x="{pad}" y="{y + desc_sz}" font-size="{desc_sz}" fill="{th["secondary"]}">{tspans}</text>'
    y += desc_lh * len(prob_lines) + 16

    if p.get("stack"):
        cx, cy = pad, y
        ch = 38 if narrow else 34
        for tech in p["stack"]:
            cw = round(sum(W_.get(c, 580) for c in tech) * chip_sz / 1000 * 1.12 + 28)
            if cx + cw > W - pad and cx > pad:
                cx = pad
                cy += ch + 8
            body += (
                f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" rx="{ch//2}" fill="{th["raised"]}" stroke="{th["border"]}"/>'
                + text(cx + cw / 2, cy + (26 if narrow else 23), tech, chip_sz, th["text"], anchor="middle")
            )
            cx += cw + 8
        y = cy + ch + 18

    if res_lines:
        rlh = 30 if narrow else 28
        rh = 20 + rlh * len(res_lines)
        body += f'<rect x="{pad}" y="{y}" width="{inner}" height="{rh}" rx="14" fill="{th["raised"]}" stroke="{th["border"]}" stroke-opacity="0.7"/>'
        body += icon("spark", pad + 14, y + 13, 18, th, th["accent"])
        body += "".join(text(pad + 40, y + 30 + rlh * j, ln, res_sz, th["text"], weight=600) for j, ln in enumerate(res_lines))
        y += rh + 18

    # Thin divider + integrated View code & Live demo buttons inside the card
    has_repo, has_demo = bool(p.get("repo")), bool(p.get("demo"))
    if has_repo or has_demo:
        body += f'<line x1="{pad}" y1="{y}" x2="{W - pad}" y2="{y}" stroke="{th["border"]}" stroke-width="1"/>'
        y += 18
        if narrow:
            bw = inner
            for kind, label, ic, is_primary in (("code", "View code", "code", False), ("demo", "Live demo", "globe", True)):
                if (kind == "code" and not has_repo) or (kind == "demo" and not has_demo):
                    continue
                fill = "#0A84FF" if is_primary else ("rgba(255,255,255,0.08)" if th["name"] == "dark" else "rgba(29,29,31,0.05)")
                stroke = "#0A84FF" if is_primary else ("rgba(255,255,255,0.24)" if th["name"] == "dark" else th["border"])
                fg = "#FFFFFF" if is_primary else th["text"]
                lw = sum(W_.get(c, 560) for c in label) * 22 / 1000 * 1.1
                ix = pad + (bw - (20 + 10 + lw)) / 2
                body += (
                    f'<rect x="{pad}" y="{y}" width="{bw}" height="52" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
                    + icon(ic, ix, y + 16, 20, th, fg)
                    + text(ix + 30, y + 33, label, 22, fg, weight=600)
                )
                y += 62
            y += pad - 10
        else:
            gap = 16
            bw = (inner - gap) / 2 if (has_repo and has_demo) else inner
            bx = pad
            for kind, label, ic, is_primary in (("code", "View code", "code", False), ("demo", "Live demo", "globe", True)):
                if (kind == "code" and not has_repo) or (kind == "demo" and not has_demo):
                    continue
                fill = "#0A84FF" if is_primary else ("rgba(255,255,255,0.08)" if th["name"] == "dark" else "rgba(29,29,31,0.05)")
                stroke = "#0A84FF" if is_primary else ("rgba(255,255,255,0.24)" if th["name"] == "dark" else th["border"])
                fg = "#FFFFFF" if is_primary else th["text"]
                lw = sum(W_.get(c, 560) for c in label) * 18 / 1000 * 1.1
                ix = bx + (bw - (20 + 10 + lw)) / 2
                body += (
                    f'<rect x="{bx}" y="{y}" width="{bw}" height="52" rx="16" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
                    + icon(ic, ix, y + 16, 20, th, fg)
                    + text(ix + 30, y + 33, label, 18, fg, weight=600)
                )
                bx += bw + gap
            y += 52 + pad
    else:
        y += pad - 12

    H = y
    return svg(W, H + 12, card(0, 0, W, H, th, key=f"p{idx}", delay=idx) + body, f"Project: {p['name']}. {p['problem']} {res_txt}", th)

# ---------- data maths (unchanged) ----------
def streaks(days):
    best = run = 0
    for _, c in days:
        run = run + 1 if c else 0
        best = max(best, run)
    cur, seq = 0, [c for _, c in days]
    if seq and not seq[-1]:
        seq = seq[:-1]  # today is not over yet
    for c in reversed(seq):
        if not c:
            break
        cur += 1
    return cur, best

def weekly(days):
    weeks = {}
    for date, c in days:
        d = dt.date.fromisoformat(date)
        start = d - dt.timedelta(days=(d.weekday()+1) % 7)  # weeks start Sunday, as on GitHub
        weeks.setdefault(start, []).append(c)
    return sorted(weeks.items())[-52:]

def year_window(days):
    """The same 52-week window feeds the city, chart and tiles, so their totals agree."""
    weeks = weekly(days)
    first = weeks[0][0].isoformat() if weeks else ""
    return weeks, [p for p in days if p[0] >= first]

def year_total(days):
    return sum(c for _, c in year_window(days)[1])

def plural(n, word):
    return f"{n:,} {word}{'s' * (n != 1)}"

def city(d, W, th):
    narrow = W < 600
    pad = 24 if narrow else 32
    label_sz = 22 if narrow else 18
    weeks, window = year_window(d["days"])
    has = bool(weeks)
    shown = 26 if narrow else 52
    weeks = ([(None, [])]*(52-len(weeks)) + weeks)[-shown:]
    totals = [sum(c) for _, c in weeks]
    peak = max(totals)
    best = max(range(shown), key=lambda i: totals[i])
    gap = 2.5
    bw = (W - 2*pad - gap*(shown-1)) / shown
    a, b = bw/2, bw/4
    ground, maxh = 312, 144
    rng = random.Random(52)
    P = lambda *p: "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in p) + "Z"
    far, x = "", pad
    while x < W - pad - 16:  # faint distant skyline
        w, h = rng.randint(16, 40), rng.randint(24, 88)
        far += f"M{x:.0f} {ground}v-{h}h{min(w, W-pad-x):.0f}v{h}Z"
        x += w + rng.randint(2, 10)
    scene = f'<path d="{far}" fill="{th["grid"]}" opacity=".35"/>'
    lit_all, twinkle, reflect = "", "", ""
    for i, n in enumerate(totals):
        x, y = pad + a + i*(bw+gap), ground
        if not n:
            scene += f'<path d="{P((x-a,y-b),(x,y),(x+a,y-b),(x,y-2*b))}" fill="{th["raised"]}" stroke="{th["border"]}" stroke-dasharray="2 2"/>'
            continue
        h = maxh * math.sqrt(n / peak)
        delay = int(i*1100/shown)  # last building finishes before 1.8s
        g = (f'<path d="{P((x-a,y-b),(x,y),(x,y-h),(x-a,y-b-h))}" fill="{th["grid"]}"/>'
             f'<path d="{P((x,y),(x+a,y-b),(x+a,y-b-h),(x,y-h))}" fill="{th["raised"]}" stroke="{th["border"]}" stroke-width=".5"/>'
             f'<path d="{P((x,y-h),(x+a,y-b-h),(x,y-2*b-h),(x-a,y-b-h))}" fill="{th["muted_fill"]}"/>')
        scene += f'<g class="b" style="animation-delay:{delay}ms">{g}</g>'
        reflect += f"M{x-a:.1f} {y+2}h{bw:.1f}v{h*.22:.1f}h-{bw:.1f}Z"
        slots = []
        for row in range(int((h-4)//8)):
            v = 4 + row*8
            for side in (0, 1):
                q = [(x-a+a*u, y-b+b*u-v-dv) if side == 0 else (x+a*u, y-b*u-v-dv) for u, dv in ((.25, 0), (.75, 0), (.75, 4), (.25, 4))]
                slots.append(P(*q))
        active = sum(1 for c in weeks[i][1] if c)
        lit = sorted(rng.sample(range(len(slots)), round(len(slots)*active/7)) if slots else [])
        if slots and not lit:
            lit = [0]
        bright = set(lit[::5])
        lit_all += f'<path class="w" style="animation-delay:{1400+delay//4}ms" d="{"".join(slots[k] for k in lit if k not in bright)}" fill="{th["accent"]}"/>'
        if bright:
            twinkle += f'<path class="w" style="animation-delay:{1400+delay//4}ms" d="{"".join(slots[k] for k in bright)}" fill="{th["text"]}"/>'
    marker = ""
    if peak:
        x = pad + a + best*(bw+gap)
        top = ground - maxh - b
        label = f"{weeks[best][0]:%d %b} · {plural(peak, 'contribution')}"
        half = tw(label, label_sz, True)/2
        lx = min(max(x, pad+half), W-pad-half)
        marker = (f'<g class="w" style="animation-delay:1500ms"><path d="M{x:.1f} {top:.1f}v-12" stroke="{th["secondary"]}"/>'
                  f'<circle cx="{x:.1f}" cy="{top-14:.1f}" r="10" fill="url(#beam)"/><circle cx="{x:.1f}" cy="{top-14:.1f}" r="3" fill="{th["accent"]}"/>'
                  + text(lx, top-34, label, label_sz, th["text"], weight=600, anchor="middle") + "</g>")
    months, last = "", -99
    min_gap = 56 if narrow else 40
    for i, (start, _) in enumerate(weeks):
        if not start:
            continue
        end = start + dt.timedelta(days=6)
        if end.day <= 7:  # the week holding the 1st
            x = pad + a + i*(bw+gap)
            if x - last >= min_gap:
                months += text(min(max(x, pad+22), W-pad-22), ground+44, end.strftime("%b"), label_sz, th["secondary"], anchor="middle")
                last = x
    total = sum(c for _, c in window)
    longest = streaks(window)[1]
    summary = f"{plural(total, 'contribution')} · longest streak {plural(longest, 'day')}" if has else "Awaiting first data run"
    sum_lines = wrap_sans(summary, label_sz, W - 2*pad) if narrow else [summary]
    head = text(pad, pad+24, "Contribution City", 26, th["text"], weight=600)
    head += "".join(text(pad, pad+56+28*j, ln, label_sz, th["secondary"]) for j, ln in enumerate(sum_lines))
    ly = ground + 86 + (28 * (len(sum_lines) - 1))
    legend = [
        ("Height: √ weekly contributions", th["muted_fill"]),
        ("Lit windows: active days", th["accent"]),
        ("Peak: busiest week", th["accent"]),
        ("Dashed lot: no activity yet", th["border"]),
    ]
    leg = ""
    if narrow:
        for i, (s, col) in enumerate(legend):
            y = ly + i*34
            leg += f'<rect x="{pad}" y="{y-12}" width="10" height="10" rx="2" fill="{col}"/>'
            leg += text(pad+20, y, s, label_sz, th["secondary"])
        H = ly + len(legend)*34 + 32
        leg += text(pad, H-24, "Showing the last 26 weeks", label_sz, th["secondary"])
        H += pad - 8
    else:
        for i, (s, col) in enumerate(legend):
            x = pad + (i % 2)*((W-2*pad)//2)
            y = ly + (i//2)*32
            leg += f'<rect x="{x}" y="{y-11}" width="10" height="10" rx="2" fill="{col}"/>'
            leg += text(x+20, y, s, label_sz, th["secondary"])
        H = ly + 72
    defs = (f'<linearGradient id="fadeout" gradientUnits="userSpaceOnUse" x1="0" y1="{ground}" x2="0" y2="{ground+24}"><stop stop-color="{th["secondary"]}" stop-opacity=".15"/><stop offset="1" stop-color="{th["secondary"]}" stop-opacity="0"/></linearGradient>'
            f'<radialGradient id="beam"><stop stop-color="{th["accent"]}" stop-opacity=".45"/><stop offset="1" stop-color="{th["accent"]}" stop-opacity="0"/></radialGradient>')
    css = (f".b{{transform-box:fill-box;transform-origin:50% 100%;animation:grow .6s {EASE} backwards}}@keyframes grow{{from{{transform:scaleY(0)}}}}"
           f".w{{animation:fade .6s {EASE} backwards}}")
    body = (card(0, 0, W, H, th) + defs + f'<path d="{reflect}" fill="url(#fadeout)"/>' + scene + lit_all + twinkle
            + f'<path d="M{pad} {ground+1}H{W-pad}" stroke="{th["border"]}"/>' + marker + months + head + leg)
    return svg(W, H+12, body, f"Contribution city: {summary}" + (", last 52 weeks." if has else "."), th, css)

def months12(days):
    """Monthly totals inside the 52-week window; they add up to the headline total."""
    m = {}
    for date, c in year_window(days)[1]:
        m[date[:7]] = m.get(date[:7], 0) + c
    return sorted(m.items())

def monotone(pts):
    """Bezier segments that never overshoot the data (Fritsch-Carlson)."""
    n = len(pts)
    s = [(pts[i+1][1]-pts[i][1])/(pts[i+1][0]-pts[i][0]) for i in range(n-1)]
    m = [s[0]] + [0 if s[i-1]*s[i] <= 0 else 2/(1/s[i-1]+1/s[i]) for i in range(1, n-1)] + [s[-1]]
    out = []
    for i in range(n-1):
        (x0, y0), (x1, y1) = pts[i], pts[i+1]
        h = (x1-x0)/3
        out.append(f"C{x0+h:.1f} {y0+h*m[i]:.1f} {x1-h:.1f} {y1-h*m[i+1]:.1f} {x1:.1f} {y1:.1f}")
    return out

def area(d, W, th):
    narrow = W < 600
    pad = 24 if narrow else 32
    label_sz = 22 if narrow else 18
    H, data = 392, months12(d["days"])
    if narrow:
        data = data[-6:]
    body = card(0, 0, W, H, th) + text(pad, pad+24, "Monthly activity", 26, th["text"], weight=600)
    css, label = "", "Monthly contributions: awaiting first data run"
    if not data:
        body += text(W/2, 210, "Awaiting first data run", label_sz, th["secondary"], anchor="middle")
        return svg(W, H+12, body, label, th)
    body += text(pad, pad+56, "Last 6 months" if narrow else "Last 52 weeks", label_sz, th["secondary"])
    L, R, T, B = (68 if narrow else 80), W - (32 if narrow else 48), 152, 304
    peak = max(v for _, v in data)
    raw_top = max(peak * 1.12, 2)
    mag = 10 ** max(int(math.floor(math.log10(raw_top))) - 1, 0)
    top = int(math.ceil(raw_top / mag) * mag)
    if top % 2:
        top += 1
    step = top // 2
    for v in (0, step, top):
        y = B - (B-T)*v/top
        body += f'<path d="M{L-16} {y:.1f}H{R+12}" stroke="{th["grid"]}" stroke-opacity=".7"/>' + text(L-24, y+7, str(v), label_sz, th["secondary"], anchor="end")
    pts = [(L + i*(R-L)/max(len(data)-1, 1), B - (B-T)*v/top) for i, (_, v) in enumerate(data)]
    if len(pts) > 1:
        segs = monotone(pts)
        start = "M%.1f %.1f" % pts[0]
        fill = f"{start}{''.join(segs)}L{pts[-1][0]:.1f} {B}L{pts[0][0]:.1f} {B}Z"
        body += (f'<linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{th["accent"]}" stop-opacity=".22"/><stop offset="1" stop-color="{th["accent"]}" stop-opacity="0"/></linearGradient>'
                 f'<path class="af" d="{fill}" fill="url(#ar)"/>')
        if segs[:-1]:
            body += f'<path class="ln" pathLength="1" d="{start}{"".join(segs[:-1])}" fill="none" stroke="{th["accent"]}" stroke-width="2.5"/>'
        body += f'<path class="af" d="M{pts[-2][0]:.1f} {pts[-2][1]:.1f}{segs[-1]}" fill="none" stroke="{th["accent"]}" stroke-width="2.5" stroke-dasharray="6 6"/>'
    best = max(range(len(data)), key=lambda i: data[i][1])
    for i, ((key, v), (x, y)) in enumerate(zip(data, pts)):
        mark = text(x, y-12, str(v), label_sz, th["text"], weight=600 if i == best else 400, anchor="middle")
        mark += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{5 if i == best else 3.5}" fill="{th["accent"] if i == best else th["text"]}"/>'
        if i == best and peak:
            mark += text(x, y-36, "Peak", label_sz, th["accent"], italic=True, anchor="middle")
        body += f'<g class="af" style="animation-delay:{900+i*40}ms">{mark}</g>'
        body += text(x, B+34, f"{dt.date.fromisoformat(key+'-01'):%b}", label_sz, th["secondary"], anchor="middle")
        if i == 0 and not narrow and year_window(d["days"])[1][0][0][8:] != "01":
            body += text(x, B+58, "part", label_sz, th["secondary"], italic=True, anchor="middle")
    body += text(R+12, B+58, "to date", label_sz, th["secondary"], italic=True, anchor="end")
    css = f".ln{{stroke-dasharray:1;animation:draw 1.0s {EASE} backwards}}.af{{animation:fade .6s {EASE} .9s backwards}}"
    label = "Monthly contributions: " + ", ".join(f"{k} {v}" for k, v in data) + " (current month to date)"
    return svg(W, H+12, body, label, th, css)

def counter(x, y, value, th):
    """CSS-only count-up: brief frames, then the real number. Without animation only the real number shows."""
    steps = sorted({round(value*(1-(1-k/16)**3)) for k in range(16)} - {value})
    frames = "".join(text(x, y, f"{v:,}", 48, th["accent"], weight=700, anchor="middle", extra=f' class="n" style="animation-delay:{200+i*45}ms"')
                     for i, v in enumerate(steps))
    return frames + text(x, y, f"{value:,}", 48, th["accent"], weight=700, anchor="middle", extra=f' class="fin" style="animation-delay:{200+len(steps)*45}ms"')

def tiles(d, W, th):
    narrow = W < 600
    note_sz = 22 if narrow else 18
    has = bool(d["days"])
    window = year_window(d["days"])[1]
    items = [(year_total(d["days"]), ["Contributions"], "last 52 weeks"),
             (d["repos"], ["Public", "repositories"], "owned, no forks"),
             (streaks(window)[1], ["Longest streak"], "days, last 52 weeks")]
    cols = 1 if narrow else 3
    w = (W - 24*(cols-1)) / cols
    body = ""
    for i, (v, title, note) in enumerate(items):
        x, y = (i % cols)*(w+24), (i//cols)*(184+24)
        cx = x + w/2
        t = card(x, y, w, 184, th, i) + (counter(cx, y+78, v, th) if has else text(cx, y+78, "—", 48, th["accent"], weight=700, anchor="middle"))
        t += text(cx, y+122, " ".join(title), 26, th["text"], weight=600, anchor="middle") + text(cx, y+154, note, note_sz, th["secondary"], anchor="middle")
        body += rise(t, i)
    rows = math.ceil(3/cols)
    css = ".n{opacity:0;animation:n 45ms steps(1,end)}@keyframes n{0%,100%{opacity:1}}.fin{animation:fade 1ms backwards}"
    label = "; ".join(f"{' '.join(t)}: {v if has else 'awaiting data'} ({n})" for v, t, n in items)
    return svg(W, rows*208 - 12, body, label, th, css)

def footer(d, W, th):
    narrow = W < 600
    wave = lambda y: f"M-{W} {y}" + f"q{W/4} -16 {W/2} 0" + f"t{W/2} 0"*5 + f"V240H-{W}Z"
    updated = f"Last updated {dt.date.fromisoformat(d['updated']):%d %B %Y}" if d.get("updated") else "Awaiting first data run"
    under = f'<path class="wv" d="{wave(116)}" fill="{th["raised"]}" opacity=".85"/><path class="wv two" d="{wave(134)}" fill="{th["grid"]}" opacity=".35"/>'
    body = (card(0, 0, W, 184, th, under=under) + text(W/2, 74, "Build. Break. Rebuild.", 32, th["text"], weight=700, italic=True, anchor="middle", serif=True)
            + text(W/2, 158, updated, 22 if narrow else 18, th["secondary"], anchor="middle"))
    css = f".wv{{animation:wv 24s linear infinite}}.two{{animation-duration:32s}}@keyframes wv{{to{{transform:translateX({W}px)}}}}"
    return svg(W, 196, body, f"Build. Break. Rebuild. {updated}", th, css)

# ---------- data ----------
QUERY = """query($login:String!,$cursor:String){user(login:$login){
 contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}}
 repositories(first:100,after:$cursor,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){
  totalCount pageInfo{hasNextPage endCursor}
  nodes{name languages(first:20){edges{size node{name}}}}}}}"""

def fetch(user, token):
    cursor, langs = None, {}
    while True:
        req = urllib.request.Request("https://api.github.com/graphql",
            json.dumps({"query": QUERY, "variables": {"login": user, "cursor": cursor}}).encode(),
            {"Authorization": f"bearer {token}", "User-Agent": user})
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.load(r)
        if res.get("errors") or not res.get("data", {}).get("user"):
            raise SystemExit(f"GitHub API error: {res.get('errors', 'user not found')}")
        u = res["data"]["user"]
        repos = u["repositories"]
        for n in repos["nodes"]:
            if n["name"].lower() != user.lower():  # this profile repo would skew the chart
                for e in n["languages"]["edges"]:
                    langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]
    days = [[x["date"], x["contributionCount"]] for w in u["contributionsCollection"]["contributionCalendar"]["weeks"] for x in w["contributionDays"]]
    return {"days": days, "languages": sorted(langs.items(), key=lambda p: (-p[1], p[0])), "repos": repos["totalCount"]}

def sample():
    rng, today = random.Random(3), dt.date(2026, 12, 22)
    days = [[(today-dt.timedelta(n)).isoformat(), 0 if rng.random() < .45 or 90 < n < 112 else rng.randint(1, 9)] for n in range(364, -1, -1)]
    return {"days": days, "languages": [["Python", 60], ["C++", 25], ["C", 15]], "repos": 8, "updated": today.isoformat()}

# ---------- output ----------
def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8")

def url(v):
    v = v.strip()
    if "@" in v and "://" not in v and not v.startswith("mailto:"):
        v = "mailto:" + v
    if v and not v.startswith(("https://", "http://", "mailto:")):
        raise SystemExit(f"Links must start with https:// (got {v!r})")
    return v

PHONE, LIGHT_MEDIA = "(max-width: 600px)", "(prefers-color-scheme: light)"

def build(cfg, d, out):
    assets = out/"assets"
    made = {}
    def pic(name, fn, alt):
        for suffix, W, th in (("", 880, DARK), ("-narrow", 440, DARK), ("-light", 880, LIGHT), ("-narrow-light", 440, LIGHT)):
            made[f"{name}{suffix}.svg"] = fn(W, th)
        sources = [(f"{PHONE} and {LIGHT_MEDIA}", "-narrow-light"), (PHONE, "-narrow"), (LIGHT_MEDIA, "-light")]
        return ("<picture>" + "".join(f'<source media="{m}" srcset="assets/{name}{s}.svg">' for m, s in sources)
                + f'<img src="assets/{name}.svg" width="100%" alt="{escape(alt)}"></picture>')
    def title(key, label):
        return pic(f"h-{key}", lambda W, th: heading(label, W, th), label)
    def btn(key, label, ic, href):
        made[f"btn-{key}.svg"] = button(label, ic, DARK)
        made[f"btn-{key}-light.svg"] = button(label, ic, LIGHT)
        return (f'<a href="{escape(href)}"><picture>'
                f'<source media="{LIGHT_MEDIA}" srcset="assets/btn-{key}-light.svg">'
                f'<img src="assets/btn-{key}.svg" width="168" alt="{escape(label)}"></picture></a>')

    md = ["<!-- Generated by scripts/generate.py. Edit config.json, not this file. -->",
          pic("hero", lambda W, th: hero(cfg, W, th), f"{cfg['name']}: AI & ML Engineer in the making. Building with Generative AI. Python, C++, Azure.")]
    links = [(k, label, ic, url(cfg["links"].get(k, ""))) for k, label, ic in
             (("portfolio", "Portfolio", "globe"), ("resume", "Resume", "file"), ("linkedin", "LinkedIn", "link"),
              ("email", "Email", "mail"), ("leetcode", "LeetCode", "code"))]
    links = [l for l in links if l[3]]
    if links:
        md.append('<p align="center">' + " ".join(btn(*l) for l in links) + "</p>")
    md.append(f'<p align="center">{escape(cfg["intro"])}</p>')
    md.append(pic("developer", developer, "Animated illustration of a developer in headphones coding at a desk."))
    md += [title("about", "About"), pic("about", lambda W, th: about(cfg, W, th), " ".join(f"{k}: {v}" for k, v in cfg["about"].items()))]
    stack_alt = " ".join(f"{k}: {', '.join(v)}." for k, v in cfg["stack"].items())
    vals, _ = shares(d["languages"])
    radar_alt = "Share of public code, not skill level: " + (", ".join(f"{a} {pct(v)}" for a, v in zip(AXES, vals)) if d["languages"] else "awaiting first data run")
    md += [title("stack", "Tech stack"), pic("stack", lambda W, th: stack(cfg, W, th), stack_alt), pic("radar", lambda W, th: radar(d, W, th), radar_alt)]
    projects = [p for p in cfg["projects"] if p.get("name") and p.get("problem")]
    if projects:
        md.append(title("projects", "Projects"))
    for i, p in enumerate(projects, 1):
        repo, demo = url(p.get("repo", "")), url(p.get("demo", ""))
        c = pic(f"project-{i:02d}", lambda W, th, p=p, i=i: project(p, W, i, th), f"{p['name']}: {p['problem']} {p.get('result', '')}")
        md.append(f'<a href="{escape(repo or demo)}">{c}</a>' if repo or demo else c)
    total = f"{year_total(d['days']):,} contributions in the last 52 weeks" if d["days"] else "awaiting first data run"
    md += [title("activity", "Activity"),
           pic("city", lambda W, th: city(d, W, th), f"Isometric night skyline of weekly contributions: {total}."),
           pic("chart", lambda W, th: area(d, W, th), f"Monthly contribution chart: {total}."),
           pic("stats", lambda W, th: tiles(d, W, th), f"Contributions, public repositories and longest streak: {total}."),
           pic("footer", lambda W, th: footer(d, W, th), "Build. Break. Rebuild.")]
    for name, content in made.items():
        if len(content.encode()) > 200_000:
            raise SystemExit(f"{name} exceeds 200 KB")
        write(assets/name, content)
    for old in assets.glob("*.svg"):
        if old.name not in made:
            old.unlink()
    write(out/"README.md", "\n\n".join(md) + "\n")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", metavar="DIR", help="preview with FAKE data into DIR; never use for your profile")
    args = ap.parse_args()
    cfg = json.loads((ROOT/"config.json").read_text(encoding="utf-8"))
    if args.sample:
        out = Path(args.sample).resolve()
        if out == ROOT:
            raise SystemExit("--sample must not point at the repository")
        return build(cfg, sample(), out)
    cache = ROOT/"data"/"stats.json"
    d = json.loads(cache.read_text()) if cache.exists() else {"days": [], "languages": [], "repos": 0}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        try:
            new = json.loads(json.dumps(fetch(cfg["username"], token)))
            if not new["days"]:
                raise ValueError("GitHub returned no contribution days")
        except (Exception, SystemExit) as e:
            if not d["days"]:  # nothing to fall back on: fail loudly
                raise
            print(f"::warning::Data fetch failed, keeping the last good values: {e}")
        else:
            # the date moves only when the data does
            same = all(new[k] == d.get(k) for k in new)
            new["updated"] = d.get("updated") if same else dt.date.today().isoformat()
            d = new
            write(cache, json.dumps(d, separators=(",", ":")) + "\n")
            print(f"Fetched: {year_total(d['days'])} contributions, {d['repos']} repositories")
    elif os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("GITHUB_TOKEN is missing in the workflow")
    build(cfg, d, ROOT)

if __name__ == "__main__":
    main()
