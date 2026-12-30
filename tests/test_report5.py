"""Report 5 (PKI, crypto exposure, quantum readiness): the passive engine, end to end.

Banners are built in the shape datapedia.shodan.io documents (schema v42) and the certificate
chains are REAL X.509 generated here, so C01 is tested on parsed keys, not on a string.
"""
import ast
import datetime
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
sys.path.insert(0, SCRIPTS)

from report5 import build as B, checks as C, export as X, inventory as I, rules as R, score as S  # noqa: E402

TODAY = datetime.date(2026, 12, 19)


# ------------------------------------------------------------------ real certificates
def _chain(ca_curve=None, ca_rsa=None):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    from cryptography.x509.oid import NameOID
    ca_key = ec.generate_private_key(ca_curve) if ca_curve else rsa.generate_private_key(65537, ca_rsa or 2048)
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime(2026, 12, 1)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Example Issuing CA")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name)
          .public_key(ca_key.public_key()).serial_number(1).not_valid_before(now)
          .not_valid_after(now + datetime.timedelta(days=3650))
          .sign(ca_key, hashes.SHA256()))
    leaf = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "shop.example.com")]))
            .issuer_name(ca_name).public_key(leaf_key.public_key()).serial_number(2)
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=180))
            .sign(ca_key, hashes.SHA256()))
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM).decode()
    return [pem(leaf), pem(ca)]


def banner(ip="203.0.113.10", port=443, host="shop.example.com", versions=None, kex=None,
           chain=None, expires="20270530235959Z", issued="20261201000000Z", sig="sha256WithRSAEncryption",
           key=("rsa", 2048), cipher="TLS_AES_256_GCM_SHA384", title="", tags=None, ssh=None):
    ssl = {"versions": versions or ["-TLSv1", "-TLSv1.1", "TLSv1.2", "TLSv1.3"],
           "cipher": {"name": cipher, "bits": 256, "version": "TLSv1.3", "group": "x25519"},
           "cert": {"sig_alg": sig, "pubkey": {"type": key[0], "bits": key[1]}, "issued": issued,
                    "expires": expires, "expired": False, "fingerprint": {"sha256": "ab" * 32},
                    "issuer": {"CN": "Example Issuing CA", "O": "Example CA"},
                    "subject": {"CN": host}, "extensions": []}}
    if kex is not None:
        ssl["kex_groups"] = kex
    if chain is not None:
        ssl["chain"] = chain
    m = {"ip_str": ip, "port": port, "hostnames": [host], "timestamp": "2026-12-17T08:12:44",
         "http": {"title": title}, "tags": tags or [], "transport": "tcp"}
    if ssh:
        m["ssh"] = ssh
        return m
    m["ssl"] = ssl
    return m


def _run(*banners):
    svcs = I.services(list(banners))
    return svcs, C.run(svcs, TODAY)


def _checks(findings):
    return sorted({f["check"] for f in findings})


# ------------------------------------------------------------------ inventory
def test_disabled_protocols_are_not_offered_the_adpolice_rule():
    s = I.service(banner(versions=["-TLSv1", "-SSLv3", "-TLSv1.1", "TLSv1.2", "-TLSv1.3"]))
    assert s["tls"]["versions"] == ["TLSv1.2"]


def test_kex_groups_missing_empty_and_present_are_three_different_things():
    assert I.service(banner())["tls"]["kex_groups"] is None            # not tested
    assert I.service(banner(kex=[]))["tls"]["kex_groups"] == []          # tested, none
    assert I.service(banner(kex=["X25519MLKEM768"]))["tls"]["kex_groups"] == ["X25519MLKEM768"]


def test_the_chain_is_parsed_into_real_ca_keys():
    s = I.service(banner(chain=_chain(ca_curve=__import__(
        "cryptography.hazmat.primitives.asymmetric.ec", fromlist=["ec"]).SECP256R1())))
    assert s["chain"][1]["key"] == "ec" and s["chain"][1]["curve"] == "secp256r1"
    assert s["chain"][0]["spki_sha256"]


