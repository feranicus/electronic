#!/usr/bin/env python3
"""test_missed_estate.py - a manual review found 17 things, the engine 6. Replayed offline. No network, no key.
Records are rebuilt from the facts in the reviewed findings; they are not raw Shodan exports."""
import contextlib, copy, io, ipaddress, os, re, sys, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("SHODAN_API_KEY", "offline")
import tempfile
_T = tempfile.mkdtemp()
os.environ.update(KEV_CACHE=os.path.join(_T, "kev.json"), SHIP_GATES_OFFLINE="1", LLM_METER_DB=os.path.join(_T, "m.sqlite"))
for _k in ("JEV_API_KEY", "OPENAI_API_KEY", "DO_INFERENCE_KEY", "FP_AUDIT_MODEL"):
    os.environ.pop(_k, None)
import shodan_recon as R, asn_sources as A, cert_intel as C, clarify as Q

class APIError(Exception): pass
INDEX, ASKED = [], []

def rec(ip, port, org="SOMECARRIER ANGOLA LDA", asn="AS64500", names=(), cn=None, issuer="Certum DV TLS G2 R39 CA",
        expired=False, tls=("TLSv1.2",), **kw):
    m = {"ip_str": ip, "port": port, "org": org, "isp": org, "asn": asn, "hostnames": list(names),
         "timestamp": "2026-12-28", "hash": port, "location": {"country_code": "AO"}}
    if cn:
        m["ssl"] = {"versions": list(tls), "cert": {"subject": {"CN": cn}, "issuer": {"CN": issuer},
                                                    "expired": expired, "extensions": []}}
    m.update(kw); return m

def _match(m, q):
    names = " ".join(m["hostnames"] + [((m.get("ssl") or {}).get("cert") or {}).get("subject", {}).get("CN", "")]).lower()
    if q.startswith("net:"):
        return any(ipaddress.ip_address(m["ip_str"]) in ipaddress.ip_network(n, strict=False) for n in q[4:].split(","))
    if q.startswith("asn:"): return m["asn"] in q[4:].split(",")
    h = re.match(r'^(ssl|ssl\.cert\.subject\.cn|hostname|org):"([^"]+)"$', q)
    return bool(h) and h.group(2).lstrip("*.").lower() in (m["org"].lower() if h.group(1) == "org" else names)

class Api:
    def __init__(self, key): pass
    def count(self, q): return {"total": 1}
    def host(self, ip):
        r = [m for m in INDEX if m["ip_str"] == ip]
        if not r: raise APIError("No information available for that IP.")
        return {"ip_str": ip, "data": copy.deepcopy(r)}
    def search_cursor(self, q):
        ASKED.append(q); return iter([copy.deepcopy(m) for m in INDEX if _match(m, q)])

sys.modules["shodan"] = types.SimpleNamespace(Shodan=Api, APIError=APIError)
R.shodan_plan = lambda *a, **k: {"plan": "test", "vuln": False, "tag": False}
R._certspotter_issuances = lambda *a, **k: []
R._caa = lambda d: None
R.email_auth.assess = lambda d: None

def run(index, domains=(), operator_pins=(), more=None):
    INDEX[:] = index
    i = {"seed": "angola.examplebank.example", "asns": [], "nets": [], "org": None, "brand": "examplebank.example",
         "asn_holder": "F5", "domains": ["examplebank.example", "angola.examplebank.example", *domains],
         "org_is_carrier": False, "org_is_cdn": True, "pinned": ["203.0.113.8", *operator_pins],
         "operator_pins": list(operator_pins), "brand_tokens": ["examplebank"], "brand_words": {},
         "org_variants": [], "brand_variants": ["examplebank.example"], "favicons": [], "resolved": {}}
    i.update(more or {})
    R.recon_budget(reset=True)
    with contextlib.redirect_stderr(io.StringIO()):
        return R.run(i, R.build_filters(i), "test"), i

