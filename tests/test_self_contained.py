"""Nothing we serve or hand to a customer may make the reader's browser call a third party.

Dec 2026: the UI, the Siege page and both HTML reports loaded Google Fonts, so every page view and
every opened report sent the reader's IP to Google (LG Muenchen I, 3 O 17493/20, 20 Jan 2022). The
fonts are now self-hosted (webapp/frontend/public/fonts) for the site and embedded as base64 for the
reports, which are files that must also work offline. This file keeps it that way.

An <a href> is a NAVIGATION the reader chooses and is allowed. A SUBRESOURCE (stylesheet, script,
image, font, @import, CSS url()) is fetched without asking, and is what this forbids.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FE = os.path.join(ROOT, "webapp", "frontend")
ENGINE = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")

# Subresource loads only. `<a href=` is deliberately absent.
EXTERNAL_LOAD = re.compile(
    # canonical/alternate are metadata the browser never fetches
    r"<link\b(?![^>]*\brel=[\"']?(?:canonical|alternate)\b)[^>]*\bhref=[\"']?(?:https?:)?//"
    r"|<(?:script|img|iframe|source|video|audio|embed)\b[^>]*\bsrc=[\"']?(?:https?:)?//"
    r"|url\(\s*[\"']?(?:https?:)?//"
    r"|@import\s+(?:url\()?[\"']?(?:https?:)?//"
    r"|fonts\.googleapis\.com|fonts\.gstatic\.com",
    re.I)


def _offenders(paths):
    bad = []
    for p in paths:
        with open(p, encoding="utf-8", errors="replace") as fh:
            for n, line in enumerate(fh, 1):
                if EXTERNAL_LOAD.search(line):
                    bad.append("%s:%d: %s" % (os.path.relpath(p, ROOT), n, line.strip()[:140]))
    return bad


def _walk(top, exts):
    for d, _, files in os.walk(top):
        if "node_modules" in d:
            continue
        for f in files:
            if f.endswith(exts):
                yield os.path.join(d, f)


def test_the_site_loads_nothing_from_a_third_party():
    files = [os.path.join(FE, "index.html")]
    files += list(_walk(os.path.join(FE, "public"), (".html", ".js", ".css", ".webmanifest")))
    files += list(_walk(os.path.join(FE, "src"), (".css", ".js", ".jsx")))
    files += list(_walk(os.path.join(ROOT, "webapp", "backend", "app"), (".py",)))
    assert len(files) > 20, "the walk found almost nothing; the check cannot see the site"
    bad = _offenders(files)
    assert not bad, "third-party subresource in the site:\n  " + "\n  ".join(bad)


def test_the_csp_permits_no_third_party_origin():
    import sys
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import security_headers as SH
    assert "default-src 'self'" in SH.CSP
    assert not re.search(r"https?://", SH.CSP), "the CSP permits a third-party origin: " + SH.CSP


def test_report_templates_load_nothing_from_a_third_party():
    files = [os.path.join(ENGINE, "geopol_html", "skeleton.html")]
    files += [os.path.join(ENGINE, f) for f in os.listdir(ENGINE)
              if f.startswith("build_") and f.endswith(".js")]
    bad = _offenders(files)
    assert not bad, "third-party subresource in a report template:\n  " + "\n  ".join(bad)


def test_the_two_font_copies_are_identical():
    """Two build contexts (the frontend stage copies only webapp/frontend), so two copies.
    This is what stops them drifting."""
    a, b = os.path.join(FE, "public", "fonts"), os.path.join(ENGINE, "fonts")
    names = sorted(f for f in os.listdir(a) if f.endswith((".woff2", ".css", ".txt")))
    assert any(n.endswith(".woff2") for n in names)
    for n in names:
        ha = hashlib.sha256(open(os.path.join(a, n), "rb").read()).hexdigest()
        hb = hashlib.sha256(open(os.path.join(b, n), "rb").read()).hexdigest()
        assert ha == hb, "%s differs between %s and %s" % (n, a, b)
    with open(os.path.join(a, "fonts.css"), encoding="utf-8") as fh:
        for ref in re.findall(r"url\(([^)]+)\)", fh.read()):
            assert os.path.isfile(os.path.join(a, ref)), "fonts.css names a missing file: " + ref


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed; the gate image has it")
def test_a_rendered_report_is_self_contained():
    """Read the DELIVERED artifact (class 49), not only the template."""
    tmp = tempfile.mkdtemp()
    try:
        src = os.path.join(tmp, "c.json")
        with open(src, "w", encoding="utf-8") as fh:
            json.dump({"company": "Example GmbH", "lang": "en", "order": ["nis2"],
                       "regimes": {"nis2": {"applies": "yes", "rationale": "x",
                                            "obligations": [], "gaps": []}}}, fh)
        geo_src = os.path.join(os.path.dirname(ENGINE), "sample", "geopol.sample.json")
        for builder, data in (("build_compliance_html.js", src), ("build_geopol_html.js", geo_src)):
            out = os.path.join(tmp, builder + ".html")
            r = subprocess.run(["node", os.path.join(ENGINE, builder), data, out],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=60)
            assert r.returncode == 0, builder + ": " + r.stderr[-800:]
            html = open(out, encoding="utf-8").read()
            assert not EXTERNAL_LOAD.search(html), builder + ": the rendered report fetches a third party"
            assert html.count("data:font/woff2;base64,") == 5, builder + ": the fonts are not all embedded"
            for fam in ("'Manrope'", "'Space Grotesk'"):
                assert fam in html, builder + ": " + fam + " is not embedded"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