# ------------------------------------------------------------------ checks
def test_c01_fires_on_a_p256_ca_and_not_on_p384_or_rsa():
    from cryptography.hazmat.primitives.asymmetric import ec
    _s, f = _run(banner(chain=_chain(ca_curve=ec.SECP256R1())))
    assert "C01" in _checks(f)
    c01 = [x for x in f if x["check"] == "C01"][0]
    assert c01["evidence"]["ca_key"] == "ECDSA P-256" and c01["deadline"]["date"] == "2027-03-01"
    for ch in (_chain(ca_curve=ec.SECP384R1()), _chain(ca_rsa=3072)):
        _s, f = _run(banner(chain=ch))
        assert "C01" not in _checks(f)


def test_c01_needs_the_leaf_to_live_past_the_browser_date():
    from cryptography.hazmat.primitives.asymmetric import ec
    _s, f = _run(banner(chain=_chain(ca_curve=ec.SECP256R1()), expires="20270201000000Z"))
    assert "C01" not in _checks(f)


def test_an_unparseable_chain_is_unknown_not_clean():
    s = I.service(banner(chain=["not a pem"]))
    assert s["chain"] == []
    svcs = [dict(I.service(banner()), chain=None)]
    assert any("chain" in u["why"] for u in C.unknowns(svcs))


def test_t04_sensitive_without_pq_is_high_and_with_pq_is_clean():
    _s, f = _run(banner(host="vpn.example.com", kex=[]))
    t04 = [x for x in f if x["check"] == "T04"]
    assert t04 and t04[0]["severity"] == "high"
    _s, f = _run(banner(host="www.example.com", kex=[]))
    assert [x for x in f if x["check"] == "T04"][0]["severity"] == "medium"
    _s, f = _run(banner(kex=["X25519MLKEM768"]))
    assert "T04" not in _checks(f)
    _s, f = _run(banner(kex=None, tags=["pqc"]))
    assert "T04" not in _checks(f)


def test_untested_pq_is_an_unknown_never_a_finding():
    svcs, f = _run(banner(kex=None))
    assert "T04" not in _checks(f)
    assert any("not tested" in u["why"] for u in C.unknowns(svcs))


def test_no_tls13_is_t02_and_is_not_counted_again_as_t04():
    _s, f = _run(banner(versions=["TLSv1.2", "-TLSv1.3"], kex=[]))
    assert "T02" in _checks(f) and "T04" not in _checks(f)


def test_ssh_without_pq_kex_and_with():
    ssh_old = {"type": "ssh-rsa", "kex": {"kex_algorithms": ["curve25519-sha256", "ecdh-sha2-nistp256"]}}
    ssh_new = {"type": "ssh-ed25519", "kex": {"kex_algorithms": ["mlkem768x25519-sha256", "curve25519-sha256"]}}
    _s, f = _run(banner(port=22, ssh=ssh_old))
    assert "S01" in _checks(f) and "S02" in _checks(f)
    _s, f = _run(banner(port=22, ssh=ssh_new))
    assert "S01" not in _checks(f)


def test_certificate_hygiene_checks():
    _s, f = _run(banner(expires="20261201000000Z"))
    assert [x for x in f if x["check"] == "C06"][0]["severity"] == "medium"   # as in the findings deck
    _s, f = _run(banner(expires="20270105000000Z"))
    assert [x for x in f if x["check"] == "C06"][0]["severity"] == "medium"
    _s, f = _run(banner(issued="20260401000000Z", expires="20270501000000Z"))
    assert "C04" in _checks(f)                                   # 395 days after the 200-day cap
    _s, f = _run(banner(sig="sha1WithRSAEncryption"))
    assert "C07" in _checks(f)
    _s, f = _run(banner(versions=["TLSv1", "TLSv1.2", "TLSv1.3"]))
    assert "T01" in _checks(f)
    _s, f = _run(banner(cipher="AES256-SHA"))
    assert "T03" in _checks(f)
    _s, f = _run(banner(cipher="ECDHE-RSA-AES256-GCM-SHA384"))
    assert "T03" not in _checks(f)


