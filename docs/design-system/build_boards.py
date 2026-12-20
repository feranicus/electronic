"""Build the Herkos design-system boards with FigCraft.

    python docs/design-system/build_boards.py

Writes herkos-design-system.json (FigCraft script), herkos-design-system.figcraft (editable source)
and one PNG per board into docs/design-system/. Token colours are read from
electronic/webapp/frontend/src/styles.css :root at build time, so the boards follow the stylesheet.
Manrope (the shipped body face) is not installed on the build machine, so Inter Variable stands in
for it on the boards; Space Grotesk is the real display face.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DISPLAY, BODY, MONO = "Space Grotesk", "Inter Variable", "DejaVu Sans Mono"

CSS = (HERE.parents[1] / "webapp/frontend/src/styles.css").read_text(encoding="utf-8")
ROOT = CSS[CSS.index(":root{"):CSS.index("\n}", CSS.index(":root{"))]  # first :root block, as tools/contrast_gate.mjs reads it
T = {k: v.upper() for k, v in re.findall(r"--([\w-]+)\s*:\s*(#[0-9A-Fa-f]{6})\b", ROOT)}
GRAD = {"type": "linearGradient", "stops": ["#4F46E5", "#7C3AED", "#C026D3"], "from": [0, 0], "to": [1, 1]}
SH = [{"type": "dropShadow", "color": "#0C14280D", "offset": [0, 1], "radius": 2},
      {"type": "dropShadow", "color": "#0C14280F", "offset": [0, 8], "radius": 24}]
SH_L = [{"type": "dropShadow", "color": "#0C14280F", "offset": [0, 2], "radius": 4},
        {"type": "dropShadow", "color": "#4F46E51A", "offset": [0, 18], "radius": 44}]
W = 1600

steps, _n = [], [0]


def ref(name):
    return {"$ref": name}


def node(kind, parent=None, name=None, w=None, h=None, text=None, **props):
    _n[0] += 1
    alias = f"n{_n[0]}"
    p = {"type": kind}
    if parent:
        p["parent"] = ref(parent)
    if name:
        p["name"] = name
    if w is not None:
        p["width"] = w
    if h is not None:
        p["height"] = h
    if text is not None:
        p["text"] = text
    if props:
        p["props"] = props
    steps.append({"command": "node.create", "as": alias, "params": p})
    return alias


def frame(parent, w=None, h=None, name=None, **props):
    if w is None:
        props.setdefault("sizingH", "hug")
    if h is None:
        props.setdefault("sizingV", "hug")
    return node("frame", parent, name, w, h, **props)


def row(parent, gap=16, **kw):
    kw.setdefault("fill", "none")
    return frame(parent, layout="horizontal", gap=gap, **kw)


def col(parent, gap=12, **kw):
    kw.setdefault("fill", "none")
    return frame(parent, layout="vertical", gap=gap, **kw)


def txt(parent, s, size=16, color=T["ink"], family=BODY, weight=400, width=None, **kw):
    props = dict(fontFamily=family, fontWeight=weight, fontSize=size, fills=[color], **kw)
    if width:
        props["textAutoResize"] = "height"
    return node("text", parent, None, width, None if not width else 20, s, **props)


def board(name, title, sub, x, y, h):
    f = node("frame", None, name, W, h, fill=T["navy"], layout="vertical", padding=72, gap=40, sizingV="hug")
    steps[-1]["params"].update(x=x, y=y)
    head = col(f, gap=10)
    txt(head, "HERKOS DESIGN SYSTEM", 13, T["teal"], BODY, 700, letterSpacing=2)
    txt(head, title, 52, T["ink"], DISPLAY, 700)
    txt(head, sub, 19, T["mut"], width=1300, lineHeight="150%")
    return f


def section(parent, label):
    s = col(parent, gap=18)
    txt(s, label.upper(), 12, T["mut"], BODY, 700, letterSpacing=1.2)
    return s


def lum(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def swatch(parent, token, note="", on=None):
    hexv = T[token]
    card = frame(parent, 228, None, layout="vertical", fill=T["card"], cornerRadius=14,
                 stroke=T["line"], strokeWeight=1, clip=True)
    chip = frame(card, 228, 96, fill=hexv, layout="vertical", padding=12, mainAlign="max")
    if on:
        fg = on
        txt(chip, f"Aa {ratio(fg, hexv):.1f}:1", 14, fg, BODY, 700)
    info = col(card, gap=3, padding=[12, 14, 14, 14])
    txt(info, f"--{token}", 14, T["ink"], MONO, 700)
    txt(info, hexv, 13, T["mut"], MONO)
    if note:
        txt(info, note, 12.5, T["body"], width=196, lineHeight="140%")
    if not on and hexv not in (T["navy"], T["navy2"], T["card"], T["line"], T["line2"]) and lum(hexv) < .5:
        txt(info, f"{ratio(hexv, T['card']):.1f}:1 on white", 12, T["mut"], BODY, 600)


def build():
    # ---------------- 01 Foundations / colour ----------------
    f = board("01-colour", "Colour",
              "A light theme, measured. Every text colour clears WCAG AA 4.5:1 on all three light surfaces "
              "(tools/contrast_gate.mjs blocks the ship otherwise). Indigo is reserved for one job: the fill of a button.",
              0, 0, 2050)
    s = section(f, "Surfaces and lines  (variable names are legacy: --navy is the light page)")
    r = row(s, 16)
    swatch(r, "navy", "Page canvas")
    swatch(r, "navy2", "Raised tint: chips, deck cards, summaries")
    swatch(r, "card", "Panel, input, card")
    swatch(r, "line", "Hairline borders, dividers")
    swatch(r, "line2", "Stronger edge: ghost button, toggles")
    s = section(f, "Text")
    r = row(s, 16)
    swatch(r, "ink", "Headings, values. Body text on phones (sunlight rule)")
    swatch(r, "body", "Default body copy on desktop")
    swatch(r, "mut", "Secondary copy, labels, meta")
    s = section(f, "Action  (reserved: solid --cta only on .btn, .tour, active language toggle)")
    r = row(s, 16)
    swatch(r, "cta", "Primary button fill", on="#FFFFFF")
    swatch(r, "cta-d", "Button hover / pressed", on="#FFFFFF")
    swatch(r, "cta-l", "Active nav pill, ghost hover, focus wash", on=T["cta"])
    s = section(f, "Accents")
    r = row(s, 16)
    swatch(r, "teal", "Links, kickers, eyebrows, general accent")
    swatch(r, "teal-l", "Teal tint", on=T["teal"])
    swatch(r, "purple", "Second accent: chat bubble, Perseus numbers", on="#FFFFFF")
    swatch(r, "purple-l", "Purple tint", on=T["purple"])
    swatch(r, "cyan-br", "Deck cyan. Dark or gradient surfaces only", on=T["d-canvas"])
    s = section(f, "Meaning  (text / fill / tint triads)")
    g = frame(s, None, None, layout="grid", gridColumns=3, gap=16, crossGap=16, fill="none")
    for fam, use in (("green", "Success, closed, OK"), ("gold", "Warning, stopped run, refusal, CTA tab"),
                     ("red", "Error, new risk, danger")):
        swatch(g, fam, f"Text on light. {use}")
        swatch(g, f"{fam}-f", "Fill: dark text on top", on=T["ink"])
        swatch(g, f"{fam}-l", "Notice background", on=T[fam])
    s = section(f, "Dark evidence blocks  (log stream, code, architecture map, demo hero only)")
    r = row(s, 16)
    swatch(r, "d-canvas", on=T["d-ink"])
    swatch(r, "d-surface", on=T["d-ink"])
    swatch(r, "d-line", on=T["d-ink"])
    swatch(r, "d-ink", on=T["d-canvas"])
    swatch(r, "d-mut", on=T["d-canvas"])
    s = section(f, "Brand gradient  --grad  135deg  #4F46E5 0% · #7C3AED 55% · #C026D3 100%")
    gr = frame(s, 1456, 120, fill=None, fills=[GRAD], cornerRadius=16, layout="horizontal",
               padding=28, crossAlign="center", gap=24)
    txt(gr, "Phone app chrome, login brand panel, menus, ContentGuard, icon. White text 6.29:1 at the indigo stop.",
        17, "#FFFFFF", BODY, 600)

    # ---------------- 02 Typography ----------------
    f = board("02-typography", "Typography",
              "Two families. Space Grotesk for h1-h3 and the wordmark, Manrope for everything else. "
              "Monospace marks identifiers and eyebrows. Sizes step with clamp() between phone and desktop.",
              1700, 0, 1720)
    s = section(f, "Families")
    r = row(s, 24)
    for fam, real, use in ((DISPLAY, "Space Grotesk 500/600/700", "h1, h2, h3, .brand, creed"),
                           (BODY, "Manrope 400-800", "body 16/1.6, UI, buttons, labels"),
                           (MONO, "ui-monospace / JetBrains Mono", "eyebrows, codes, passwords, files")):
        c = col(r, gap=8, fill=T["card"], cornerRadius=16, stroke=T["line"], strokeWeight=1, padding=28)
        steps[-1]["params"]["width"] = 469
        steps[-1]["params"]["props"]["sizingH"] = "fixed"
        txt(c, "Aa Gg 123", 56, T["ink"], fam, 700)
        txt(c, real, 16, T["ink"], BODY, 700)
        txt(c, use, 14, T["mut"])
    s = section(f, "Scale  (desktop value · phone value)")
    scale = [
        ("Hero h1", ".hero h1", "clamp(32px,6vw,60px) / 1.05 / 800", "See it. Fix it. Guard it.", DISPLAY, 60, 700, T["ink"], {}),
        ("Section h2", ".lp h2", "clamp(24px,3.6vw,36px) / 800", "Four decks out in two minutes", DISPLAY, 36, 700, T["ink"], {}),
        ("Page title", ".page-h", "26px / 800  ·  22px", "New assessment", DISPLAY, 26, 700, T["ink"], {}),
        ("Card title", ".dd h3, .demoside h3", "19-22px / 700", "Passive recon, zero packets", DISPLAY, 21, 700, T["ink"], {}),
        ("Lede", ".lede, .sub", "18px  ·  14.5px, --mut", "One company name in, priced business case out.", BODY, 18, 400, T["mut"], {}),
        ("Body", "body", "16px / 1.6, --body (ink on phones)", "Herkos looks at an organisation from an attacker's point of view.", BODY, 16, 400, T["body"], {}),
        ("Small", ".hint, .dt, table", "13-14px", "Last run 20 Dec 2026, 14:02", BODY, 13.5, 400, T["mut"], {}),
        ("Kicker", ".kick", "13px / 700 / caps / 2px, --teal", "Attacker's view", BODY, 13, 700, T["teal"], {"textCase": "upper", "letterSpacing": 2}),
        ("Label", ".label", "12px / 700 / caps / .05em, --mut", "Company or domain", BODY, 12, 700, T["mut"], {"textCase": "upper", "letterSpacing": 0.6}),
        ("Eyebrow", ".p-eyebrow, .rt", "mono 10.5px / 600 / caps / .16em", "Telco partner", MONO, 10.5, 600, T["teal"], {"textCase": "upper", "letterSpacing": 1.7}),
    ]
    tbl = col(s, gap=0, fill=T["card"], cornerRadius=16, stroke=T["line"], strokeWeight=1, clip=True)
    for i, (role, sel, spec, sample, fam, size, wt, colr, extra) in enumerate(scale):
        rr = row(tbl, 24, padding=[18, 28, 18, 28], crossAlign="center")
        steps[-1]["params"]["width"] = 1456
        steps[-1]["params"]["props"]["sizingH"] = "fixed"
        if i:
            steps[-1]["params"]["props"].update(stroke=T["line"], strokeSides=[1, 0, 0, 0], strokeWeight=1)
        meta = col(rr, gap=4)
        steps[-1]["params"]["width"] = 330
        steps[-1]["params"]["props"]["sizingH"] = "fixed"
        txt(meta, role, 15, T["ink"], BODY, 700)
        txt(meta, sel, 12.5, T["teal"], MONO)
        txt(meta, spec, 12.5, T["mut"])
        txt(rr, sample, size, colr, fam, wt, **extra)

    # ---------------- 03 Components ----------------
    f = board("03-components", "Components",
              "The shared kit in styles.css. Pills for actions, 12px radius for fields, 16px for panels. "
              "Amber means read this; red means it broke.",
              0, 2150, 1960)
    s = section(f, "Buttons  .btn")
    r = row(s, 16, crossAlign="center")

    def btn(parent, label, fill, color, stroke=None, sm=False, op=1, shadow=True):
        props = dict(fill=fill, cornerRadius=999, layout="horizontal", crossAlign="center",
                     padding=[8, 14, 8, 14] if sm else [12, 20, 12, 20], opacity=op)
        if stroke:
            props.update(stroke=stroke, strokeWeight=1.5)
        if shadow:
            props["effects"] = [{"type": "dropShadow", "color": "#4F46E538", "offset": [0, 2], "radius": 6}]
        b = frame(parent, **props)
        txt(b, label, 13 if sm else 15, color, BODY, 800)

    for lab, args in (("Primary", ("Run assessment", T["cta"], "#FFFFFF")),
                      ("Hover", ("Run assessment", T["cta-d"], "#FFFFFF")),
                      ("Ghost", ("See the demo", T["card"], T["ink"], T["line2"], False, 1, False)),
                      ("Gold", ("Book a call", T["gold-f"], "#3B2708")),
                      ("Small", ("Open", T["cta"], "#FFFFFF", None, True)),
                      ("Disabled", ("Run assessment", T["cta"], "#FFFFFF", None, False, .5, False)),
                      ("Stop", ("Stop", "#FFFFFF00", T["red"], "#F6C7D2", False, 1, False))):
        c = col(r, gap=8)
        btn(c, *args)
        txt(c, lab, 12, T["mut"], BODY, 600)

    s = section(f, "Fields  .input  .label")
    r = row(s, 32)
    for state, border, focus in (("Default", T["line"], False), ("Focus", T["cta"], True)):
        c = col(r, gap=6)
        txt(c, "COMPANY OR DOMAIN", 12, T["mut"], BODY, 700, letterSpacing=0.6)
        props = dict(fill=T["card"], cornerRadius=12, stroke=border, strokeWeight=1,
                     layout="horizontal", padding=[12, 14, 12, 14])
        if focus:
            props["effects"] = [{"type": "dropShadow", "color": "#4F46E529", "offset": [0, 0], "radius": 0, "spread": 3}]
        i = frame(c, 360, None, **props)
        txt(i, "alou.cv" if focus else "e.g. caixabank.es", 15, T["ink"] if focus else T["mut"])
        txt(c, state + (": 3px rgba(79,70,229,.16) ring" if focus else ""), 12, T["mut"], BODY, 600)
    c = col(r, gap=6)
    txt(c, "DOCUMENT LANGUAGE", 12, T["mut"], BODY, 700, letterSpacing=0.6)
    i = frame(c, 210, None, fill=T["card"], cornerRadius=12, stroke=T["line"], strokeWeight=1,
              layout="horizontal", padding=[12, 14, 12, 14], mainAlign="spaceBetween")
    txt(i, "English", 15, T["ink"])
    txt(i, "▾", 13, T["ink"])
    txt(c, "Select: CSS chevron, fixed 210px", 12, T["mut"], BODY, 600)

    s = section(f, "Notices  .ok  .warn  .err  .refused  .prog-notice")
    r = row(s, 16)
    for cls, fg, bg, bd, msg in (("ok", T["green"], T["green-l"], "#B7E4D3", "Saved. The account can sign in now."),
                                 ("warn", T["gold"], T["gold-l"], "#F5DFB4", "Run stopped. The server restarted; nothing was lost."),
                                 ("err", T["red"], T["red-l"], "#F6C7D2", "The request failed: 502 from the engine.")):
        b = frame(r, 470, None, fill=bg, stroke=bd, strokeWeight=1, cornerRadius=10,
                  layout="vertical", padding=[10, 12, 10, 12], gap=4)
        txt(b, "." + cls, 12, fg, MONO, 700)
        txt(b, msg, 14, fg, width=446)
    ref_ = frame(s, 1456, None, fill=T["gold-l"], stroke="#F5DFB4", strokeWeight=1, cornerRadius=12,
                 layout="vertical", padding=[14, 16, 14, 16], gap=6)
    txt(ref_, "Scope refused: no attributable estate", 15, T["gold"], BODY, 700)
    txt(ref_, ".refused is guidance, not an error: amber, with the reason, the next step and an operator override button.",
        14, T["body"], width=1420)

    s = section(f, "Tags, chips, pills")
    r = row(s, 12, crossAlign="center")
    for lab, fg, bg, bd in (("tag", T["teal"], T["navy2"], T["line"]), ("ok", T["green"], T["green-l"], T["green-f"]),
                            ("off", T["red"], T["red-l"], T["red-f"]), ("admin", T["cta"], T["cta-l"], T["cta"]),
                            ("muted", T["mut"], T["navy"], T["line"])):
        t_ = frame(r, fill=bg, stroke=bd, strokeWeight=1, cornerRadius=8, layout="horizontal", padding=[5, 10, 5, 10])
        txt(t_, lab, 12, fg, BODY, 700)
    for lab in ("NIS2", "Cyber Resilience Act", "EU AI Act"):
        c_ = frame(r, fill=T["navy2"], stroke=T["line"], strokeWeight=1, cornerRadius=999, layout="horizontal", padding=[6, 13, 6, 13])
        txt(c_, lab, 13, T["ink"])
    for lab, fg, bg, bd in (("live", "#0b6b51", "#10B9811F", "#0f9d76"), ("quiet", "#7a5207", "#F59E0B24", "#b4790a"),
                            ("SILENT", "#a11b1b", "#DC26261F", "#c62828")):
        p_ = frame(r, fill=bg, stroke=bd, strokeWeight=1, cornerRadius=999, layout="horizontal", padding=[2, 9, 2, 9])
        txt(p_, lab, 12, fg, BODY, 700)

    s = section(f, "Containers, progress, navigation")
    r = row(s, 24, crossAlign="min")
    p_ = col(r, gap=10, fill=T["card"], cornerRadius=16, stroke=T["line"], strokeWeight=1, padding=22, effects=SH)
    steps[-1]["params"]["width"] = 460
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    txt(p_, ".panel", 12, T["teal"], MONO, 700)
    txt(p_, "Mapping the estate", 14, T["ink"], BODY, 600)
    trk = frame(p_, 416, 8, fill=T["line"], cornerRadius=999, clip=True)
    frame(trk, 250, 8, fills=[{"type": "linearGradient", "stops": [T["teal"], T["purple"]], "from": [0, .5], "to": [1, .5]}],
          cornerRadius=999)
    txt(p_, "Phase 3 of 5 · 1:12 elapsed", 13, T["mut"], features={"tnum": True})
    lg = col(p_, gap=2, fill=T["d-canvas"], stroke=T["d-line"], strokeWeight=1, cornerRadius=12, padding=[12, 14, 12, 14])
    steps[-1]["params"]["width"] = 416
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    for ln in ("shodan: 41 services on AS37517", "ripestat: 3 prefixes owned", "enrich: 4 models, 38 s"):
        txt(lg, ln, 12.5, T["d-ink"], MONO)
    nv = col(r, gap=3, fill=T["card"], stroke=T["line"], strokeWeight=1, cornerRadius=16, padding=[18, 14, 18, 14])
    steps[-1]["params"]["width"] = 236
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    txt(nv, "❯ herkos", 20, T["ink"], DISPLAY, 700)
    for i, lab in enumerate(("Assess", "History", "Compliance", "White label")):
        a = frame(nv, 208, None, fill=T["cta-l"] if i == 0 else "none", cornerRadius=11, layout="horizontal",
                  padding=[11, 12, 11, 12])
        txt(a, lab, 14, T["cta"] if i == 0 else T["mut"], BODY, 600)
    tb = col(r, gap=10)
    bar = row(tb, 0, fill="#FFFFFFF0", stroke=T["line"], strokeWeight=1, cornerRadius=16, padding=[8, 8, 8, 8])
    for i, lab in enumerate(("Why", "Machine", "Secure", "Demo", "Open")):
        it = col(bar, gap=5, crossAlign="center", padding=[6, 10, 6, 10])
        last = lab == "Open"
        pill_fill = (T["gold-l"] if last else T["cta-l"]) if i in (0, 4) else "none"
        pil = frame(it, 46, 26, fill=pill_fill, cornerRadius=999, layout="horizontal", mainAlign="center", crossAlign="center")
        node("ellipse", pil, None, 16, 16, fill="none", stroke=T["gold"] if last else (T["cta"] if i == 0 else T["mut"]), strokeWeight=1.7)
        colr = T["gold"] if last else (T["cta"] if i == 0 else T["mut"])
        txt(it, lab.upper(), 10.5, colr, BODY, 700, letterSpacing=0.4)
    txt(tb, "Phone tab bar: Material 3 pill behind the active icon.\nLast tab is the CTA, always amber.", 12.5, T["mut"],
        width=380, lineHeight="145%")
    msgs = col(r, gap=8, fill=T["card"], stroke=T["line"], strokeWeight=1, cornerRadius=16, padding=16)
    steps[-1]["params"]["width"] = 300
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    me = frame(msgs, fill=T["purple"], cornerRadius=[14, 14, 4, 14], layout="horizontal", padding=[11, 14, 11, 14])
    txt(me, "Assess alou.cv", 14.5, "#FFFFFF", BODY, 600)
    bt = frame(msgs, 260, None, fill=T["navy2"], stroke=T["line"], strokeWeight=1, cornerRadius=[14, 14, 14, 4],
               layout="horizontal", padding=[11, 14, 11, 14])
    txt(bt, "Four decks are ready. Risk exposure: EUR 1.2M.", 14.5, T["ink"], width=232)

    # ---------------- 04 Shape, depth, layout, motion ----------------
    f = board("04-layout", "Shape, depth, layout, motion",
              "Rounded and soft, never sharp. Two shadows, one easing curve, one content width. "
              "Mobile rules are written down because each one was paid for by a bug on a real phone.",
              1700, 2150, 1960)
    s = section(f, "Radius")
    r = row(s, 20, crossAlign="max")
    for rad, use in ((5, "code"), (8, "tag, menu item"), (10, "notice"), (12, "input, small card"),
                     (14, "deck card, history row"), (16, "panel, card"), (20, "login card, map"), (999, "button, chip, pill")):
        c = col(r, gap=8, crossAlign="center")
        frame(c, 140, 96, fill=T["card"], stroke=T["line2"], strokeWeight=1.5, cornerRadius=min(rad, 48))
        txt(c, f"{rad}px", 15, T["ink"], BODY, 700)
        txt(c, use, 12, T["mut"])
    s = section(f, "Elevation")
    r = row(s, 40, padding=[10, 0, 30, 0])
    for name_, eff, use in (("--sh", SH, "Panels, scrolled header"), ("--sh-l", SH_L, "Login card, menus, phone mock")):
        c = col(r, gap=12)
        frame(c, 340, 150, fill=T["card"], cornerRadius=16, effects=eff)
        txt(c, name_, 15, T["ink"], MONO, 700)
        txt(c, use, 13, T["mut"])
    c = col(r, gap=12)
    b = frame(c, fill=T["cta"], cornerRadius=999, layout="horizontal", padding=[12, 20, 12, 20],
              effects=[{"type": "dropShadow", "color": "#4F46E54D", "offset": [0, 8], "radius": 22}])
    txt(b, "Run assessment", 15, "#FFFFFF", BODY, 800)
    txt(c, "Button lift on hover", 15, T["ink"], BODY, 700)
    txt(c, "translateY(-1px) + indigo glow", 13, T["mut"])
    s = section(f, "Layout and breakpoints")
    r = row(s, 24)
    for k, v, d in (("1180px", ".wrap max width", "padding 22px, 16px on phones"),
                    ("236px + 1fr", "Cabinet grid", "sidebar becomes a bottom bar under 720px"),
                    ("1150px", ".main max width", "padding 26/30, 16/14 on phones"),
                    ("auto-fit", "Card grids", "minmax(220-280px, 1fr), no extra breakpoint")):
        c = col(r, gap=6, fill=T["card"], stroke=T["line"], strokeWeight=1, cornerRadius=14, padding=20)
        steps[-1]["params"]["width"] = 346
        steps[-1]["params"]["props"]["sizingH"] = "fixed"
        txt(c, k, 26, T["purple"], DISPLAY, 700)
        txt(c, v, 15, T["ink"], BODY, 700)
        txt(c, d, 13, T["mut"], width=300)
    ruler = frame(s, 1456, 92, fill=T["card"], stroke=T["line"], strokeWeight=1, cornerRadius=14, layout="horizontal",
                  padding=[0, 0, 0, 0], clip=True)
    for bp, use, wdt in (("≤380", "tiny phone", 120), ("≤720", "PHONE: tab bar, gradient chrome, ink body, 16px inputs", 430),
                         ("≤860-920", "grids to 1 col, rail to chips", 280), ("≤1000", "header drops anchors", 220),
                         ("> 1000", "desktop", 406)):
        cell = col(ruler, gap=4, padding=[16, 16, 16, 16], fill=T["cta-l"] if bp == "≤720" else "none",
                   stroke=T["line"], strokeSides=[0, 1, 0, 0], strokeWeight=1)
        steps[-1]["params"]["width"] = wdt
        steps[-1]["params"]["props"].update(sizingH="fixed", sizingV="fill")
        txt(cell, bp, 17, T["cta"] if bp == "≤720" else T["ink"], DISPLAY, 700)
        txt(cell, use, 12.5, T["mut"], width=wdt - 32)
    s = section(f, "Motion and mobile rules")
    r = row(s, 24, crossAlign="min")
    c = col(r, gap=8, fill=T["card"], stroke=T["line"], strokeWeight=1, cornerRadius=14, padding=22)
    steps[-1]["params"]["width"] = 520
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    txt(c, "--ease  cubic-bezier(.2,.7,.2,1)", 16, T["ink"], MONO, 700)
    for ln in ("Controls .15-.2s · reveal .8s · progress .45s",
               "Every looping animation stops under prefers-reduced-motion",
               "Motion says alive (sheen, typing dots), never decorates text"):
        txt(c, "·  " + ln, 14, T["body"], width=476)
    c = col(r, gap=8, fill=T["card"], stroke=T["line"], strokeWeight=1, cornerRadius=14, padding=22)
    steps[-1]["params"]["width"] = 912
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    for ln in ("Inputs ≥16px on phones, or iOS zooms on focus",
               "Tap targets ≥44px; tab-bar items 52-64px",
               "100dvh, never 100vh; env(safe-area-inset-*) on every fixed bar",
               "Fixed bars take no space: pages pad by --tabbar + --sab + 24px",
               "A header row is arithmetic: measured in the longest language (tools/header_layout.mjs)",
               "Popovers inside sticky ancestors are portalled (MoreMenu)"):
        txt(c, "·  " + ln, 14, T["body"], width=868)

    # ---------------- 05 Brand ----------------
    f = board("05-brand", "Brand mark and chrome",
              "The chevron mark: a cyan ❯ and dot on the indigo-violet-magenta gradient. On phones the chrome "
              "becomes the gradient; on desktop it stays a light glass bar.",
              0, 4250, 1180)
    r = row(f, 48, crossAlign="center")
    ic = frame(r, 220, 220, fills=[GRAD], cornerRadius=41)
    steps.append({"command": "node.create", "params": {"type": "vector", "parent": ref(ic), "x": 0, "y": 0,
                  "path": "M80 60 L123 110 L80 160", "props": {"fill": "none", "stroke": T["cyan-br"], "strokeWeight": 20,
                                                                "strokeCap": "round", "strokeJoin": "round", "absolute": True}}})
    steps.append({"command": "node.create", "params": {"type": "ellipse", "parent": ref(ic), "x": 140, "y": 99,
                  "width": 22, "height": 22, "props": {"fill": T["cyan-br"], "absolute": True}}})
    c = col(r, gap=18)
    wm = row(c, 10, crossAlign="center")
    txt(wm, "❯", 44, T["cta"], BODY, 800)
    txt(wm, "herkos", 44, T["ink"], DISPLAY, 700)
    txt(c, "Wordmark: lowercase, Space Grotesk 800 (700 on boards). Chevron: indigo on light, cyan on the gradient.",
        15, T["mut"], width=620)
    wm2 = row(c, 10, crossAlign="center", fills=[GRAD], cornerRadius=14, padding=[14, 22, 14, 22])
    txt(wm2, "❯", 26, T["cyan-br"], BODY, 800)
    txt(wm2, "herkos", 26, "#FFFFFF", DISPLAY, 700)
    c = col(r, gap=10)
    for k, v in (("theme-color", "#4F46E5"), ("PWA splash", "#F6F8FC"), ("icon.svg", "512, rx 96"),
                 ("Tagline", "See it. Fix it. Guard it.")):
        rr = row(c, 12)
        txt(rr, k, 14, T["mut"], BODY, 600)
        txt(rr, v, 14, T["ink"], MONO, 700)
    s = section(f, "Header: desktop glass bar vs phone gradient chrome")
    r = row(s, 32, crossAlign="min")
    d = row(r, 18, fill="#FFFFFFEB", stroke=T["line"], strokeWeight=1, cornerRadius=14, padding=[14, 22, 14, 22],
            crossAlign="center", effects=SH)
    steps[-1]["params"]["width"] = 960
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    txt(d, "❯ herkos", 20, T["ink"], DISPLAY, 700)
    frame(d, 10, 10, fill="none", sizingH="fill")
    for lab in ("Why it works", "The machine", "Security"):
        txt(d, lab, 13.5, T["body"], BODY, 600)
    btn_ = frame(d, fill=T["card"], stroke=T["line2"], strokeWeight=1.5, cornerRadius=999, layout="horizontal", padding=[8, 14, 8, 14])
    txt(btn_, "Demo", 13, T["ink"], BODY, 800)
    btn_ = frame(d, fill=T["cta"], cornerRadius=999, layout="horizontal", padding=[8, 14, 8, 14])
    txt(btn_, "Open", 13, "#FFFFFF", BODY, 800)
    ph = row(r, 8, fills=[GRAD], cornerRadius=14, padding=[12, 14, 12, 14], crossAlign="center")
    steps[-1]["params"]["width"] = 360
    steps[-1]["params"]["props"]["sizingH"] = "fixed"
    txt(ph, "❯", 18, T["cyan-br"], BODY, 800)
    txt(ph, "herkos", 18, "#FFFFFF", DISPLAY, 700)
    frame(ph, 10, 10, fill="none", sizingH="fill")
    for lab in ("EN ▾", "More"):
        p2 = frame(ph, fill="#FFFFFF29", stroke="#FFFFFF6B", strokeWeight=1, cornerRadius=999, layout="horizontal", padding=[7, 11, 7, 11])
        txt(p2, lab, 12.5, "#FFFFFF", BODY, 700)
    txt(s, "Phone (360px): section anchors and header CTA drop out; the tab bar carries them. "
           "Controls on the gradient become translucent white pills.", 13, T["mut"], width=1300)


def main():
    build()
    script = HERE / "herkos-design-system.json"
    out = HERE / "herkos-design-system.figcraft"
    script.write_text(json.dumps(steps, indent=1), encoding="utf-8")
    r = subprocess.run(["figcraft-cli", "run", str(script), "--out", str(out)], capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-2000:], r.stderr[-2000:])
        sys.exit(1)
    subprocess.run(["figcraft-cli", "export", str(out), "-o", str(HERE), "--scale", "1"], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
