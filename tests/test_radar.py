"""The CVE Radar, the slide it makes in the report, and the security notices of the Sales campaign.

The rows are real rows of CISA's public list of 29 December 2026; the companies, addresses and people are invented. What
these tests hold:
  * code ranks, no model does; a source that is silent is named and its last copy is used;
  * "vulnerable" is said only when the version or Shodan's own test says it, never because a product answers;
  * a server belongs to whoever stands in its certificate, never to the network it hangs on;
  * a notice leaves after a person said yes, with the vendor's link, without a price or a threat, and not when it is closed.
"""
import datetime
import gzip
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENG = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (ENG, os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import kev  # noqa: E402
import products  # noqa: E402
import radar  # noqa: E402
import test_campaign as TC  # noqa: E402

C, Google, ME, NOW, ORG, ready = TC.C, TC.Google, TC.ME, TC.NOW, TC.ORG, TC.ready          # C is its fixture

DAY = datetime.date(2027, 1, 12)


def row(cve, vendor, product, added, notes, ransom="Unknown", text="A flaw."):
    return {"cveID": cve, "vendorProject": vendor, "product": product, "dateAdded": added, "notes": notes, "knownRansomwareCampaignUse": ransom,
            "shortDescription": text}


KEV = {r["cveID"]: r for r in (
    row("CVE-2026-145717", "F5", "BIG-IP APM", "2026-12-09", "BOD 26-04: https://www.cisa.gov/x ; https://my.f5.com/manage/s/article/K000163963 ; https://nvd.nist.gov/vuln/detail/CVE-2026-145717"),
    row("CVE-2026-123903", "Broadcom", "VMware vCenter Server", "2026-12-15", "https://support.broadcom.com/web/ecx/39627"),
    row("CVE-2025-29927", "Vercel", "Next.js", "2026-12-16", "https://github.com/vercel/next.js/security/advisories/GHSA-f82v-jwr5-mffw"),
    row("CVE-2026-145459", "Apple", "iOS and iPadOS", "2026-12-22", "https://support.apple.com/en-us/150281"),
    row("CVE-2020-15175", "GLPI Project / Teclib", "GLPI", "2026-12-29", "https://github.com/glpi-project/glpi/security/advisories/GHSA-rm52-jx9h-rwcp"))}
EUVD = [{"aliases": "CVE-2026-94182\nGHSA-x\n", "enisaIdVendor": [{"vendor": {"name": "PaperCut"}}], "exploitedSince": "Dec 30, 2026, 12:00:00 AM", "baseScore": 9.3,
         "description": "A weak authentication in PaperCut NG/MF.", "references": "https://www.papercut.com/kb/Main/security-bulletin-dec-2026/\n"},
        {"aliases": "CVE-2026-145717\n", "enisaIdVendor": [{"vendor": {"name": "F5"}}], "exploitedSince": "Dec 9, 2026, 12:00:00 AM", "description": "x", "references": ""}]
RSS = ("<rss><channel><item><title>[NEU] [hoch] VMware vCenter: Schwachstelle</title><link>https://wid.cert-bund.de/1</link><category>hoch</category></item>"
       "<item><title>[NEU] [mittel] GLPI: x</title><link>https://wid.cert-bund.de/2</link><category>mittel</category></item></channel></rss>")
CSV = "#model_version:v2026,score_date:2027-01-12\ncve,epss,percentile\nCVE-2026-145717,0.9,0.99\nCVE-2020-15175,0.2,0.9\nCVE-1999-0001,0.1,0.2\n"


def nvd(cve):
    return {"vulnerabilities": [{"cve": {"id": cve, "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.8}}]}, "configurations": [{"nodes": [{"cpeMatch": [
        {"vulnerable": True, "criteria": "cpe:2.3:a:f5:big-ip_access_policy_manager:*:*:*:*:*:*:*:*", "versionStartIncluding": "17.1.0", "versionEndExcluding": "17.1.3"}]}]}]}}]}


def adp(cve):
    yes = cve == "CVE-2026-145717"
    return {"containers": {"adp": [{"metrics": [{"other": {"type": "ssvc", "content": {"options": [{"Exploitation": "active"}, {"Automatable": "yes" if yes else "no"},
                                                                                                 {"Technical Impact": "total" if yes else "partial"}]}}}]}]}}