def test_every_finding_carries_evidence_mode_deadline_and_regulation():
    from cryptography.hazmat.primitives.asymmetric import ec
    _s, f = _run(banner(host="vpn.example.com", kex=[], chain=_chain(ca_curve=ec.SECP256R1()),
                        sig="sha1WithRSAEncryption"))
    assert f
    for x in f:
        assert x["mode"] == "passive" and x["evidence"]["source"] == "shodan"
        assert x["evidence"].get("banner_timestamp") and x["regulation"] and x["fix"]
        assert x["severity"] in R.SEVERITIES and x["id"].startswith("R5-" + x["check"])


# ------------------------------------------------------------------ score
def test_a_pillar_with_no_check_is_not_measured_and_not_a_perfect_100():
    p = S.pillars([], 5)
    assert p["automation"]["measured"] is False and p["automation"]["score"] is None
    assert S.total(p) == 100
    assert "automation" not in S.MEASURED


def test_the_score_falls_with_findings_and_s02_is_not_double_counted():
    svcs, f = _run(banner(host="vpn.example.com", kex=[]),
                   banner(ip="203.0.113.11", port=22,
                          ssh={"type": "ssh-rsa", "kex": {"kex_algorithms": ["curve25519-sha256"]}}))
    p = S.pillars(f, len(svcs))
    assert p["pq_transport"]["score"] < 100
    no_s02 = [x for x in f if x["check"] != "S02"]
    assert S.pillars(no_s02, len(svcs)) == p, "S02 changed the score although it is Report 1's"
    assert S.grade(90) == "A" and S.grade(41) == "D" and S.grade(10) == "E"


def test_cover_numbers_count_services_and_certificates_not_findings():
    from cryptography.hazmat.primitives.asymmetric import ec
    svcs, f = _run(banner(host="vpn.example.com", kex=[], expires="20261201000000Z",
                          chain=_chain(ca_curve=ec.SECP256R1())),
                   banner(ip="203.0.113.12", host="www.example.com", kex=[]))
    h = S.headline(f, svcs)
    assert h["hndl_sensitive_services"] == 1           # vpn only; www is not sensitive
    assert h["certs_breaking"] == 1                    # C06 + C01 on ONE certificate


# ------------------------------------------------------------------ outputs
def test_build_write_and_the_cbom(tmp_path):
    from cryptography.hazmat.primitives.asymmetric import ec
    fj = {"target": {"company": "Trojan Empire", "country": "DE"},
          "crypto_services": I.services([banner(host="vpn.example.com", kex=[],
                                                chain=_chain(ca_curve=ec.SECP256R1())),
                                         banner(ip="203.0.113.11", port=22,
                                                ssh={"type": "ssh-rsa",
                                                     "kex": {"kex_algorithms": ["curve25519-sha256"]}})])}
    rep = B.write(str(tmp_path), fj, now=TODAY)
    assert rep["score"] is not None and rep["grade"] in "ABCDE"
    assert rep["pillars_not_measured"] == ["automation"] and rep["euro"] is None
    assert rep["clock"][0]["date"] >= TODAY.isoformat()
    cb = json.loads((tmp_path / "quantum_cbom.json").read_bytes())
    assert cb["bomFormat"] == "CycloneDX" and cb["specVersion"] == "1.6"
    types = {c["cryptoProperties"]["assetType"] for c in cb["components"]}
    assert {"certificate", "algorithm", "protocol"} <= types
    again = X.cbom("Trojan Empire", fj["crypto_services"], rep["generated"])
    assert again["serialNumber"] == cb["serialNumber"], "the CBOM is not deterministic"
    csv = (tmp_path / "quantum_findings.csv").read_bytes().decode()
    assert csv.splitlines()[0] == ",".join(X.CSV_COLUMNS) and len(csv.splitlines()) == len(rep["findings"]) + 1
    assert "[report5]" in B.summary_line(rep)


def test_an_empty_estate_is_an_honest_empty_report():
    rep = B.build({"target": {"company": "X"}}, now=TODAY)
    assert rep["services"] == 0 and rep["findings"] == [] and rep["cover"]["certs_breaking"] == 0