K8S = [rec("192.0.2.232", 10250, cn="some-prod-5", issuer="rke2-server-ca"), rec("192.0.2.232", 2379),
       rec("192.0.2.232", 111),
       # As the real server shows it: a factory certificate with a name of nobody. This line was missing, so the test was green and the real cluster was lost.
       rec("192.0.2.232", 443, names=["ingress.local"], cn="Kubernetes Ingress Controller Fake Certificate", issuer="Kubernetes Ingress Controller Fake Certificate")]
NG = [rec("192.0.2.%d" % n, 443, names=[h + ".examplebank.example"], cn=h + ".examplebank.example", expired=True)
      for n, h in ((228, "new-angola"), (230, "newprod-angola"))]
OLDB = [rec("192.0.2.231", 443, names=["net.oldbank.example"]),
        rec("198.51.100.33", 443, org="OLDBANK", asn="AS64502", names=["oldvpn.oldbank.example"],
            cn="oldvpn.oldbank.example", issuer="oldvpn.oldbank.example", product="Cisco ASA SSL VPN"),
        rec("198.51.100.230", 443, org="SomeHost", asn="AS64503", names=["oldbank.example"],
            product="Apache httpd", http={"title": "Index of /"}, tags=["open-dir"])]
IBANK = [rec("203.0.113.78", 443, org="EXAMPLE BANK", asn="AS64501", names=["ibank.examplebank.example"],
             cn="ibank.examplebank.example", expired=True, tls=("TLSv1", "TLSv1.1", "TLSv1.2"),
             product="Microsoft IIS httpd", version="8.5")]
RDP = [rec("203.0.113.90", 443, org="EXAMPLE BANK", asn="AS64501", names=["x.examplebank.example"], cn="x.examplebank.example"),
       rec("203.0.113.90", 3389, org="EXAMPLE BANK", asn="AS64501")]
WORLD = K8S + NG + OLDB + IBANK + RDP

def on(o, ip, sev=None, word=""):
    return any(any(ip in e for e in f["evidence"]) and (not sev or f["sev"] == sev) and word.lower() in f["title"].lower()
               for f in o["findings"])

BAD = 0
def ck(name, fn):
    global BAD
    try: ok = bool(fn())
    except Exception as e: ok, name = False, "%s  [%s: %s]" % (name, type(e).__name__, str(e)[:60])
    BAD += not ok; print("  %s  %s" % ("PASS" if ok else "FAIL", name))

o, i = run(WORLD)
ask = lambda x: {(a["ip"], a["port"]): a["severity_if_owned"] for a in x.get("owner_to_confirm") or []}
ck("G1 the Kubernetes host is put to the operator as CRITICAL-if-owned", lambda: ask(i)[("192.0.2.232", 10250)] == "CRITICAL")
ck("G2 ...and is NOT raised as a finding before that", lambda: not on(o, "192.0.2.232"))
ck("G3 the predecessor's domain is offered as a candidate", lambda: "oldbank.example" in [d["domain"] for d in i["domain_candidates"]])
ck("G4 clarify asks both questions", lambda: {"predecessor_domains", "confirm_neighbours"} <= {q["id"] for q in
   Q.build({"target": {"owned": i}, "summary": {}, "findings": []})["questions"]})