def advisory(cve, pkg, sev, day, epss, summary="A flaw", **more):
    return dict({"cve_id": cve, "ghsa_id": "GHSA-" + pkg, "severity": sev, "published_at": day + "T10:00:00Z", "summary": summary, "epss": {"percentage": epss}, "html_url": "https://github.com/advisories/GHSA-x",
                 "vulnerabilities": [{"package": {"name": pkg, "ecosystem": "npm"}, "first_patched_version": "7.18.5"}]}, **more)


GHSA = [advisory("CVE-2026-139995", "react-router", "high", "2026-12-01", 0.017), advisory("CVE-2026-139998", "react-router", "high", "2026-12-01", 0.010), advisory("CVE-2026-139996", "react-router", "high", "2026-12-01", 0.009),
        advisory(None, "next", "critical", "2026-10-22", 0.0), advisory("CVE-2025-29927", "next", "critical", "2026-12-01", 0.99), advisory("CVE-2026-9", "vue", "high", "2026-01-01", 0.9),
        advisory("CVE-2026-10", "somebodys-toy", "critical", "2026-12-20", 0.9), advisory("CVE-2026-11", "express", "critical", "2026-12-20", 0.9, withdrawn_at="2026-12-21T00:00:00Z")]


def world(down=()):
    def get(url):
        for k, v in ((kev.URL, json.dumps({"dateReleased": "2027-01-11", "vulnerabilities": list(KEV.values())})), (radar.EUVD, json.dumps(EUVD)), (radar.EPSS, gzip.compress(CSV.encode())),
                     (radar.BSI, RSS), ("https://api.github.com/advisories", json.dumps(GHSA)), (radar.NVD, json.dumps(nvd(url.split("=")[-1]))),
                     ("https://raw.githubusercontent.com/cisagov/vulnrichment/", json.dumps(adp(url.split("/")[-1][:-5])))):
            if url.startswith(k):
                if k in down:
                    raise OSError("down")
                return v if isinstance(v, bytes) else v.encode()
        raise AssertionError(url)
    return get


