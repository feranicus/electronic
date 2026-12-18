#!/usr/bin/env python3
"""proteus.py — White Label: turn a partner's own PowerPoint into a theme for our artifacts.

Named for the god who takes any form while remaining the same substance, which is exactly the
contract: the findings, the arithmetic and the methodology are ours and unchanged; only the surface
becomes the partner's. Perseus Shield sits over shield.py the same way.

WHAT IS DETERMINISTIC AND WHAT IS JUDGEMENT — read this before adding a model anywhere.
-------------------------------------------------------------------------------------
A .pptx is a ZIP of XML. The partner's exact brand colours are already IN the file:
    ppt/theme/theme1.xml   <a:clrScheme>  dk1 lt1 dk2 lt2 accent1..6 hlink folHlink
                           <a:fontScheme> majorFont/minorFont -> <a:latin typeface="...">
    ppt/media/*            every image the deck ships, logo included
    docProps/core.xml      the company that authored it
Extracting those is exact, free and instant. Asking a model to GUESS hex codes off a deck would be
slower, cost money, hallucinate a shade, and give a different answer on every upload — the same
mistake as the phantom `deepseek-v4-flash` model id, one layer up. So there is NO model in extract().

The panel earns its place on the questions parsing cannot answer, and only those:
    * which of six accents is the BRAND colour and which are decoration
    * which file in ppt/media is the LOGO rather than a stock photo or an icon
    * is the house style light or dark
    * what should the wordmark say
`judge()` asks four vendors, takes a quorum, and falls back to a deterministic heuristic when the
endpoint is unavailable — an upload must never fail because an inference account hit its quota.

AND THREE RAILS NO MODEL GETS A VOTE ON (build_theme):
  1. CONTRAST. Every foreground/background pair we actually render is measured against WCAG 2.x.
     If a partner's brand is pale gold, white text on it is unreadable and EVERY deck we ship for
     them is unreadable. The ink flips to whichever of black/white passes; if neither does, the
     colour is refused as a background and kept as an accent only. Measured, never assumed.
  2. THE LUMINANCE RAMP, which is the part that is easy to get wrong. Our layouts do not use one
     brand colour, they use a triple — `teal` is a LIGHT accent that carries dark text and sits on
     dark fills, `tealDark` is a dark fill that carries light text. Swapping a partner's navy
     straight into `teal` would invert every one of those relationships at once. So the partner's
     brand is placed at the stop matching ITS OWN luminance and the other two stops are derived by
     tinting toward white / shading toward black to hit our reference luminances. Every existing
     contrast relationship then holds by construction, and rail 1 verifies it rather than hoping.
  3. SEVERITY COLOURS ARE ENUMS, NOT BRAND. crit/high/med/low are read by the builders for grouping
     and by every reader as meaning. A partner whose brand is red does not get green criticals.
     Same doctrine as "never translate ENUM/LOOKUP keys" — the i18n rule that made findings vanish.

Usage:
    python3 proteus.py extract <deck.pptx> [--logo logo.png] [--out theme.json] [--no-panel]
    python3 proteus.py show <theme.json>
"""
import base64
import hashlib
import json
import os
import re
import struct
import sys
import time
import xml.etree.ElementTree as ET
import zipfile

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CP = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
DC = "{http://purl.org/dc/elements/1.1/}"

MAX_UPLOAD = int(os.environ.get("BRAND_MAX_UPLOAD", 25 * 1024 * 1024))   # 25 MB
# THE LOGO IS EMBEDDED ONCE PER SLIDE, NOT ONCE PER DECK. Measured: pptxgenjs writes a separate
# ppt/media entry for every addImage call, so an 18-slide deck carries 18 copies. A 263 KB logo
# turned a 498 KB deck into 5.2 MB. The first cap here was 4 MB, which would have produced a 72 MB
# artifact that no partner could email and no reader could open — and nothing would have said why.
# 150 KB is generous for a mark rendered ~2 inches wide (600 px at 300 DPI is ample).
MAX_LOGO_BYTES = int(os.environ.get("BRAND_MAX_LOGO", 150 * 1024))
MAX_LOGO_PX = 8000            # a declared dimension beyond this is a decompression bomb, not a logo
MIN_LOGO_PX = 24              # smaller than this is a bullet glyph or a spacer, not a logo

# Our own reference ramp. The three stops the builders use, and the luminances a partner's ramp is
# rebuilt to hit. Read from here rather than restated in brand.js: one home.
REF = {"light": "22D3EE", "mid": "7C3AED", "dark": "4F46E5"}
# THE LUMINANCE TARGETS ARE NOT THE HOUSE COLOURS (18 Dec 2026). REF above is WHICH values in the
# builders are brand surfaces (brand.js maps by value, so it must equal the builders' defaults, and
# those moved from the old teal ramp to the S4Biz cyan / violet / indigo). The luminances a
# partner's colours are pushed to are a LAYOUT property: every builder's text-on-fill pairing was
# tuned against the original ramp, so derivation keeps targeting it. Changing the house colours
# must not quietly change every partner's deck.
LUM_REF = {"light": "00D7BD", "mid": "00A49A", "dark": "0C544E"}

POWERED_BY = os.environ.get("BRAND_POWERED_BY", "Powered by herkos.net")

# WHO AUTHORED A FILE IS NOT WHO OWNS THE BRAND. Measured on real uploads: the first two templates
# tested reported `cp:lastModifiedBy` as "PptxGenJS" and "Steve Canny" — a rendering library and the
# author of python-pptx. Either would have gone onto a partner's title slide. Metadata is a
# SUGGESTION for the form, never a value we put in front of a customer unconfirmed.
_TOOL_AUTHORS = re.compile(
    r"^(pptxgenjs|python-pptx|steve canny|microsoft (office|powerpoint)( user)?|user|admin|"
    r"apache poi|libreoffice|openoffice|google|canva|slidesgo|windows user|autor|author)$", re.I)

# The stock Office palettes. A template still on one of these has no brand colour to find, which is
# a legitimate and common outcome for a deck somebody started from File > New. Saying so is far more
# useful than confidently theming a partner's reports in Microsoft's blue.
_OFFICE_DEFAULT_ACCENTS = {
    ("4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47"),   # Office 2013+
    ("4F81BD", "C0504D", "9BBB59", "8064A2", "4BACC6", "F79646"),   # Office 2007-2010
    ("5B9BD5", "ED7D31", "A5A5A5", "FFC000", "4472C4", "70AD47"),   # Office 2013 variant
}