ck("G5 evidence shows distinct hosts, not one host per query", lambda: all(len(f["evidence"]) == len(set(f["evidence"])) for f in o["findings"]))
ck("G6 unsupported Windows is a HIGH", lambda: on(o, "203.0.113.78", "HIGH", "end of support"))
ck("G7 ...and its expired certificate and old TLS are still reported", lambda: on(o, "203.0.113.78", None, "expired") and on(o, "203.0.113.78", None, "legacy"))
ck("G8 nameless RDP on a bank-registered address is found", lambda: on(o, "203.0.113.90", "CRITICAL", "RDP"))
o2, i2 = run(WORLD, domains=["oldbank.example"], operator_pins=["192.0.2.232"], more={"acquired": ["oldbank.example"]})
ck("G9 after a yes: Kubernetes is CRITICAL", lambda: on(o2, "192.0.2.232", "CRITICAL", "management port"))
ck("G10 after a yes: the old VPN is CRITICAL", lambda: on(o2, "198.51.100.33", "CRITICAL", "Cisco ASA"))
ck("G11 after a yes: the open file listing is found", lambda: on(o2, "198.51.100.230", None, "file listing"))
# what must NEVER happen
R._SEED_CC[0] = "AO"
KE = rec("203.0.113.60", 443, org="EXAMPLE BANK", asn="AS64501", names=["x.examplebank.example"], cn="x.examplebank.example", expired=True, location={"country_code": "KE"})
o6, i6 = run(WORLD + [KE], domains=["grafana.ao.examplebank.example", "longhorn.ao.examplebank.example"], more={"seed_country": "AO"})
_ex = [f for f in o6["findings"] if f["ft"] == "expired_tls"]
ck("G12 the chosen country has its own finding, the rest another one", lambda: [f["country"] for f in _ex] == ["AO", ""] and _ex[1]["hosts"] == ["203.0.113.60"] and "203.0.113.60" not in _ex[0]["hosts"])
ck("G13 console names are found although no certificate service answered", lambda: [(f["country"], len(f["observed"])) for f in o6["findings"] if f["ft"] == "console_names"] == [("AO", 2)])
ck("G14 the question says Kubernetes", lambda: any("Kubernetes" in c["title"] and c["country"] == "AO" for c in i6["owner_cards"]))
R._SEED_CC[0] = ""
o3, i3 = run([rec("203.0.113.214", 541, org="Stranger llc", asn="AS64504", product="Fortinet")])
ck("N1 a stranger's firewall is neither a finding nor a question", lambda: not on(o3, "203.0.113.214") and not i3["owner_to_confirm"])
o4, i4 = run([NG[0]] + K8S)
ck("N2 one confirmed server is not enough to ask about its neighbours", lambda: not i4["owner_to_confirm"])
cloud = [rec("198.51.100.%d" % n, 443, org="Microsoft Corporation", asn="AS8075", names=["a%d.examplebank.example" % n]) for n in (200, 201)]
o5, i5 = run(cloud + [rec("198.51.100.202", 3389, org="Microsoft Corporation", asn="AS8075")])
ck("N3 cloud ranges are never swept", lambda: not i5["owner_to_confirm"] and not on(o5, "198.51.100.202"))
# units
ck("U1 a domain seed matches its own registry name", lambda: A._relevant("examplebank.example", "EXAMPLE BANK"))
ck("U2 ...and not a company sharing one word", lambda: not A._relevant("examplebank.example", "Example Telecom"))
ck("U3 an IP address is not a hostname", lambda: not R._record_names({"http": {"host": "198.51.100.202"}}))
R._crtsh_get = lambda u, tries=3: []
R._certspotter_domains = lambda d, cap=0: {"%s%03d.examplebank.example" % (c, n) for c in "abcdefghijklmnopqrstuvwxyz" for n in range(8)}
ck("U4 certificate names are not cut at the letter h", lambda: "z007.examplebank.example" in R._crtsh_domains(domain="examplebank.example"))
live = {"ghana.examplebank.example", "mobileapp.examplebank.example"}
rows = [{"dns_names": ["ghana.examplebank.example"], "revoked": True}, {"dns_names": ["ghana.examplebank.example"], "revoked": False},
        {"dns_names": ["mobileapp.examplebank.example"], "revoked": True}]
ck("U5 a revoked certificate with a valid successor is not a finding", lambda: [x["names"] for x in C.revoked_live(rows, live)] == [["mobileapp.examplebank.example"]])
ck("U6 console names in certificates are recognised", lambda: len(C.console_names([{"dns_names": ["grafana.ao.examplebank.example", "redis-insight.ao.examplebank.example", "longhorn.ao.examplebank.example"]}], ["examplebank.example"])) == 3)

# ---- what the reference patch did not have ----------------------------------------------------------
import json, threading, time as _time
import audit_fp as AF, claims as CL, jev as J, kev as K, places as P, run_assessment as RA
ROWS = [{"cveID": "CVE-2026-0001", "vendorProject": "Cisco", "product": "Adaptive Security Appliance (ASA)", "dateAdded": "2026-12-16",
         "vulnerabilityName": "Cisco ASA flaw", "shortDescription": "allows remote code execution"},
        {"cveID": "CVE-2026-0002", "vendorProject": "Microsoft", "product": "HTTP.sys", "dateAdded": "2026-12-16",
         "vulnerabilityName": "HTTP.sys information disclosure", "shortDescription": "an out-of-bounds read discloses memory"}]
