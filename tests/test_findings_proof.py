"""A PowerPoint file that opens everywhere, proof beside every finding, and the findings as JSON and CSV."""
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
sys.path.insert(0, S)
import clarify  # noqa: E402
import findings_export as FE  # noqa: E402
import group_discovery as GD  # noqa: E402
import shodan_recon as SR  # noqa: E402


def src(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as fh:
        return fh.read()


def node(code, *args):
    if not shutil.which("node"):
        pytest.skip("no node on this machine")
    probe = subprocess.run(["node", "-e", "require('jszip');require('pptxgenjs')"], cwd=S, capture_output=True)
    if probe.returncode:
        pytest.skip("the deck libraries are not installed here (the gate has them)")
    r = subprocess.run(["node", "-e", code, *args], cwd=S, capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    assert r.returncode == 0, r.stderr
    return r


DECK = """const P=require('pptxgenjs');const p=new P();%s for(let i=0;i<5;i++){p.addSlide().addText('slide '+i,{x:1,y:1,w:4,h:1});}
p.writeFile({fileName:process.argv[1]}).then(()=>{});"""


def promised(z):
    return re.findall(r'<Override[^>]*?PartName="/([^"]+)"', z.read("[Content_Types].xml").decode())


def test_the_deck_promises_only_what_is_in_it(tmp_path):
    raw, good = str(tmp_path / "raw.pptx"), str(tmp_path / "good.pptx")
    node(DECK % "", raw)
    node(DECK % "require('./pptx_out').install(p);", good)
    with zipfile.ZipFile(raw) as z:                       # the fixture first: the library really has the fault
        assert set(promised(z)) - set(z.namelist())
    with zipfile.ZipFile(good) as z:
        names = z.namelist()
        assert names[0] == "[Content_Types].xml" and not [n for n in names if n.endswith("/")]
        assert not set(promised(z)) - set(names) and len(promised(z)) == len(set(promised(z)))
        assert "ppt/slides/slide5.xml" in names and all(i.compress_type == zipfile.ZIP_DEFLATED for i in z.infolist())
        assert z.testzip() is None
    assert os.path.getsize(good) < os.path.getsize(raw) / 2


def test_a_fault_in_the_cleaning_never_costs_the_deck(tmp_path):
    f = str(tmp_path / "d.pptx")
    r = node(DECK % "require('jszip').loadAsync=async()=>{throw new Error('broken')};require('./pptx_out').install(p);", f)
    assert "not cleaned" in r.stderr
    with zipfile.ZipFile(f) as z:
        assert "ppt/slides/slide1.xml" in z.namelist()


def test_every_deck_builder_goes_through_the_cleaning():
    names = [n for n in os.listdir(S) if re.fullmatch(r"build_\w+_deck\.js", n)]
    assert len(names) >= 6
    for n in names:
        code = src(os.path.join("hermes-skills", "shodan-assessment", "scripts", n))
        if 'require("./deck_base.js")' in code:                      # the shared page of GEOPOL and C-BIQ makes the file for them
            assert "pptxgenjs" not in code
            code = src(os.path.join("hermes-skills", "shodan-assessment", "scripts", "deck_base.js"))
        assert re.search(r"const pres = (I18N|require\(\"\./pptx_out\"\))\.install\(new pptxgen", code), n
    assert re.search(r'^\s*require\("\.\./pptx_out"\)\.install\(pptx\);', src("hermes-skills/shodan-assessment/scripts/i18n/deck_i18n.js"), re.M)


@pytest.mark.parametrize("m,kind,want", [
    ({"vulns": {"CVE-1": {"verified": True}}}, "vuln_tagged", "tested"),
    ({"vulns": {"CVE-1": {"verified": False}}}, "vuln_tagged", "version"),
    ({"vulns": {"CVE-1": {"verified": True}}}, "expired_tls", "observed"),     # a flaw of the web server proves nothing about its certificate
    ({}, "db_exposed", "observed"), ({}, "vpn_appliance", "visible"), ({"vulns": None}, "vuln_tagged", "visible")])
def test_visible_is_not_vulnerable(m, kind, want):
    assert SR.proof_state(m, kind) == want


def test_the_weakest_line_speaks_for_the_finding():
    p = SR.proof_of([{"state": "tested", "last_seen": "2026-12-20"}, {"state": "visible", "last_seen": "2026-11-02"}, {"state": "version", "last_seen": ""}], ["their own DNS"])
    assert (p["state"], p["first"], p["last"], p["owner"]) == ("visible", "2026-11-02", "2026-12-20", ["their own DNS"])
    assert SR.proof_of([], [])["state"] == ""


FJ = {"target": {"company": "Acme Werke", "date": "2026-12-30", "scope": "s"}, "summary": {"critical": 1}, "secret_inside": "no", "findings": [
    {"id": "C1", "sev": "critical", "ft": "vuln_tagged", "title": "=cmd|' /C calc'!A0", "rem": ["Update"], "refs": ["https://x.example"], "models": "inside", "hosts": ["192.0.2.1", "192.0.2.2"],
     "proof": {"state": "version", "sources": ["Shodan"], "last": "2026-12-20", "first": "2026-12-20", "owner": ["their own DNS"]},
     "observed": [{"address": "192.0.2.1", "port": 443, "service": "@SUM(1)\nx", "last_seen": "2026-12-20", "state": "tested", "x": 1},
                  {"address": "192.0.2.2", "port": 443, "service": "nginx", "last_seen": "2026-12-19", "state": "visible"}]},
    {"id": "L1", "sev": "low", "title": "No DMARC", "evidence": ["_dmarc.acme.example"]}]}


def test_the_export(tmp_path):
    a, b = FE.write(str(tmp_path), "Acme_Herkos", FJ)
    assert os.path.basename(a) == "Acme_Herkos_Findings.json" and os.path.basename(b) == "Acme_Herkos_Findings.csv"
    with open(a, encoding="utf-8") as fh:
        text = fh.read()
    d = json.loads(text)
    assert d["schema"] == "herkos.findings/1" and "inside" not in text and "secret" not in text and "x" not in d["findings"][0]["observed"][0]
    assert d["findings"][0]["proof"]["meaning"].endswith("it was not tested")
    with open(b, "rb") as fh:
        raw = fh.read()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert [r["proof"] for r in rows] == ["tested", "visible", ""] and rows[2]["service"] == "_dmarc.acme.example"
    assert rows[0]["title"].startswith("'=") and rows[0]["service"] == "'@SUM(1) x"          # Excel runs nothing
    assert "FE.write" in src("hermes-skills/shodan-assessment/scripts/run_assessment.py") or "findings_export" in src("hermes-skills/shodan-assessment/scripts/run_assessment.py")


HOME = """<a href="https://banking.acme.example/login">Online banking</a><a href="/about">About</a><a href="https://www.acme.example/">Home</a>
<a href="https://app.supplier.example/acme">Customer login</a><a href="https://agency.example/">made by Agency</a>
<form action="https://pay.shop.example/checkout"></form><a href="https://www.facebook.com/login">Login</a><a href="javascript:x()">Login</a><a href="https://192.0.2.4/login">Login</a>"""


def test_the_homepage_names():
    own, other = GD.site_names(HOME, "https://www.acme.example/", "acme.example")
    assert own == ["banking.acme.example"]
    assert [x["domain"] for x in other] == ["app.supplier.example", "pay.shop.example"]
    assert GD.site_names(HOME, "https://www.acme.example/", "acme.example", {"supplier.example"})[1][0]["domain"] == "pay.shop.example"


def test_a_foreign_service_is_a_question_and_the_yes_covers_only_that_name():
    qs = clarify.build({"target": {"company": "Acme", "owned": {"site_links": [{"domain": "app.supplier.example", "anchor": "Customer login"}]}}, "findings": []})
    qs = qs.get("questions") if isinstance(qs, dict) else qs
    q = [x for x in qs if x["id"] == "site_services"][0]
    assert q["options"] == ["app.supplier.example"] and q["maps_to"] == "service_hosts"
    rec = {"ip_str": "192.0.2.9", "hostnames": ["app.supplier.example"], "domains": []}
    other = {"ip_str": "192.0.2.10", "hostnames": ["other-customer.supplier.example"], "domains": []}
    assert SR._names_the_target(rec, {"app.supplier.example"}) and not SR._names_the_target(other, {"app.supplier.example"})


def test_the_yes_reaches_the_engine():
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    pytest.importorskip("fastapi")
    from app import main
    assert main._refine_flags({"service_hosts": ["App.supplier.example", "--force", "x;rm"]}) == ["--service-host", "app.supplier.example"]
    assert '"--service-host"' in src("hermes-skills/shodan-assessment/scripts/run_assessment.py")