def _clean_name(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if not s or _TOOL_AUTHORS.match(s) or len(s) < 2:
        return ""
    return s[:80]


def is_stock_palette(colors):
    accents = tuple((colors or {}).get("accent%d" % i, "") for i in range(1, 7))
    return accents in _OFFICE_DEFAULT_ACCENTS


def _ms(t0):
    return int((time.time() - t0) * 1000)


# --------------------------------------------------------------------------- what counts as a brand
# THE ASSUMPTION THAT WAS WRONG, and it cost a partner a deck in Microsoft's default blue.
# The first version read ONLY ppt/theme/theme1.xml, because that is where a brand lives in a deck
# authored FROM a corporate PowerPoint template. It is NOT where it lives in a deck produced by a
# GENERATOR — pptxgenjs, python-pptx, a Canva or Figma or Google Slides export — which leaves the
# stock Office theme untouched and paints every shape with an explicit <a:srgbClr>. Measured on the
# operator's own S4biz brief: theme accents were the Office 2013 defaults to the letter, while the
# slides carried #22D3EE cyan 77 times, #8B5CF6 violet 62 and #4F46E5 indigo 41.
# That shape is not an edge case. It is what every design-led company's deck looks like.
BRAND_MIN_CHROMA = float(os.environ.get("BRAND_MIN_CHROMA", "0.35"))
BRAND_LUM_LO, BRAND_LUM_HI = 0.05, 0.85

# A SURFACE IS NOT AN ACCENT, and asking one question of both is what produced the dark teal.
# is_brandable() rejects anything below BRAND_LUM_LO, which is correct for "is this the company's
# colour" and wrong for "what does the company put behind white text". So S4biz's own #2B3042 (57
# uses) was never collected, the dark fill was synthesised by pushing their cyan down to OUR
# reference luminance, and the result — #0D525D — differs from the RETIRED cybergod dark #0C544E by
# (1, -2, 15). A branded deck therefore looked like an unbranded one, in the colour that covers most
# of it: 182 uses of the synthesised teal against 58 of the real cyan.
# CHROMA IS THE DISCRIMINATOR HERE TOO. Plain black and #1A1A1A are text, not surfaces, and they
# have zero chroma; a brand's dark ground is nearly always tinted (#2B3042 is 0.35, #0C1233 is 0.77).
# 0.08, not 0.12: at 0.12 the S4biz indigo #4F46E5 (luminance 0.117) qualified as a "surface". It is
# a bright accent and calling it one would have been a confident wrong label even though the ranking
# happened to pick the right colour anyway. The real grounds measure 0.008 to 0.030.
SURFACE_LUM_MAX = 0.08
SURFACE_MIN_CHROMA = 0.20


def is_surface(h):
    """A dark ground the partner actually paints with, as opposed to body text."""
    if not _hex(h):
        return False
    return luminance(h) <= SURFACE_LUM_MAX and chroma(h) >= SURFACE_MIN_CHROMA


def chroma(h):
    """HSV saturation. The discriminator between a BRAND colour and the furniture.

    Measured on the same file: the single most-used colour was #C7CDDA (89 times) — a pale grey-blue
    used for body text and hairlines. Ranking by frequency alone would have made THAT the brand.
    Greys have near-zero chroma; #22D3EE has 0.86.
    """
    r, g, b = _rgb(h)
    mx = max(r, g, b)
    return 0.0 if not mx else (mx - min(r, g, b)) / float(mx)


# FONTS HAVE THE SAME PROBLEM AS COLOURS, and a different honest answer.
# A stock theme carries the stock font scheme, so "Calibri Light / Calibri" was presented to the
# operator as "read from your template" when it is simply Microsoft's default. And the S4biz brief's
# SHAPES use Arial / Arial Black / Consolas — the generator's fallbacks, not a brand typeface. So
# harvesting harder does not help here: that file contains NO brand typography, and the honest
# result is to keep our own fonts and say so, rather than dress a system font up as the partner's.
_GENERIC_FACES = {
    "calibri", "calibri light", "cambria", "arial", "arial black", "helvetica", "helvetica neue",
    "times new roman", "times", "verdana", "tahoma", "segoe ui", "segoe ui light", "courier new",
    "consolas", "georgia", "trebuchet ms", "sans-serif", "serif", "monospace", "roboto", "open sans",
}


def is_distinctive_face(name):
    """A typeface a company chose, as opposed to whatever the tool defaulted to."""
    n = re.sub(r"\s+", " ", str(name or "")).strip().lower()
    if not n or n.startswith("+"):          # +mn-lt / +mj-lt are theme references, not faces
        return False
    return n not in _GENERIC_FACES


def is_brandable(h):
    """Could a company plausibly call this its colour? Chroma AND a mid luminance band.

    The luminance floor is what rejects the near-black page backgrounds (#14161F, #1B1F2C, #2B3042)
    which are numerous and saturated enough to pass a chroma test on their own.
    """
    if not _hex(h):
        return False
    return chroma(h) >= BRAND_MIN_CHROMA and BRAND_LUM_LO <= luminance(h) <= BRAND_LUM_HI


# --------------------------------------------------------------------------- colour arithmetic
def _hex(s):
    s = (s or "").strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return s if re.fullmatch(r"[0-9A-F]{6}", s or "") else None


def _rgb(h):
    h = _hex(h) or "000000"
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def luminance(h):
    """WCAG 2.x relative luminance. The one number every rail here is built on."""
    def ch(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def ink_for(bg, dark="1A1A1A", light="FFFFFF"):
    """The readable ink for this background, MEASURED. Never 'white on the brand colour'."""
    return dark if contrast(bg, dark) >= contrast(bg, light) else light


def _mix(h, target, t):
    r, g, b = _rgb(h)
    tr, tg, tb = _rgb(target)
    return "%02X%02X%02X" % (round(r + (tr - r) * t), round(g + (tg - g) * t), round(b + (tb - b) * t))


def _to_luminance(h, want, toward):
    """Tint/shade `h` toward `toward` until its luminance reaches `want`.

    Mixing moves every channel linearly toward the target, so luminance is MONOTONIC in the mix
    fraction — which is what makes a binary search correct here. A fixed step (`lighten by 20%`)
    is not: luminance is a 2.4-power curve, so the same step lands somewhere different depending
    on where you start, and that is how a "lighter" shade comes out darker than the one below it.
    Best-effort if the target is unreachable (already lighter than `want` while tinting to white),
    because clamping to the endpoint is still ordered correctly.
    """
    up = luminance(toward) > luminance(h)
    lo, hi = 0.0, 1.0
    best, bestd = _hex(h), abs(luminance(h) - want)
    for _ in range(20):
        mid = (lo + hi) / 2.0
        c = _mix(h, toward, mid)
        lc = luminance(c)
        d = abs(lc - want)
        if d < bestd:
            best, bestd = c, d
        if (lc < want) == up:      # still short of the target in the direction we are moving
            lo = mid
        else:
            hi = mid
    return best


def ramp(brand):
    """Place the partner's brand at the stop matching its own luminance and derive the other two.

    THIS IS THE FUNCTION THAT KEEPS THE LAYOUTS READABLE. `teal` in our builders is a light accent
    that carries DARK text; `tealDark` is a dark fill that carries LIGHT text. A partner's navy
    dropped into `teal` would put dark text on a dark fill on every slide at once.
    """
    want = {k: luminance(v) for k, v in LUM_REF.items()}
    lb = luminance(brand)
    # Which of our three stops is this colour closest to? That is where it belongs.
    slot = min(want, key=lambda k: abs(want[k] - lb))
    out = {slot: _hex(brand)}
    for k in ("light", "mid", "dark"):
        if k == slot:
            continue
        toward = "FFFFFF" if want[k] > lb else "000000"
        out[k] = _to_luminance(brand, want[k], toward)
    return out


def family(brand, f=None, overrides=None):
    """The three stops, taken from the FILE wherever the file supplies them.

    ramp() is arithmetic: one hue pushed to three luminances. That is the right answer only when the
    file offers nothing else, and on a design-led deck it usually does. The S4biz brief carries
    #22D3EE (77 uses), #8B5CF6 (62) and #4F46E5 (41) — a real three-colour family that was extracted,
    named in the heuristic as `secondary`, and then thrown away because build_theme only ever read
    `brand`. Meanwhile the large dark surfaces came from ramp and looked like our old palette.

    THE ASSIGNMENT IS MUTUAL-NEAREST, not a ranking. A candidate takes a slot only when that slot is
    the one its OWN luminance is closest to, so a bright accent can never be forced into the dark
    fill just because the dark fill happened to be free. Anything the file does not supply is still
    derived, so the result is always a complete, ordered, readable ramp.

    Returns (stops, why) where `why` records, per stop, where the colour came from. That provenance
    is shown to the partner and is the difference between "we read your deck" and "trust us".
    """
    stops = ramp(brand)
    want = {k: luminance(v) for k, v in LUM_REF.items()}
    brand_slot = min(want, key=lambda k: abs(want[k] - luminance(brand)))
    why = {k: ("derived from your primary colour" if k != brand_slot else "your primary colour")
           for k in stops}

    used = [(u.get("hex"), u.get("n", 0)) for u in ((f or {}).get("used") or [])]
    taken = {_hex(brand)}
    for hexv, n in used:
        h = _hex(hexv)
        if not h or h in taken or not is_brandable(h):
            continue
        slot = min(want, key=lambda k: abs(want[k] - luminance(h)))
        if slot == brand_slot or why[slot] != "derived from your primary colour":
            continue                                  # already spoken for
        stops[slot] = h
        why[slot] = "used %d times in your deck" % n
        taken.add(h)

    # The dark fill is the biggest painted area in every layout, so it is the one stop worth taking
    # from the partner's own surfaces rather than from an accent. Skipped when the brand colour is
    # ITSELF dark: overwriting it would mean the primary never appears at full strength anywhere.
    surf = [(s.get("hex"), s.get("n", 0)) for s in ((f or {}).get("surfaces") or [])]
    if surf and brand_slot != "dark":
        h, n = surf[0]
        if _hex(h):
            stops["dark"] = _hex(h)
            why["dark"] = "your own dark surface, used %d times" % n

    # ORDER IS THE INVARIANT. `light` carries dark text and `dark` carries light text in every
    # builder, so a family that arrives out of order would put dark text on a dark fill across whole
    # decks at once. Checked BEFORE the hand-set values, because what is being validated here is the
    # machine's reading of the file. A human who types three colours is asserting a fact and is not
    # overruled — build_theme measures the contrast of whatever they chose and warns.
    if not (luminance(stops["light"]) > luminance(stops["mid"]) > luminance(stops["dark"])):
        stops = ramp(brand)
        why = {k: "derived: your deck's colours do not form a light-to-dark ramp" for k in stops}
        why[brand_slot] = "your primary colour"

    for k, key in (("light", "brandLight"), ("mid", "brandMid"), ("dark", "brandDark")):
        v = _hex((overrides or {}).get(key))
        if v:
            stops[k] = v
            why[k] = "set by hand"
    return stops, why


# --------------------------------------------------------------------------- image sniffing
def image_info(blob):
    """(kind, width, height) from the HEADER only, or (None, 0, 0).

    NO Pillow, deliberately: adding an image-decoding library to accept an image is a large new
    attack surface for a small job, and every dependency here is one Trivy will report on forever.
    Reading the header answers the two questions that matter — is this really the image type it
    claims, and are its declared dimensions sane — WITHOUT decoding attacker-supplied pixels.
    SVG is refused outright by the caller: it is a script and XXE vector, and it would be inlined
    into the animated HTML artifacts.
    """
    try:
        if blob[:8] == b"\x89PNG\r\n\x1a\n" and blob[12:16] == b"IHDR":
            w, h = struct.unpack(">II", blob[16:24])
            return ("png", w, h)
        if blob[:3] == b"\xff\xd8\xff":
            i = 2
            while i + 9 < len(blob):
                if blob[i] != 0xFF:
                    i += 1
                    continue
                m = blob[i + 1]
                if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", blob[i + 2:i + 4])[0]
                if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB,
                         0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", blob[i + 5:i + 9])
                    return ("jpeg", w, h)
                i += 2 + seg
            return (None, 0, 0)
        if blob[:6] in (b"GIF87a", b"GIF89a"):
            w, h = struct.unpack("<HH", blob[6:10])
            return ("gif", w, h)
        if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
            if blob[12:16] == b"VP8X":
                w = int.from_bytes(blob[24:27], "little") + 1
                h = int.from_bytes(blob[27:30], "little") + 1
                return ("webp", w, h)
            return ("webp", 0, 0)     # plain VP8/VP8L: accepted, dimensions unknown
    except Exception:
        pass
    return (None, 0, 0)


def logo_ok(blob):
    """(ok, reason, meta). Fails CLOSED: anything we cannot positively identify is refused."""
    if not blob:
        return (False, "empty file", {})
    if len(blob) > MAX_LOGO_BYTES:
        return (False, "larger than %d KB" % (MAX_LOGO_BYTES // 1024), {})
    head = blob[:400].lstrip()
    if head[:5].lower() == b"<?xml" or b"<svg" in head.lower():
        return (False, "SVG is not accepted: it can carry script and external entities, and the "
                       "logo is inlined into the HTML report. Export it as PNG.", {})
    kind, w, h = image_info(blob)
    if not kind:
        return (False, "not a PNG, JPEG, GIF or WebP image", {})
    if w > MAX_LOGO_PX or h > MAX_LOGO_PX:
        return (False, "declared size %dx%d is implausible for a logo" % (w, h), {})
    if kind != "webp" and (w < MIN_LOGO_PX or h < MIN_LOGO_PX):
        return (False, "only %dx%d — too small to be a logo" % (w, h), {})
    return (True, "", {"kind": kind, "w": w, "h": h, "bytes": len(blob)})


# --------------------------------------------------------------------------- extraction
def _clr(node):
    """A DrawingML colour slot. dk1/lt1 are usually sysClr, whose real value is @lastClr."""
    if node is None:
        return None
    s = node.find(A + "srgbClr")
    if s is not None:
        return _hex(s.get("val"))
    y = node.find(A + "sysClr")
    if y is not None:
        return _hex(y.get("lastClr")) or ("FFFFFF" if "window" == (y.get("val") or "") else None)
    return None


def extract(path_or_bytes):
    """Every fact the file states about itself. No judgement, no model, no network."""
    data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else \
        open(path_or_bytes, "rb").read()
    if len(data) > MAX_UPLOAD:
        raise ValueError("file is larger than %d MB" % (MAX_UPLOAD // (1024 * 1024)))
    import io
    try:
        z = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except Exception:
        raise ValueError("not a .pptx/.potx file (it is not a valid Office package)")
    names = set(z.namelist())
    if not any(n.startswith("ppt/") for n in names):
        raise ValueError("this is not a PowerPoint file (no ppt/ part inside)")

    # ZIP BOMB GUARD. The upload cap is on the COMPRESSED file; a 25 MB zip can declare a 10 GB
    # member, and z.read() would happily try to allocate it. Office parts are small — a theme is a
    # few KB and the largest legitimate media is a photograph — so a declared total this far above
    # any real deck is an attack, not a template. Checked BEFORE any member is read.
    total = sum(i.file_size for i in z.infolist())
    if total > 500 * 1024 * 1024:
        raise ValueError("the file declares %d MB of content when uncompressed, which is not a "
                         "presentation" % (total // (1024 * 1024)))
    for i in z.infolist():
        if i.file_size > 80 * 1024 * 1024:
            raise ValueError("a part inside the file (%s) declares %d MB — refused"
                             % (i.filename[:60], i.file_size // (1024 * 1024)))

    out = {"colors": {}, "fonts": {}, "media": [], "company": "", "title": "",
           "sizes": {}, "sha256": hashlib.sha256(bytes(data)).hexdigest()[:16]}

    # ---- theme: colours + fonts
    themes = sorted(n for n in names if re.fullmatch(r"ppt/theme/theme\d+\.xml", n))
    if themes:
        try:
            root = ET.fromstring(z.read(themes[0]))
            cs = root.find(".//" + A + "clrScheme")
            if cs is not None:
                for slot in ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3",
                             "accent4", "accent5", "accent6", "hlink", "folHlink"):
                    v = _clr(cs.find(A + slot))
                    if v:
                        out["colors"][slot] = v
            fs = root.find(".//" + A + "fontScheme")
            if fs is not None:
                for which, key in (("majorFont", "major"), ("minorFont", "minor")):
                    n = fs.find(A + which)
                    lat = n.find(A + "latin") if n is not None else None
                    if lat is not None and lat.get("typeface"):
                        out["fonts"][key] = lat.get("typeface")
        except Exception as e:
            out.setdefault("warnings", []).append("theme unreadable: %r" % (e,))

    # ---- who authored it
    # `<Company>` in app.xml is the only field that MEANS the organisation. cp:lastModifiedBy and
    # dc:creator mean "whoever or whatever last saved it", which on the two real templates tested
    # here was "PptxGenJS" and "Steve Canny" (a rendering library, and the author of python-pptx).
    # Both are offered only as a SUGGESTION for the form; _clean_name drops the known tool names.
    if "docProps/app.xml" in names:
        try:
            app = ET.fromstring(z.read("docProps/app.xml"))
            for el in app.iter():
                if el.tag.endswith("}Company") and (el.text or "").strip():
                    out["company"] = _clean_name(el.text)
        except Exception:
            pass
    if "docProps/core.xml" in names:
        try:
            core = ET.fromstring(z.read("docProps/core.xml"))
            out["title"] = _clean_name(core.findtext(DC + "title"))
            out["author_hint"] = _clean_name(core.findtext(DC + "creator")) or \
                _clean_name(core.findtext(CP + "lastModifiedBy"))
        except Exception:
            pass
    out.setdefault("company", "")

    # ---- media, ranked by WHERE it is referenced.
    # An image on the slide MASTER appears on every slide, which is what a logo does. One on a
    # single slide is a screenshot. This ranking is the whole reason we do not need a model to
    # find the logo in the common case.
    refs = {}
    for n in names:
        if not n.endswith(".rels"):
            continue
        try:
            rr = ET.fromstring(z.read(n))
        except Exception:
            continue
        where = ("master" if "slideMaster" in n else
                 "layout" if "slideLayout" in n else
                 "slide1" if re.search(r"slides/_rels/slide1\.xml", n) else
                 "slide" if "slides" in n else "other")
        for rel in rr.findall(R + "Relationship"):
            t = (rel.get("Target") or "").replace("\\", "/")
            if "media/" not in t:
                continue
            key = "ppt/media/" + t.rsplit("media/", 1)[1]
            e = refs.setdefault(key, {"master": 0, "layout": 0, "slide1": 0, "slide": 0, "other": 0})
            e[where] = e.get(where, 0) + 1

    for name in sorted(n for n in names if n.startswith("ppt/media/")):
        try:
            blob = z.read(name)
        except Exception:
            continue
        kind, w, h = image_info(blob)
        if not kind:
            continue                                   # emf/wmf/video/audio: not a usable logo
        r = refs.get(name, {})
        score = (r.get("master", 0) * 100) + (r.get("layout", 0) * 20) + (r.get("slide1", 0) * 30)
        out["media"].append({
            "name": name, "kind": kind, "w": w, "h": h, "bytes": len(blob), "score": score,
            "on_master": bool(r.get("master")), "on_layouts": r.get("layout", 0),
            "on_title_slide": bool(r.get("slide1")),
            "aspect": round((w / h), 2) if (w and h) else None,
            "sha": hashlib.sha256(blob).hexdigest()[:12],
        })
    out["media"].sort(key=lambda m: (-m["score"], m["name"]))

    # WHERE THE BRAND ACTUALLY IS on a generated deck: the shapes, not the theme. Counted across
    # slides, layouts and masters, filtered to colours a company could plausibly call its own, and
    # ranked by how often the deck uses them. This is the evidence the panel was never shown.
    import collections
    _cnt = collections.Counter()
    for n in names:
        if re.match(r"ppt/(slides|slideLayouts|slideMasters)/[^/]+\.xml$", n):
            try:
                blob = z.read(n).decode("utf-8", "replace")
            except Exception:
                continue
            _cnt.update(x.upper() for x in re.findall(r'srgbClr val="([0-9A-Fa-f]{6})"', blob))
    out["used"] = [{"hex": h, "n": n} for h, n in _cnt.most_common() if is_brandable(h)][:12]
    out["surfaces"] = [{"hex": h, "n": n} for h, n in _cnt.most_common() if is_surface(h)][:6]
    out["used_all"] = sum(_cnt.values())

    _fnt = collections.Counter()
    for n in names:
        if re.match(r"ppt/(slides|slideLayouts|slideMasters)/[^/]+\.xml$", n):
            try:
                _fnt.update(re.findall(r'typeface="([^"]+)"',
                                       z.read(n).decode("utf-8", "replace")))
            except Exception:
                continue
    out["used_fonts"] = [{"face": f, "n": k} for f, k in _fnt.most_common()
                         if is_distinctive_face(f)][:6]

    if "ppt/presentation.xml" in names:
        try:
            p = ET.fromstring(z.read("ppt/presentation.xml"))
            sz = p.find(A + "sldSz")
            if sz is not None:
                out["sizes"] = {"cx": int(sz.get("cx") or 0), "cy": int(sz.get("cy") or 0)}
        except Exception:
            pass
    out["slides"] = sum(1 for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
    return out


def read_media(path_or_bytes, member):
    """Pull one ppt/media/* entry back out. Traversal-guarded: only names extract() emitted."""
    if not re.fullmatch(r"ppt/media/[A-Za-z0-9._-]+", member or ""):
        raise ValueError("refused media name")
    data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else \
        open(path_or_bytes, "rb").read()
    import io
    with zipfile.ZipFile(io.BytesIO(bytes(data))) as z:
        return z.read(member)


# --------------------------------------------------------------------------- judgement
# ONE HOME. This literal named two models DigitalOcean had already retired.
def _load_enrich(*candidates):
    """Load the REAL enrich.py from disk, by path, under a private module name.

    `import enrich` trusts sys.modules, and sys.modules is shared: a sibling test installs a
    FakeEnrich stub, another repo in the same checkout has its own module of that name, and the
    roster silently resolves to whatever got imported first. Loading the file we mean, under a
    name nobody else uses, removes the whole class. Returns None if no candidate exists.
    """
    import importlib.util as _il
    import os as _os
    for _p in candidates:
        _p = _os.path.abspath(_p)
        if not _os.path.isfile(_p):
            continue
        try:
            _s = _il.spec_from_file_location("_roster_enrich", _p)
            _m = _il.module_from_spec(_s)
            _s.loader.exec_module(_m)
            return _m
        except Exception:
            continue
    return None


_E = _load_enrich(os.path.join(os.path.dirname(os.path.abspath(__file__)), "enrich.py"))
try:
    PANEL = list(getattr(_E, "MODELS", None) or getattr(_E, "_FALLBACKS"))
except Exception as _e:                                    # never degrade in silence
    PANEL = ["deepseek-v4.1-flash-1017", "kimi-k2.6"]
    print("[proteus] !! could not read the model chain (%s); panel is SHORT: %s"
          % (type(_e).__name__, ", ".join(PANEL)), file=sys.stderr)

PROMPT = """You are choosing how to apply a company's existing PowerPoint design to a
security report that another system generates. You are NOT inventing colours: every value below was
read out of the file. Decide only what the file cannot state.

FACTS READ FROM THE TEMPLATE
%s

Answer with STRICT JSON, no prose, no markdown fence:
{
  "brand": "RRGGBB",        // the ONE colour a reader would call this company's colour. Must be
                            // one of the values listed above, copied exactly. Prefer a saturated
                            // accent over near-black, near-white or a grey. If the theme is the
                            // stock Office palette, it is NOT evidence — use the slide colours.
  "secondary": "RRGGBB",    // a supporting colour from the list, or the same as brand
  "mode": "light"|"dark",   // is the deck's page background light or dark
  "logo": "ppt/media/...",  // the entry that is the company LOGO, or "" if none of them is.
                            // A logo is usually on the slide master, small, and wide.
                            // A photograph, a screenshot or a square icon is NOT a logo.
  "name": "...",            // the company name a reader would put on a title slide, or ""
  "why": "..."              // one short sentence, under 25 words
}"""


def _facts_for_panel(f):
    # THE PANEL CAN ONLY ANSWER FROM WHAT IT IS SHOWN. The first version listed the theme slots and
    # nothing else, so on a generated deck all four models correctly chose the most prominent colour
    # they could see — Microsoft's default blue — and were right about the wrong evidence. Both
    # sources are on the table now, labelled, with the usage counts that decide between them.
    lines = []
    if is_stock_palette(f.get("colors")):
        lines.append("NOTE: the theme below is the STOCK Microsoft Office palette, untouched. It "
                     "says nothing about this company. Prefer the colours the SLIDES use.")
    lines.append("theme colours:")
    for k, v in (f.get("colors") or {}).items():
        lines.append("  %-9s #%s   (luminance %.2f)" % (k, v, luminance(v)))
    used = f.get("used") or []
    if used:
        lines.append("colours the SLIDES actually paint with (brandable ones only, most used first):")
        for u in used[:10]:
            lines.append("  #%s  used %d time(s)   (luminance %.2f, chroma %.2f)"
                         % (u["hex"], u["n"], luminance(u["hex"]), chroma(u["hex"])))
    else:
        lines.append("the slides use no explicit brandable colour — they inherit from the theme.")
    lines.append("fonts: major=%s minor=%s" % (f.get("fonts", {}).get("major", "?"),
                                               f.get("fonts", {}).get("minor", "?")))
    lines.append("company from file metadata: %r   title: %r" % (f.get("company"), f.get("title")))
    lines.append("images (highest placement score first):")
    for m in (f.get("media") or [])[:12]:
        lines.append("  %-24s %dx%d aspect=%s on_master=%s on_layouts=%d on_title=%s"
                     % (m["name"], m["w"], m["h"], m["aspect"], m["on_master"],
                        m["on_layouts"], m["on_title_slide"]))
    return "\n".join(lines)


def brand_candidates(f):
    """The colours this file offers, each with the EVIDENCE for it. One list, two sources.

    THE SOURCE IS CHOSEN, NOT AVERAGED, and the rule is explicit:
      * a CUSTOM theme is authoritative — somebody set those accents on purpose;
      * a STOCK Office theme states nothing, so the shapes are authoritative instead.
    Ranking by usage across both sources would have let #C7CDDA (89 uses, a grey hairline) outvote
    #22D3EE (77 uses, the actual brand), which is why chroma filters the list before frequency
    orders it.
    """
    cols = f.get("colors") or {}
    used = [u for u in (f.get("used") or []) if is_brandable(u.get("hex"))]
    stock = is_stock_palette(cols)
    out = []
    if not stock:
        for slot in ("accent1", "accent2", "accent3", "dk2", "hlink"):
            v = cols.get(slot)
            if v and is_brandable(v):
                out.append({"hex": v, "why": "theme %s" % slot, "src": "theme"})
    for u in used:
        out.append({"hex": u["hex"], "why": "used %d times in the slides" % u["n"], "src": "slides"})
    if not out:                      # nothing plausible anywhere: fall back to whatever exists
        for slot in ("accent1", "accent2", "dk2"):
            if cols.get(slot):
                out.append({"hex": cols[slot], "why": "theme %s (no better evidence)" % slot,
                            "src": "theme"})
                break
    return out


def _heuristic(f):
    """What we do when the panel cannot be reached. Never a failed upload.

    The first candidate is the answer: a custom theme's accent1, or the most-used brandable colour
    on the slides. That is right most of the time, which is exactly why the panel is an improvement
    and not a dependency.
    """
    cols = f.get("colors") or {}
    cand = brand_candidates(f)
    brand = (cand[0]["hex"] if cand else None) or cols.get("accent1") or REF["light"]
    sec = (cand[1]["hex"] if len(cand) > 1 else None) or cols.get("accent2") or brand
    lt1 = cols.get("lt1") or "FFFFFF"
    # A LOGO IS SHAPED LIKE A LOGO. The first version accepted anything referenced anywhere with an
    # aspect above 0.5, which adopted a 1200x800 PHOTOGRAPH off the title slide as a partner's mark
    # — caught by a test, and it would have gone on every slide of every report they produce.
    # On the MASTER is decisive (an image that repeats on every slide is doing a logo's job).
    # Otherwise it must be wide and small: photographs are large and roughly 3:2 or 4:3.
    logo = ""
    for m in (f.get("media") or []):
        if not m["score"]:
            continue
        area = (m["w"] or 0) * (m["h"] or 0)
        if m["on_master"] or ((m["aspect"] or 0) >= 1.2 and area < 500000):
            logo = m["name"]
            break
    return {"brand": brand, "secondary": sec, "mode": "light" if luminance(lt1) > 0.5 else "dark",
            # <Company> only. NOT dc:title — see build_theme: the deck's title is not the company's
            # name, and using it put a slide headline on a partner's wordmark.
            "logo": logo, "name": _clean_name(f.get("company")),
            "why": "no panel: Office convention (accent1) and the image on the slide master",
            "decided_by": "heuristic", "votes": []}


def judge(f, models=None, ask=None, on=None):
    """Ask the four vendors IN PARALLEL, then decide by QUORUM — never by the first answer.

    Ties and non-answers are expected: the panel is a signal, not an authority (the same rule the
    staging gate follows). Anything below a quorum of 2 falls back to the heuristic rather than
    letting one model's opinion become the partner's brand.

    PARALLEL, not serial, and the reason is a person waiting at an upload form. Four models at a
    45s timeout is up to THREE MINUTES end to end when one of them is slow, and the operator sees a
    spinner the whole time; in parallel the wall clock is the SLOWEST model, not their sum. The
    models are independent by construction here — each is answering the same question about the
    same file and none of them sees another's answer — so there is nothing to serialise.

    `on(pct, msg)` reports each answer AS IT LANDS, so a stuck vendor is visible as the one line
    that never arrives instead of as a spinner that never stops.
    """
    facts = _facts_for_panel(f)
    # A vote must name a colour that is IN the file — from either source. Widening this to the
    # slide palette is the other half of the fix: showing the models the evidence is useless if the
    # answer they give from it is then discarded as "not one of the file's colours".
    allowed = {v for v in (f.get("colors") or {}).values()}
    allowed |= {u["hex"] for u in (f.get("used") or [])}
    media = {m["name"] for m in (f.get("media") or [])}
    panel = list(models or PANEL)
    say = on or (lambda pct, msg: None)
    if ask is None:
        def ask(model, prompt):
            import enrich as E
            raw, _usage = E._call(prompt, model=model, timeout=45, max_tokens=400)
            return E._json(raw)

    def one(m):
        t0 = time.time()
        try:
            j = ask(m, PROMPT % facts)
            if not isinstance(j, dict):
                return {"model": m, "ok": False, "err": "not a JSON object", "ms": _ms(t0)}
            b = _hex(j.get("brand"))
            # A model that invents a colour that is not in the file is answering a different
            # question. Discard the vote rather than adopting a hallucinated shade.
            if not b or b not in allowed:
                return {"model": m, "ok": False, "ms": _ms(t0),
                        "err": "chose #%s, which is not a colour in the file" % (b or "?")}
            return {"model": m, "ok": True, "brand": b, "ms": _ms(t0),
                    "secondary": _hex(j.get("secondary")) or b,
                    "mode": "dark" if str(j.get("mode", "")).lower() == "dark" else "light",
                    "logo": j.get("logo") if j.get("logo") in media else "",
                    "name": str(j.get("name") or "").strip()[:80],
                    "why": str(j.get("why") or "").strip()[:160]}
        except Exception as e:
            return {"model": m, "ok": False, "err": repr(e)[:120], "ms": _ms(t0)}

    votes = []
    try:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=max(1, len(panel))) as ex:
            futs = {ex.submit(one, m): m for m in panel}
            for fut in as_completed(futs):
                v = fut.result()
                votes.append(v)
                say(20 + int(50 * len(votes) / max(1, len(panel))),
                    "%s: %s (%.1fs)" % (v["model"],
                                        ("chose #" + v["brand"]) if v.get("ok") else v.get("err", "?"),
                                        v.get("ms", 0) / 1000.0))
    except Exception:
        # A thread pool we cannot create must not cost the partner their upload.
        for m in panel:
            votes.append(one(m))
    votes.sort(key=lambda v: panel.index(v["model"]) if v["model"] in panel else 99)

    good = [v for v in votes if v.get("ok")]
    if len(good) < 2:
        h = _heuristic(f)
        h["votes"] = votes
        h["decided_by"] = "heuristic (%d of %d models answered)" % (len(good), len(models or PANEL))
        return h

    def winner(key, fallback=""):
        tally = {}
        for v in good:
            val = v.get(key) or ""
            if val:
                tally[val] = tally.get(val, 0) + 1
        if not tally:
            return fallback
        top = max(tally.values())
        # Deterministic tie-break, so two runs on one file cannot disagree.
        return sorted([k for k, n in tally.items() if n == top])[0]

    brand = winner("brand", _heuristic(f)["brand"])
    agree = sum(1 for v in good if v.get("brand") == brand)
    return {"brand": brand, "secondary": winner("secondary", brand), "mode": winner("mode", "light"),
            "logo": winner("logo", ""), "name": winner("name", f.get("company") or ""),
            "why": next((v["why"] for v in good if v.get("brand") == brand and v.get("why")), ""),
            "decided_by": "panel %d/%d agreed on the brand colour" % (agree, len(good)),
            "votes": votes}


# --------------------------------------------------------------------------- the rails
def _fonts_for(f, warn, overrides=None):
    """The partner's typography, or ours — never a system default dressed up as theirs.

    A stock Office theme names Calibri Light / Calibri. Presenting that as "read from your template"
    is a false claim, and it is the same class of error as reading the brand colour out of a stock
    palette. So a theme face is used only when it is DISTINCTIVE; otherwise the slides are asked;
    otherwise we keep our own and say the file carried no brand typography.
    """
    ov = overrides or {}
    th = f.get("fonts") or {}
    used = [u["face"] for u in (f.get("used_fonts") or [])]
    heading = th.get("major") if is_distinctive_face(th.get("major")) else None
    body = th.get("minor") if is_distinctive_face(th.get("minor")) else None
    if str(ov.get("heading") or "").strip() or str(ov.get("body") or "").strip():
        # A face the partner types is theirs by assertion. It still has to EXIST on the machine that
        # opens the deck, and we cannot know that, so it is recorded and not validated.
        return {"heading": str(ov.get("heading") or "").strip() or None,
                "body": str(ov.get("body") or "").strip() or None}
    if not heading and used:
        heading = used[0]
    if not body and used:
        body = used[-1] if len(used) > 1 else used[0]
    if not (heading or body):
        warn.append("this file carries no brand typeface — its fonts are the ones the tool that "
                    "made it defaults to — so the artifacts keep their own, which are chosen to "
                    "fit the layouts")
    # NULL, NOT A NAME. This line used to read `heading or "Georgia", body or "Calibri"`, which
    # contradicted the docstring directly above it: instead of keeping the builders' faces it
    # substituted a serif and Calibri into every branded deck, and the page reported them as "read
    # from your template". Measured on a delivered deck: 1,500 Calibri runs and 96 Georgia, in
    # layouts written for Segoe UI. brand.js does `f.heading || defaults.FH`, so null is exactly the
    # instruction to keep what the builder chose.
    return {"heading": heading or None, "body": body or None}


def build_theme(f, j, logo_name=None, powered_by=None, logo_wh=None, overrides=None):
    """Facts + judgement -> the theme the builders consume. Every rail is applied HERE.

    `overrides` is the human's word, keyed exactly as the palette is (brandLight/brandMid/brandDark)
    plus `wordmark`, `heading`, `body`. It is applied after the file is read and before the rails are
    measured, so a partner can correct a wrong reading and still be told if what they chose is
    unreadable. Same doctrine as the assessment's clarify/refine loop: the machine proposes, the
    human asserts, and the assertion is recorded rather than argued with.
    """
    warn = []
    ov = overrides or {}
    brand = _hex(ov.get("brandLight")) or _hex(j.get("brand")) or REF["light"]
    stops, why = family(brand, f, ov)

    # RAIL 1 — the ink on each stop is MEASURED, not chosen.
    on_light = ink_for(stops["light"])
    on_mid = ink_for(stops["mid"])
    on_dark = ink_for(stops["dark"])
    for k, ink in (("light", on_light), ("mid", on_mid), ("dark", on_dark)):
        c = contrast(stops[k], ink)
        if c < 4.5:
            warn.append("neither black nor white reaches 4.5:1 on %s (%s, best %.1f:1) — text on it "
                        "is reduced to large sizes only" % (k, stops[k], c))

    ink = "1A1A1A"
    paper = "FFFFFF"
    if contrast(paper, ink) < 4.5:                       # cannot happen today; asserted anyway
        ink = "000000"

    # A template still on the stock Office palette states nothing about the partner's brand. Theming
    # their reports in Microsoft's default blue while implying we read THEIR design would be a
    # confident wrong answer, which this repo treats as worse than an honest "we could not tell".
    if is_stock_palette(f.get("colors")):
        if (f.get("used") or []):
            warn.append("this file keeps the stock Office theme, so the colours were read from what "
                        "the SLIDES actually paint with instead — that is where a deck built by a "
                        "design tool carries its brand")
        else:
            warn.append("this template still uses the default Office colour scheme and its slides "
                        "add no colour of their own, so there is no brand colour to find — set it "
                        "by hand, or upload a deck that uses your real template")

    # THE LOGO, WHEN THERE ISN'T ONE. Measured on the S4biz brief: every image in it is a
    # 1920x1080 full-slide render, because the deck was exported picture-per-slide. The shape rule
    # correctly refuses all of them — a screenshot on every page of a customer's report would be
    # far worse than no mark — but silence there reads as "the logo feature is broken". Say which
    # it is.
    if not logo_name and (f.get("media") or []):
        _big = [m for m in f["media"] if (m.get("w") or 0) * (m.get("h") or 0) >= 500000]
        if len(_big) == len(f["media"]):
            warn.append("no logo was taken from this file: every image in it is a full-slide "
                        "render, not a mark. Upload your logo as a PNG and it will be used instead")

    # The name is a SUGGESTION until a human confirms it — it goes on a customer's title slide.
    # NOT dc:title. That is the DECK's title, and using it produced the wordmark
    # "Why Redevco Needs Breach & Attack Simula[tion]" on a real file. Only <Company> means the
    # organisation; anything else is a guess dressed as a fact, on a customer's title slide.
    suggested = _clean_name(ov.get("wordmark")) or _clean_name(j.get("name")) \
        or _clean_name(f.get("company"))
    if not suggested:
        warn.append("the file does not say which company it belongs to — type the name that should "
                    "appear on the artifacts")
    theme = {
        "v": 1,
        "name": suggested,
        "wordmark": suggested[:40],
        "logo": logo_name or None,
        # The PIXEL dimensions, recorded at upload. brand.js fits the image inside the box the
        # wordmark used to occupy and needs the real aspect ratio to do it: a logo stretched to the
        # box's proportions is the most obvious possible sign that a machine applied the template.
        "logo_w": (logo_wh or (0, 0))[0] or None,
        "logo_h": (logo_wh or (0, 0))[1] or None,
        "mode": j.get("mode", "light"),
        "palette": {
            # Named for the ROLE, mapped onto the builders' keys by brand.js. Their key names
            # (`teal`) are lookup keys and are deliberately not renamed — the same reason the COLT
            # remediation tag survived the rebrand.
            "brandLight": stops["light"],
            "brandMid": stops["mid"],
            "brandDark": stops["dark"],
            "onBrandLight": on_light,
            "onBrandMid": on_mid,
            "onBrandDark": on_dark,
            "ink": ink,
            "paper": paper,
        },
        # WHERE EACH STOP CAME FROM. Shown to the partner beside the swatch, so "read from your
        # template" is a claim they can check rather than one they have to accept.
        "palette_why": {"brandLight": why["light"], "brandMid": why["mid"],
                        "brandDark": why["dark"]},
        "fonts": _fonts_for(f, warn, ov),
        "powered_by": powered_by if powered_by is not None else POWERED_BY,
        "source": {"sha256": f.get("sha256"), "slides": f.get("slides"),
                   "colors": f.get("colors"), "company": f.get("company")},
        "decided_by": j.get("decided_by", ""),
        "why": j.get("why", ""),
        "votes": [{k: v.get(k) for k in ("model", "ok", "brand", "logo", "err") if k in v}
                  for v in (j.get("votes") or [])],
        "warnings": warn,
    }
    # RAIL 3 is an absence, and absences rot: assert it. Severity colours must NEVER be themed.
    assert not (set(theme["palette"]) & {"crit", "high", "med", "low"}), \
        "severity colours are semantic enums and must not be part of a partner theme"
    return theme


def verify(theme):
    """Re-check a theme.json we are about to render with. Cheap, and it catches a hand-edited file.

    Returns a list of problems; empty means usable.
    """
    p = (theme or {}).get("palette") or {}
    bad = []
    for k in ("brandLight", "brandMid", "brandDark", "ink", "paper"):
        if not _hex(p.get(k)):
            bad.append("palette.%s is not a colour" % k)
    if bad:
        return bad
    if set(p) & {"crit", "high", "med", "low"}:
        bad.append("the theme tries to override a severity colour, which is a semantic enum")
    order = [luminance(p["brandLight"]), luminance(p["brandMid"]), luminance(p["brandDark"])]
    if not (order[0] >= order[1] >= order[2]):
        bad.append("the brand ramp is not ordered light -> dark (%.2f/%.2f/%.2f); layouts that put "
                   "dark text on the light stop would be unreadable" % tuple(order))
    for stop, inkkey in (("brandLight", "onBrandLight"), ("brandDark", "onBrandDark")):
        if _hex(p.get(inkkey)) and contrast(p[stop], p[inkkey]) < 3.0:
            bad.append("%s on %s is %.1f:1 — below 3:1, unreadable at any size"
                       % (inkkey, stop, contrast(p[stop], p[inkkey])))
    if contrast(p["paper"], p["ink"]) < 4.5:
        bad.append("body text does not reach 4.5:1 on the page background")
    return bad


# --------------------------------------------------------------------------- cli
def _main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "extract":
        src = argv[2]
        out = None
        use_panel = "--no-panel" not in argv
        if "--out" in argv:
            out = argv[argv.index("--out") + 1]
        f = extract(src)
        j = _heuristic(f) if not use_panel else judge(f)
        logo = j.get("logo") or ""
        theme = build_theme(f, j, logo_name=(os.path.basename(logo) if logo else None))
        problems = verify(theme)
        theme["warnings"] = list(theme.get("warnings") or []) + problems
        text = json.dumps(theme, indent=2, ensure_ascii=False)
        if out:
            open(out, "w", encoding="utf-8").write(text)
            print("wrote %s" % out)
        else:
            print(text)
        return 1 if problems else 0
    if cmd == "show":
        theme = json.load(open(argv[2], encoding="utf-8"))
        p = theme["palette"]
        print("name      : %s" % theme.get("name"))
        print("decided by: %s" % theme.get("decided_by"))
        for k in ("brandLight", "brandMid", "brandDark"):
            print("  %-11s #%s  luminance %.2f  ink #%s"
                  % (k, p[k], luminance(p[k]),
                     p.get("onBrandLight" if k == "brandLight" else "onBrandDark", "")))
        bad = verify(theme)
        print("verify    : %s" % ("OK" if not bad else "; ".join(bad)))
        return 1 if bad else 0
    print("unknown command %r" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