K._MEM.clear(); K.load(fetch=lambda: {"dateReleased": "2026-12-29T00:00Z", "vulnerabilities": ROWS})
ck("K1 the list of exploited flaws comes from the file, with its date", lambda: K.load()["date"] == "2026-12-29" and K.row("cve-2026-0001"))
def _down(): raise OSError("down")
K._MEM.clear(); os.utime(os.environ["KEV_CACHE"], (1, 1))
with contextlib.redirect_stderr(io.StringIO()) as _e: K.load(fetch=_down)
ck("K2 no download: the last copy is used and its date is said", lambda: K.row("CVE-2026-0001") and "2026-12-29" in _e.getvalue())

asa = {"port": 443, "product": "Cisco ASA SSL VPN"}
ck("S1 a firewall that only answers is High and says what to check", lambda: R.rate(asa, "CRITICAL", "edge_appliance") == ("HIGH", "check the version against CVE-2026-0001"))
ck("S2 the same device of a company they took over is Critical", lambda: R.rate(asa, "CRITICAL", "edge_appliance", True)[0] == "CRITICAL")
ck("S3 a flaw of the list seen on the service is Critical", lambda: R.rate({"vulns": {"CVE-2026-0002": {"verified": True}}}, "HIGH", "vuln_tagged")[0] == "CRITICAL")
ck("S4 ...guessed from a version number says confirm", lambda: "confirm" in R.rate({"vulns": {"CVE-2026-0002": {}}}, "HIGH", "vuln_tagged")[1])
ck("S5 a flaw that nobody exploits stays High", lambda: R.rate({"vulns": {"CVE-2020-1": {}}}, "HIGH", "vuln_tagged")[0] == "HIGH")
ck("S6 the port with revocation lists is not Critical", lambda: R.rate({"port": 18264, "product": "Check Point"}, "CRITICAL", "edge_appliance")[0] == "LOW")
ck("S7 old IKE on a Check Point gateway is High", lambda: ("HIGH", "ike_v1") in R.classify_all({"port": 500, "product": "Check Point", "isakmp": {"version": "1.0"}}))
ck("S8 IKEv2 is not", lambda: "ike_v1" not in str(R.classify_all({"port": 500, "isakmp": {"version": "2.0"}})))
ck("S9 a product name without a version is no version leak", lambda: R.classify({"port": 443, "product": "Azure Application Gateway", "version": "v2"})[1] == "standard_service")

busy, peak, lock = [0], [0], threading.Lock()
def _slow(n):
    with lock: busy[0] += 1; peak[0] = max(peak[0], busy[0])
    _time.sleep(0.01)
    with lock: busy[0] -= 1
    return ["192.0.2.1"] if n.endswith("7") else []
_real, R._resolve = R._resolve, _slow
got = R._resolve_many(["n%d" % i for i in range(200)])
ck("D1 names are looked up side by side", lambda: len(got) == 20 and peak[0] >= 8)
asked = []
late = R._resolve_many(["n%d" % i for i in range(200)], stop=lambda d, t: asked.append(d) or d >= 64)
# 30 Dec 2026: no batches any more, each free place is filled at once. The clock is asked before every new name.
ck("D2 the clock is asked before every name, and after its no none is started", lambda: asked[0] == 0 and asked[-1] >= 64 and max(asked[:-1]) < 64 and "n197" not in late)
ck("D3 a limit cuts the least useful names, not the end of the alphabet", lambda: R.by_worth(
   ["aaa.examplebank.example", "zz-ao.examplebank.example", "vpn.examplebank.example", "angola2.examplebank.example"], "angola.examplebank.example", "AO")[:3]
   == ["angola2.examplebank.example", "zz-ao.examplebank.example", "vpn.examplebank.example"])