# ------------------------------------------------------------------ doctrine and wiring
def _src(*p):
    return open(os.path.join(SCRIPTS, *p), "rb").read().decode("utf-8")


def test_report5_sends_no_packet_and_calls_no_model():
    """Passive by default (spec principle 1) and deterministic (principle 5): no module in the
    package imports a network or model client."""
    banned = {"socket", "urllib", "requests", "http", "ssl", "shodan", "enrich", "subprocess"}
    for fn in os.listdir(os.path.join(SCRIPTS, "report5")):
        if not fn.endswith(".py"):
            continue
        tree = ast.parse(_src("report5", fn))
        for node in ast.walk(tree):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            for n in names:
                assert n.split(".")[0] not in banned, "%s imports %s" % (fn, n)


def test_recon_hands_report5_only_the_owned_hosts():
    src = _src("shodan_recon.py")
    body = src[src.index("def run(ident, F, audience"):]
    assert '"crypto_services": _crypto_services(hosts)' in body
    assert body.index("ident[\"scanned_ips\"] = sorted(hosts.keys())") < body.index('"crypto_services"'), \
        "Report 5 must read the host set AFTER the last ownership gate"


def test_the_assessment_writes_report5_and_survives_its_failure():
    src = _src("run_assessment.py")
    i = src.index("from report5 import build as _r5")
    assert "_r5.write(a.outdir, fj, prefix=safe)" in src[i:i + 300]
    assert src.rfind("try:", 0, i) > src.rfind("\n\n", 0, i), "report5 is not inside its own try"
    assert src.index('"geopol.json"),"w")') < i


# ------------------------------------------------------------------ 20 Dec 2026: the report the customer sees
def test_one_certificate_on_many_hosts_is_one_finding():
    """verint.com: 376 services, 1,030 findings, because one certificate behind a load balancer was
    a finding on every address. A certificate is one fix."""
    b1 = banner(ip="203.0.113.10", key=("rsa", 2048))
    b2 = banner(ip="203.0.113.11", key=("rsa", 2048))           # same fingerprint ("ab"*32)
    _s, f = _run(b1, b2)
    c03 = [x for x in f if x["check"] == "C03"]
    assert len(c03) == 1 and c03[0]["asset"]["hosts_n"] == 2, c03
    t04_like = [x for x in f if x["check"] == "T02"]
    assert not t04_like                                           # both offer TLS 1.3


def test_the_customer_files_carry_the_company_name(tmp_path):
    rep = B.write(str(tmp_path), {"target": {"company": "X"}, "crypto_services": []}, now=TODAY,
                  prefix="verint.com")
    assert (tmp_path / "verint.com_Quantum_CBOM.json").exists()
    assert (tmp_path / "verint.com_Quantum_Findings.csv").exists()
    assert (tmp_path / "quantum.json").exists() and rep["services"] == 0