@pytest.fixture()
def R(tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_CACHE", str(tmp_path / "radar.json"))
    monkeypatch.setenv("KEV_CACHE", str(tmp_path / "kev.json"))
    monkeypatch.setattr(kev, "_MEM", {})
    radar.refresh(get=world(), now=NOW, sleep=lambda s: None)
    return radar


def test_code_ranks_and_says_why(R):
    d = R.load()
    top = {r["cve"]: r for r in d["rows"]}
    f5 = top["CVE-2026-145717"]
    assert d["rows"][0]["cve"] == "CVE-2026-145717" and f5["key"] == "f5_bigip" and f5["eu"] and f5["epss"] == 0.9
    assert f5["link"] == "https://my.f5.com/manage/s/article/K000163963", "the vendor's page, not CISA's own and not NVD"
    assert f5["score"] == 25 + 14 + 5 + 15 + 3 + 5 + 5 and len(f5["why"]) == 7 and f5["auto"] and f5["total"]
    assert top["CVE-2026-123903"]["bsi"] == "https://wid.cert-bund.de/1" and not top["CVE-2020-15175"]["bsi"], "only high and critical warnings"
    assert top["CVE-2026-94182"]["name"] == "PaperCut", "Europe's list adds what CISA does not have"
    assert not top["CVE-2026-145459"]["visible"] and top["CVE-2026-145459"]["score"] < top["CVE-2020-15175"]["score"]
    assert all(v["ok"] for v in d["sources"].values()) and set(d["sources"]) == {"CISA", "ENISA", "EPSS", "BSI", "NVD", "Vulnrichment", "GitHub"}


def test_a_silent_source_keeps_its_last_copy_and_is_named(R):
    d = R.refresh(get=world(down=(radar.EPSS, radar.BSI)), now=NOW + 86400, sleep=lambda s: None)
    assert d["sources"]["EPSS"]["ok"] is False and d["sources"]["EPSS"]["date"] == "2027-01-12"
    assert next(r for r in d["rows"] if r["cve"] == "CVE-2026-145717")["epss"] == 0.9


def test_two_of_one_product_and_thirty_at_most():
    many = {"CVE-2026-%05d" % i: row("CVE-2026-%05d" % i, "Fortinet" if i < 9 else "Vendor%d" % i, "FortiOS" if i < 9 else "Thing", "2027-01-01", "") for i in range(1, 60)}
    got = radar.rank(many, {}, {}, [], {}, DAY)
    assert len(got) == 30 and sum(r["key"] == "fortigate" for r in got) == 2


def test_php2shell_is_on_the_list_and_old_ransomware_flaws_do_not_push_it_out():
    """31 December 2026, real numbers: PHP2Shell (on CISA's list since 26 October, 100 % chance, four million servers) was missing, and ten flaws from 2023 to 2025 stood there."""
    today = datetime.date(2026, 12, 31)
    k = {"CVE-2026-109618": row("CVE-2026-109618", "PHP Group", "PHP", "2026-10-26", ""), "CVE-2026-119977": row("CVE-2026-119977", "WordPress", "WordPress Core", "2026-11-03", ""),
         "CVE-2026-125615": row("CVE-2026-125615", "Six Apart", "Movable Type", "2026-12-23", "")}
    for i, (v, p) in enumerate((("Citrix", "NetScaler"), ("SAP", "NetWeaver"), ("Veeam", "Backup"), ("Atlassian", "Confluence"), ("F5", "BIG-IP"), ("Palo Alto Networks", "PAN-OS"), ("Ivanti", "Endpoint Manager Mobile (EPMM)"),
                                ("Microsoft", "SharePoint"), ("Progress", "MOVEit"), ("JetBrains", "TeamCity"), ("QNAP", "QTS"), ("SonicWall", "SonicOS"))):
        k["CVE-2023-%04d" % (4000 + i)] = row("CVE-2023-%04d" % (4000 + i), v, p, "2023-10-18", "", "Known")
    full = {c: {"auto": True, "total": True} for c in k}
    got = radar.rank(k, {}, dict({c: 1.0 for c in k}, **{"CVE-2026-119977": 0.58, "CVE-2026-125615": 0.82}), [], {}, today, full)
    pos = {r["cve"]: i for i, r in enumerate(got)}
    assert pos["CVE-2026-109618"] == 0 and got[0]["key"] == "php" and got[0]["visible"], "four million servers before seven hundred"
    assert pos["CVE-2026-119977"] <= 2 and sum(r["old"] for r in got) == radar.OLD_MOST == 8 and all(not r["old"] for r in got[:3])


def test_react_router_is_watched_and_never_called_used(R):
    d = R.load()
    w = [(r["name"], r["cve"]) for r in d["watch"]]
    assert w[0] == ("next", "") and w[1:] == [("react-router", "CVE-2026-139995"), ("react-router", "CVE-2026-139998")], "two of one part, no toy, nothing withdrawn, nothing old, and what is on the used list does not stand here"
    assert not {r["cve"] for r in d["watch"]} & {r["cve"] for r in d["rows"] if r["cve"]} and d["watch"][1]["fixed"] == ["7.18.5"]
    assert "react_router" in products.match({"product": "nginx", "http": {"title": "Shop", "html": "<script>window.__reactRouterContext = {}</script>"}})
    assert "react_router" not in products.match({"product": "nginx", "http": {"title": "An article about React Router"}})


@pytest.mark.parametrize("rec,level", [
    ({"product": "F5 BIG-IP", "vulns": {"CVE-2026-145717": {"verified": True}}}, "tested"),
    ({"product": "F5 BIG-IP", "vulns": {"CVE-2026-145717": {"verified": False}}}, "version"),
    ({"product": "F5 BIG-IP", "cpe23": ["cpe:2.3:a:f5:big-ip_access_policy_manager:17.1.2"]}, "version"),
    ({"product": "F5 BIG-IP", "cpe23": ["cpe:2.3:a:f5:big-ip_access_policy_manager:17.1.3"]}, ""),
    ({"product": "F5 BIG-IP", "cpe23": ["cpe:2.3:a:f5:big-ip_access_policy_manager"]}, "product"),
    ({"http": {"title": "BIG-IP logout page"}}, "product"),
    ({"product": "nginx", "data": "our article about F5 BIG-IP"}, ""),
])
def test_how_much_a_record_says(R, rec, level):
    assert R.evidence(rec, R.find("CVE-2026-145717")) == level


def test_where_the_enrichment_of_one_flaw_lies():
    assert radar.adp_url("CVE-2026-145717").endswith("/develop/2026/145xxx/CVE-2026-145717.json") and radar.adp_url("CVE-2020-0342").endswith("/2020/0xxx/CVE-2020-0342.json")
    assert radar.read_adp({}) is None


def test_out_of_support_needs_a_version_and_a_date(monkeypatch):
    import eol
    import shodan_recon as SR
    t = {"php": eol.read({"result": {"releases": [{"name": "8.4", "isEol": False, "eolFrom": "2028-12-31"}, {"name": "8.1", "isEol": True, "eolFrom": "2025-12-31"}]}})}
    assert eol.ended("php", "8.1.27", t) == ("8.1", "2025-12-31") or eol.ended("php", "8.1.27", t) == ["8.1", "2025-12-31"]
    assert eol.ended("php", "8.4.2", t) is None and eol.ended("php", "8.10.1", t) is None and eol.ended("php", "", t) is None and eol.ended("perl", "5", t) is None
    monkeypatch.setattr(eol, "load", lambda *a, **k: t)
    m = {"port": 443, "product": "nginx", "cpe23": ["cpe:2.3:a:php:php:8.1.27"]}
    assert eol.hit(m) == ("php", "8.1.27", "2025-12-31") and ("HIGH", "eol_software") in SR.classify_all(m)
    assert ("HIGH", "eol_software") not in SR.classify_all(dict(m, cpe23=["cpe:2.3:a:php:php:8.4.2"]))
    assert all("_" not in v or v.islower() for v in eol.CPE.values())


def test_versions():
    r = {"exact": "", "from": "8.1.0", "below": "8.1.29", "upto": ""}
    assert radar.inside("8.1.28", r) and radar.inside("8.1", r) and not radar.inside("8.1.29", r) and not radar.inside("8.0.30", r) and not radar.inside("", r)
    assert not radar.inside("9", {"exact": "", "from": "", "below": "", "upto": ""}), "a range without an end says nothing"


def test_the_block_of_the_report(R):
    b = R.report({"192.0.2.1": [{"product": "F5 BIG-IP"}], "192.0.2.2": [{"product": "F5 BIG-IP", "vulns": {"CVE-2026-145717": {"verified": True}}}], "192.0.2.3": [{"product": "nginx"}]})
    assert [r["cve"] for r in b["rows"]] == ["CVE-2026-145717"] and b["checked"] == len(R.top())
    r = b["rows"][0]
    assert (r["level"], r["hosts"], r["maybe"]) == ("tested", ["192.0.2.2"], ["192.0.2.1"]) and r["because"] and r["do"] and r["help"]


def test_without_a_list_nothing_is_called_clean(tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_CACHE", str(tmp_path / "none.json"))
    assert radar.report({"192.0.2.1": [{"product": "F5 BIG-IP"}]}) == {"date": "", "checked": 0, "rows": [], "sources": {}}


def test_the_product_table():
    assert len({p.key for p in products.TABLE}) == len(products.TABLE)
    for cve, key in (("CVE-2026-145717", "f5_bigip"), ("CVE-2026-123903", "vcenter"), ("CVE-2025-29927", "nextjs"), ("CVE-2020-15175", "glpi")):
        assert products.of_flaw(KEV[cve]["vendorProject"], KEV[cve]["product"]).key == key
    assert products.of_flaw("F5", "AI Guardrails and Red Team") is None and products.of_flaw("Linux", "Kernel") is None
    assert products.match({"ssl": {"cert": {"subject": {"CN": "HX-DMZ", "O": "FireEye"}}}}) == ["trellix_hx"]


# ---------------------------------------------------------------- security notices
def rec(ip, name, **kw):
    r = {"ip_str": ip, "port": 443, "product": "F5 BIG-IP", "timestamp": "2027-01-10T08:00:00", "org": "Big Line Telecom",
         "ssl": {"cert": {"subject": {"CN": name, "O": "Acme Bank SA"}}}, "hostnames": ["host-1-2-3.bigline.example"]}
    r.update(kw)
    return r


class Shodan:
    def __init__(self, *matches, code=200):
        self.matches, self.code, self.asked, self.closed = list(matches), code, [], False

    def __call__(self, path, q):
        self.asked.append((path, q))
        if self.code != 200:
            return self.code, {"error": "Access denied (403 Forbidden)"}
        if path.endswith("/count"):
            return 200, {"total": 7}
        if path.endswith("/search"):
            return 200, {"matches": self.matches if q["page"] == 1 and "title" in q["query"] else [], "total": 1}
        ip = path.rsplit("/", 1)[1]
        return 200, {"ip_str": ip, "data": [] if self.closed else [m for m in self.matches if m["ip_str"] == ip]}


def notices(C, R, country="AO", *matches):
    from app.campaign import notice
    ready(C, country)
    C.store.run("UPDATE sc_campaigns SET kind='notice', flaw=? WHERE id='k1'", json.dumps(notice.chosen("CVE-2026-145717", "f5_bigip")))
    sh = Shodan(*(matches or [rec("192.0.2.10", "vpn.acmebank.example"), rec("192.0.2.11", "mail.acmebank.example", port=8443)]))
    camp = lambda: C.store.one("SELECT * FROM sc_campaigns WHERE id='k1'")          # noqa: E731
    C.finder.hunt(camp(), get=sh)
    return notice, sh, camp


def site(q):
    return {"ok": True, "data": {"website": "https://www.acmebank.example", "country": "Angola"}, "seen": [
        {"url": "https://www.acmebank.example/contactos", "title": "", "text": "Banco Acme. geral@acmebank.example"}]}


def staff(c):
    return {"people": [{"slot": "CISO", "name": "Ana Teste", "role": "Head of information security", "url": "https://www.linkedin.com/in/ana", "how": "t", "addrs": ["ana.teste@acmebank.example"]}],
            "why": {}, "shape": "first.last", "off": ""}


def full(C, R, country="CV"):
    n, sh, camp = notices(C, R, country)
    co = C.store.one("SELECT * FROM sc_companies")
    assert n.check(co, camp(), lambda q: dict(site(q), data=dict(site(q)["data"], country=C.rules.NAMES[country]))) == "good"
    C.worker.search_people(C.store.one("SELECT * FROM sc_companies"), camp(), NOW, staff)
    return n, sh, camp


def test_the_owner_is_who_stands_in_the_certificate(C, R):
    n, _sh, _c = notices(C, R, "AO", rec("192.0.2.10", "vpn.acmebank.example"), rec("192.0.2.11", "*.acmebank.example"), rec("192.0.2.12", "FGT60F-serial"),
                         rec("192.0.2.13", "vpn.shut.example", timestamp="2026-10-01T00:00:00"), rec("192.0.2.14", "192-0-2-14.bigline.example"))
    cs = C.store.rows("SELECT name, domain, facts, source, country FROM sc_companies")
    assert [(c["name"], c["domain"], c["country"], c["source"]) for c in cs] == [("Acme Bank SA", "acmebank.example", "AO", "Shodan")], cs
    assert [h["ip"] for h in json.loads(cs[0]["facts"])["hits"]] == ["192.0.2.10", "192.0.2.11"], "one company, one letter, both servers"
    assert "2 servers name nobody" in C.store.one("SELECT line FROM sc_log WHERE line LIKE '%records read%'")["line"]


def test_a_refused_search_pauses_and_says_why(C, R):
    n, _sh, camp = notices(C, R)
    n.hunt(camp(), Shodan(code=403))
    assert camp()["state"] == "paused" and "paid plan" in camp()["note"]


def test_a_closed_country_gets_a_warning_without_an_offer_and_people_by_linkedin(C, R):
    full(C, R)
    ms = C.store.rows("SELECT * FROM sc_msgs ORDER BY channel")
    assert [(m["channel"], m["rcpt"], m["step"]) for m in ms] == [("email", "abuse@acmebank.example", 0), ("linkedin", "https://www.linkedin.com/in/ana", 0)]
    b = ms[0]["body"]
    for x in ("192.0.2.10:443", "192.0.2.11:8443", "CVE-2026-145717", "https://my.f5.com/manage/s/article/K000163963", "Não acedemos", "A versão não é visível"):
        assert x in b, x
    assert "gratuita" not in b and "192.0.2" not in ms[1]["body"] and "CVE" not in ms[1]["body"], "the details stay in the security mailbox"
    assert ms[0]["state"] == "draft", "a person reads it first"


def test_an_open_country_gets_free_help_a_reminder_and_the_person_by_mail(C, R):
    full(C, R, "GB")
    ms = C.store.rows("SELECT * FROM sc_msgs WHERE channel='email' ORDER BY rcpt, step")
    assert [(m["rcpt"], m["step"]) for m in ms] == [("abuse@acmebank.example", 0), ("abuse@acmebank.example", 1), ("ana.teste@acmebank.example", 0), ("ana.teste@acmebank.example", 1)]
    assert "Our help with these steps is free" in ms[0]["body"]


def test_every_language_passes_its_own_check(C, R):
    from app.campaign import notice as n
    r = dict(n.chosen("CVE-2026-145717", "f5_bigip"), ransomware=True)
    for lang in n.T:
        assert set(n.T[lang]) == set(n.T["en"])
        for lev in ("tested", "version", "product"):
            for offer in (True, False):
                for step in (0, 1):
                    m = dict(n.mail(step, r, [{"ip": "192.0.2.%d" % i, "port": 443, "level": lev, "seen": "2027-01-10", "name": "vpn.acmebank.example"} for i in range(5)], "Acme Bank SA",
                                    {"name": "Ana Teste"}, lang, "Eva Example", "https://herkos.net/s/1", "Street 1, Town", offer), step=step, template="notice")
                    assert n.wrong(m, "Eva Example", "https://herkos.net/s/1", "Street 1, Town") == [], (lang, lev, step)
        assert 0 < len(n.note({"name": "Ana Teste"}, "Acme Bank SA", "abuse@acmebank.example", "Eva Example", lang)) <= 200


@pytest.mark.parametrize("add,word", [("\nOur price is 100.", "price"), ("\nYou were hacked.", "hacked"), ("\nhttps://herkos.net/demo", "one link"), (" \u2014 ", "long dash")])
def test_a_notice_is_no_threat_and_no_advert(C, R, add, word):
    full(C, R)
    m = C.store.one("SELECT * FROM sc_msgs WHERE channel='email'")
    m["body"] = m["body"].replace("Bom dia,", "Bom dia," + add)
    assert any(word in x for x in C.mailer._wrong(m, C.store.settings(ORG)["address"])), add


def leave(C, sh, g=None):
    g = g or Google()
    return C.mailer.send_next(ME, NOW, g.send, g.fetch, look=sh), g


def test_it_leaves_after_a_yes_and_only_while_the_server_still_shows_it(C, R):
    _n, sh, _camp = full(C, R)
    assert leave(C, sh)[0] == "", "nobody said yes yet"
    i = C.store.one("SELECT id FROM sc_msgs WHERE channel='email'")["id"]
    assert C.mailer.approve([i], ME, ORG)[0] == 1
    sent, g = leave(C, sh)
    assert sent == i and g.out[0][0] == "abuse@acmebank.example"
    assert C.store.one("SELECT due FROM sc_msgs WHERE channel='linkedin'")["due"] == NOW + 86400


def test_closed_meanwhile_means_no_letter_and_silence_means_wait(C, R):
    _n, sh, _camp = full(C, R)
    i = C.store.one("SELECT id FROM sc_msgs WHERE channel='email'")["id"]
    C.mailer.approve([i], ME, ORG)
    assert leave(C, Shodan(code=500))[0] == "" and C.store.one("SELECT state FROM sc_msgs WHERE id=?", i)["state"] == "approved"
    C.store.run("UPDATE sc_msgs SET due=? WHERE id=?", NOW, i)
    sh.closed = True
    assert leave(C, sh)[0] == "" and C.store.one("SELECT state FROM sc_msgs WHERE id=?", i)["state"] == "cancelled"


def test_no_such_mailbox_the_next_one_is_tried(C, R):
    _n, sh, _camp = full(C, R)
    C.mailer.approve([m["id"] for m in C.store.rows("SELECT id FROM sc_msgs WHERE channel='email'")], ME, ORG)
    _s, g = leave(C, sh)
    g.comes("mailer-daemon@googlemail.com", "Delivery failed", "abuse@acmebank.example does not exist")
    C.mailer.read(ME, NOW, g.fetch)
    m = C.store.one("SELECT rcpt, state FROM sc_msgs WHERE channel='email'")
    assert (m["rcpt"], m["state"]) == ("security@acmebank.example", "approved")


def test_a_customer_of_ours_is_called_not_mailed(C, R):
    n, _sh, camp = notices(C, R)
    C.pipeline.create("Acme Bank SA", owner=ME, track="herkos", domain="acmebank.example")
    assert n.check(C.store.one("SELECT * FROM sc_companies"), camp(), site) == "notforus"
    assert "call them" in C.store.one("SELECT why FROM sc_companies")["why"]


def test_the_people_of_a_notice_guard_and_repair(C, R):
    from app.campaign import notice as n
    for role, slot in (("Chief Information Security Officer", "CISO"), ("Head of Information Security", "CISO"), ("CIO", "IT"), ("Diretor de TI", "IT"), ("IT-Leiter", "IT"),
                       ("Chief Executive Officer", "OWNER"), ("Head of Sales", ""), ("Security intern", "")):
        assert n.slot_of(role) == slot, role
    notices(C, R)
    G, asked = C.people.graph(), []

    def fake(name, domain, title, *a, **k):
        asked.append((title, G.WHAT["VP"], G.PM.slot_of("CISO"), G.PM.slot_of("Head of Sales")))
        return {"profiles": [{"slot": "VP", "name": "Ana Teste", "role": "CISO", "source": "", "how": "t", "addresses": []}], "why": {"HR": "none"}, "shape": "", "off": ""}
    old, G.find = G.find, fake
    try:
        r = C.people.find(C.store.one("SELECT * FROM sc_companies"))
    finally:
        G.find = old
    assert asked[0][0] == "security" and "CISO" in asked[0][1] and asked[0][2:] == ("VP", "") and r["people"][0]["slot"] == "CISO" and r["why"] == {"OWNER": "none"}
    assert G.PM.slot_of("Head of Sales") == "HR", "the partner campaign has its own three people back"


def test_the_routes(C, R):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(C.api.build_router(*[lambda: ME] * 4))
    c = TestClient(app)
    rows = c.get("/api/campaign/radar").json()["rows"]
    assert rows[0]["findable"] and not next(r for r in rows if r["cve"] == "CVE-2026-145459")["findable"]
    ok = c.post("/api/campaign/campaigns", json={"name": "F5 Angola", "countries": ["Angola"], "cve": "CVE-2026-145717", "key": "f5_bigip"}).json()
    assert ok["kind"] == "notice" and ok["flaw"]["name"] == "F5 BIG-IP"
    assert c.post("/api/campaign/campaigns", json={"name": "x", "countries": ["AO"], "cve": "CVE-2026-145459", "key": ""}).status_code == 400
    assert c.post("/api/campaign/campaigns", json={"name": "Partners", "countries": ["GB"]}).json()["kind"] == ""


def test_the_key_never_stands_in_a_fault(C, R, monkeypatch):
    import requests
    from app.campaign import notice as n
    monkeypatch.setenv("SHODAN_API_KEY", "placeholder")

    def boom(url, **k):
        raise requests.ConnectionError("GET %s?key=%s" % (url, k["params"]["key"]))
    monkeypatch.setattr(requests, "get", boom)
    with pytest.raises(RuntimeError) as e:
        n.shodan("/shodan/host/count", query="x")
    assert "placeholder" not in str(e.value) and e.value.__suppress_context__


def test_an_old_database_gets_the_new_columns(C, tmp_path):
    import sqlite3
    p = str(tmp_path / "old.sqlite")
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE sc_campaigns(id TEXT PRIMARY KEY, org TEXT, name TEXT, sender TEXT, state TEXT, countries TEXT, types TEXT, sources TEXT, max_companies INTEGER, created REAL, by TEXT, "
              "started REAL NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', hunted REAL NOT NULL DEFAULT 0)")
    c.execute("INSERT INTO sc_campaigns(id) VALUES ('k')")
    c.commit()
    c.close()
    os.environ["CAMPAIGN_DB"] = p
    assert C.store.one("SELECT kind, flaw FROM sc_campaigns") == {"kind": "", "flaw": ""}


def test_ship_proves_the_new_engine_files_and_the_worker_keeps_the_list(C, monkeypatch):
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    for f in ("products.py", "radar.py", "kev.py"):
        assert '"scripts/%s"' % f in src, f
    got = []
    monkeypatch.setattr(C.worker, "radar_now", lambda: got.append(1))
    monkeypatch.setattr(C.worker, "_next", {})
    C.worker.tick(time.time())
    assert got == [1]


def test_a_flaw_in_the_news_is_never_hidden(R):
    """CVE-2026-149566, 2 Jan 2027: on CISA's list since 30 Dec and in the press, and the page did not show it, because two flaws of vCenter stood there already."""
    k = dict(KEV)
    for c, d in (("CVE-2026-123890", "2026-12-01"), ("CVE-2026-149566", "2026-12-30")):
        k[c] = row(c, "Broadcom", "VMware vCenter Server", d, "https://support.broadcom.com/x")
    rows = radar.rank(k, {}, {"CVE-2026-123890": 0.9, "CVE-2026-123903": 0.9}, [], {}, DAY)
    shown = {r["cve"] for r in rows}
    assert "CVE-2026-149566" not in shown and [r["also"] for r in rows if r["key"] == "vcenter" and r["also"]] == [["CVE-2026-149566"]]
    it = lambda t, u, n=1: {"title": t, "url": "https://p.example/1", "source": "P", "day": "2026-12-31", "n": n, "used": u}                                                        # noqa: E731
    news = radar.news_rows({"CVE-2026-149566": it("Third VMware vCenter Flaw Flagged as Exploited", True), "CVE-2026-777777": it("New hole in SonicWall is exploited", True), "CVE-2026-888888": it("A talk about a flaw", False), "bad": it("x", True)}, k, {}, {}, [], {}, DAY, shown=shown)
    assert [(r["cve"], r["list"], r["claimed"], r["top"]) for r in news] == [("CVE-2026-149566", "CISA", True, False), ("CVE-2026-777777", "", True, False), ("CVE-2026-888888", "", False, False)]
    assert news[0]["score"] > 0 and news[1]["score"] == 0 and news[1]["name"] == "SonicWall" and "used by attackers" not in str(news[1]["why"]), "talked about is not used"


def test_the_news_is_stored_kept_by_a_refresh_and_can_start_a_campaign(R, monkeypatch):
    asked = []

    def get(url, timeout=30):
        asked.append(url)
        if url.startswith(radar.EPSS_ONE):
            return json.dumps({"data": [{"cve": "CVE-2026-777777", "epss": "0.42"}]}).encode()
        return json.dumps(nvd(url.split("=")[-1])).encode() if url.startswith(radar.NVD) else world()(url)
    monkeypatch.setattr(radar, "top", lambda: [])
    items = {"CVE-2026-145717": {"title": "BIG-IP hole exploited", "url": "https://p.example/1", "source": "P", "day": "2027-01-11", "n": 2, "used": True}, "CVE-2026-777777": {"title": "New hole", "url": "https://p.example/2", "source": "P", "day": "2027-01-11", "n": 1, "used": False}}
    rows = radar.news_update(items, get=get, now=NOW, sleep=lambda s: None)
    assert [r["cve"] for r in rows] == ["CVE-2026-145717", "CVE-2026-777777"] and rows[1]["epss"] == 0.42 and rows[0]["top"]
    n = len(asked)
    radar.news_update(items, get=get, now=NOW, sleep=lambda s: None)
    assert not [u for u in asked[n:] if u.startswith((radar.NVD, radar.EPSS_ONE))], "nothing is asked twice"
    d = radar.load(); d["news"][0]["top"] = False; radar._save(d)
    assert radar.find("CVE-2026-145717") and not radar.find("CVE-2026-777777"), "a campaign needs an official list"
    radar.refresh(get=world(), now=NOW + 86400, sleep=lambda s: None)
    assert len(radar.load()["news"]) == 2