i0 = {"seed": "angola.examplebank.example", "seed_country": "AO", "asns": [], "nets": [], "org": None, "brand": "examplebank.example", "asn_holder": "x",
      "domains": ["examplebank.example"], "org_is_carrier": False, "org_is_cdn": True, "pinned": [], "cert_orgs": ["examplebank.example", "Example Bank PLC"]}
qs = [f["clause"] for f in R.build_filters(i0) if f["run"]]
ck("Q1 a query asks in the country the seed names", lambda: 'country:AO "examplebank"' in qs)
ck("Q2 no domain stands in an organisation field", lambda: 'ssl.cert.subject.o:"Example Bank PLC"' in qs and not [q for q in qs if ".o:" in q and "examplebank.example" in q])
ck("Q3 the country is read, never guessed", lambda: [P.of(x) for x in ("angola.a.example", "b.co.ao", "pay-ao.b.example", "a.io", "my-id.a.example")] == ["AO", "AO", "AO", "", ""])

R._CUTS.clear(); R._get_json, _gj = (lambda u, timeout=0, headers=None: _down() if "after=" in u else [{"id": 1, "dns_names": ["a.examplebank.example"]}]), R._get_json
# The real reader, not the stub above: its source is run in the module's own names.
src = open(R.__file__, encoding="utf-8").read()
ns = dict(R.__dict__); a0 = src.index("def _certspotter_issuances("); exec(src[a0:src.index("def _certspotter_domains(")], ns)
with contextlib.redirect_stderr(io.StringIO()): ns["_certspotter_issuances"]("examplebank.example")
ck("T1 a certificate list that broke off is written down as not complete", lambda: "Certificates of examplebank.example" in R._CUTS)
R._get_json = _gj
_iss = R._certspotter_issuances
soon = __import__("datetime").datetime.now(__import__("datetime").timezone.utc) + __import__("datetime").timedelta(days=5)
R._certspotter_issuances = lambda *a, **k: [{"id": 1, "dns_names": ["ibank.examplebank.example"], "revoked": False, "not_before": "2026-01-01T00:00:00Z",
                                             "not_after": soon.strftime("%Y-%m-%dT%H:%M:%SZ"), "issuer": {}}]
def _exp(o): return [f for f in o["findings"] if f.get("ft") == "cert_expiring"]
live1 = {"resolved": {"ibank.examplebank.example": ["203.0.113.78"]}}
oc, _ = run(IBANK, more=live1)
ck("T2 ...and nothing is called 'about to expire' from it", lambda: not _exp(oc) and oc["summary"]["truncated"])
R._CUTS.clear(); od, _ = run(IBANK, more=live1)
ck("T3 a list read to its end does say it", lambda: _exp(od))
R._certspotter_issuances = _iss

OLDNAME = [rec("198.51.100.99", 161, org="US Hoster", asn="AS64510", names=["gone.examplebank.example"])]
R._resolve = lambda n: ["203.0.113.8"] if n == "examplebank.example" else []
oe, ie = run(IBANK + OLDNAME, more={"check_names_today": True})
ck("O1 a server tied only by a name that is gone is asked, not claimed", lambda: not on(oe, "198.51.100.99") and
   [x["old_name"] for x in ie["owner_to_confirm"] if x["ip"] == "198.51.100.99"] == ["gone.examplebank.example"])
ck("O2 ...a certificate with the name keeps the server", lambda: on(oe, "203.0.113.78"))
R._resolve = lambda n: []
of_, _ = run(IBANK + OLDNAME, more={"check_names_today": True})
ck("O3 when DNS itself is down nothing is thrown out", lambda: on(of_, "198.51.100.99"))
R._resolve = _real

two = [rec("203.0.113.%d" % n, 443, org="EXAMPLE BANK", names=["%s.examplebank.example" % h], cn="%s.examplebank.example" % h, tls=("TLSv1", "TLSv1.2"), product=p)
       for n, h, p in ((61, "a", "Microsoft IIS httpd"), (62, "b", "Check Point"))]