def test_the_sample_report_renders_into_a_nine_slide_deck(tmp_path):
    """READ THE DELIVERED ARTIFACT (class 49): the deck builds from the committed sample, has the
    nine slides of spec section 8, and leaks no placeholder."""
    import shutil
    import subprocess
    import zipfile
    if not shutil.which("node"):
        pytest.skip("node not on PATH")
    out = tmp_path / "q.pptx"
    r = subprocess.run(["node", os.path.join(SCRIPTS, "build_quantum_deck.js"),
                        os.path.join(SCRIPTS, "..", "sample", "quantum.sample.json"), str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if "Cannot find module 'pptxgenjs'" in (r.stderr or ""):
        pytest.skip("pptxgenjs not resolvable here (the gate image sets NODE_PATH)")
    assert r.returncode == 0, r.stderr[-600:]
    z = zipfile.ZipFile(str(out))
    slides = [n for n in z.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
    assert len(slides) == 9, slides
    text = " ".join(z.read(n).decode("utf-8") for n in slides)
    for bad in ("undefined", "NaN", "[object Object]", "null /"):
        assert bad not in text, bad
    assert "Crypto Exposure and Quantum Readiness" in text and "Trojan Empire" in text


def _fills(path):
    import collections
    import re
    import zipfile
    z = zipfile.ZipFile(str(path))
    n = collections.Counter()
    for name in z.namelist():
        if name.startswith("ppt/slides/slide") and name.endswith(".xml"):
            n.update(re.findall(r'srgbClr val="(\w{6})"', z.read(name).decode("utf-8")))
    cover = z.read("ppt/slides/slide1.xml").decode("utf-8")
    return n, re.search(r"<p:bg>.*?srgbClr val=\"(\w{6})\"", cover, re.S).group(1)


def test_the_quantum_deck_wears_the_same_colours_as_the_findings_deck(tmp_path):
    """28 Dec 2026, the operator: "the colors are not S4biz like the rest of the presentations".
    Every colour was mapped; the deck led with the theme's SECOND one. Built with a partner theme
    whose three stops are unmistakable, both covers and both leading colours must agree."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node not on PATH")
    theme = tmp_path / "theme.json"
    theme.write_text(json.dumps({"name": "P", "wordmark": "P", "powered_by": "Powered by cybergod.ai",
                                 "palette": {"brandLight": "11AA22", "brandMid": "BB00BB",
                                             "brandDark": "223344"}}), encoding="utf-8")
    seen = {}
    for script, sample in (("build_quantum_deck.js", "quantum.sample.json"),
                           ("build_findings_deck.js", "findings.sample.json")):
        out = tmp_path / (script + ".pptx")
        r = subprocess.run(["node", os.path.join(SCRIPTS, script),
                            os.path.join(SCRIPTS, "..", "sample", sample), str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, env=dict(os.environ, BRAND_THEME=str(theme)))
        if "Cannot find module 'pptxgenjs'" in (r.stderr or ""):
            pytest.skip("pptxgenjs not resolvable here (the gate image sets NODE_PATH)")
        assert r.returncode == 0, r.stderr[-600:]
        seen[script] = _fills(out)
        import zipfile
        text = "".join(zipfile.ZipFile(str(out)).read(n).decode("utf-8")
                       for n in zipfile.ZipFile(str(out)).namelist() if n.startswith("ppt/slides/slide"))
        assert "cybergod" not in text.lower() and "Powered by herkos.net" in text, script
    (q, q_bg), (f, f_bg) = seen["build_quantum_deck.js"], seen["build_findings_deck.js"]
    assert q_bg == f_bg == "11AA22", (q_bg, f_bg)
    assert q["BB00BB"] == 0 and q["11AA22"] > 10 and q["223344"] > 10, dict(q)


def test_the_main_report_is_herkos_findings_in_name_and_inside():
    run, deck = _src("run_assessment.py"), _src("build_findings_deck.js")
    assert '_Herkos_Findings{_L}.pptx' in run and "Shodan_Findings" not in run + deck + _src("demo_build.py")
    assert 's.addText("HERKOS FINDINGS"' in deck and '" Herkos Findings"' in deck
    for gone in ("Shodan external", "via Shodan", "Shodan host-record", "Shodan matches"):
        assert gone not in deck, gone


def test_prose_written_by_the_shards_is_not_reported_as_not_used():
    """microsoft.com: 16 of 16 findings written by four models, and the run ended "not used"."""
    run = _src("run_assessment.py")
    assert 'qwen_used=bool(q.get("status") == "ok" or _authors)' in run
    assert run.index("_authors = [") < run.index('evt="assess_done"') < run.index('_pg("AI enrichment: "')


def test_the_assessment_builds_the_deck_and_lists_every_file():
    src = _src("run_assessment.py")
    assert '"build_quantum_deck.js", os.path.join(a.outdir,"quantum.json"), d6' in src
    assert "_decks.append((ok6,d6))" in src
    assert "prefix=safe" in src and src.index('    safe = "".join(') < src.index("prefix=safe")
    main = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), "rb").read().decode("utf-8")
    assert '"*' + B.CBOM_SUFFIX + '"' in main and '"*' + B.CSV_SUFFIX + '"' in main
    assert B.CBOM_SUFFIX.lower() in main and B.CSV_SUFFIX.lower() in main, "download allow-list"