og, _ = run(two)
ck("E1 a product stands in the title only when every host shows it", lambda: not [f for f in og["findings"] if f.get("ft") == "legacy_tls" and "IIS" in f["title"]])
many = [rec("203.0.113.%d" % n, 443, org="EXAMPLE BANK", names=["s%d.examplebank.example" % n], cn="s%d.examplebank.example" % n, tls=("TLSv1",)) for n in range(1, 13)]
oh, _ = run(many)
ck("E2 all hosts are kept beside the eight that fit", lambda: [len(f["evidence_all"]) for f in oh["findings"] if f.get("ft") == "legacy_tls"] == [12])

fj = {"target": {"company": "X"}, "summary": {}, "findings": [{"id": "H1", "_enriched": True, "engine_title": "Known flaw", "title": "Open servers on AWS",
      "evidence": ["192.0.2.1:443 IIS vulns:CVE-2026-0002"], "holders": ["Microsoft Corporation"],
      "what": ["The host runs IIS. **QakBot** uses it."], "why": ["It allows remote code execution. An attacker can read memory. ProxyShell applies."]}]}
CL.check(fj); f = fj["findings"][0]
ck("C1 a cloud that no evidence names leaves the title", lambda: f["title"] == "Known flaw")
ck("C2 malware without a source is removed, the rest of the text stays", lambda: f["what"] == ["The host runs IIS."])
ck("C3 'code execution' for a memory leak and a foreign exploit are removed", lambda: f["why"] == ["An attacker can read memory."])
ck("C4 evidence is never touched", lambda: f["evidence"] == ["192.0.2.1:443 IIS vulns:CVE-2026-0002"])

F2 = {"target": {"company": "X", "enrich_authors": ["deepseek-v4.1-flash-1214", "openai-gpt-oss-120b", "mistral-3-14B", "kimi-k2.6"]},
      "findings": [{"id": "H%d" % n, "title": "t", "evidence": [], "_author": m} for n, m in enumerate(["deepseek-v4.1-flash-1214", "openai-gpt-oss-120b", "mistral-3-14B", "kimi-k2.6"])]}
import enrich as EN
asked2 = []
EN._chain, EN._call = (lambda: F2["target"]["enrich_authors"]), (lambda p, model=None, timeout=None: (asked2.append((model, [x["id"] for x in F2["findings"] if "\n" + x["id"] + " " in p])) or '{"false_positives": []}', {}))
with contextlib.redirect_stderr(io.StringIO()): v = AF.audit(F2)
wrote = {x["id"]: x["_author"] for x in F2["findings"]}
ck("A1 a deck written by all four models is read, each part by another one", lambda: v["verdict"] == "clean" and sorted(i for _, x in asked2 for i in x) == sorted(wrote)
   and all(wrote[i] != m for m, x in asked2 for i in x))
ck("A2 the judge's clear yes is a flag, its doubt is not", lambda: AF.jev_flags(F2, yes=lambda s, q, c: {"H0": 0.95, "H1": 0.7, "H2": 0.02})
   == ([{"id": "H0", "reason": "judge: 95% sure that it is another company's"}], 3))
ck("A3 without a key the judge is not asked", lambda: AF.jev_flags(F2) == ([], 0))
os.environ["OPENAI_API_KEY"] = "shared"
ck("A5 the key of the other models is not sent to the judge", lambda: J.key() == "" and not J.enabled())
del os.environ["OPENAI_API_KEY"]
ck("A4 a judge that answers nonsense votes nothing", lambda: J.yes({}, {"a": "x"}, post=lambda b: {"answers": {"a": {"noul": "maybe"}}}) == {})

g = RA.derive_geopol({"target": {"company": "Example Bank", "country": "AO"}, "findings": [{"id": "H1", "sev": "HIGH", "title": "Internet-facing RDP", "evidence": []}]}, {"seed": "examplebank", "asns": [], "domains": []})
ck("R1 nobody outside Germany is told about KRITIS or BaFin", lambda: not re.search("KRITIS|BaFin|German ", json.dumps([g["exposureMap"], g["exposureEntities"], g["sectorContext"]])))
ck("R2 the country stands there by name", lambda: "Angola" in json.dumps(g["exposureMap"]))
print("ALL PASSED" if not BAD else "%d FAILED" % BAD)
sys.exit(1 if BAD else 0)
