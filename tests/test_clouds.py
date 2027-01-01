"""Which clouds a company uses, where, and the names that lead nowhere (clouds.py, app/cloudwatch.py). Companies and names are invented, addresses
are documentation addresses."""
import gzip
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (SCRIPTS, os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import clouds as C  # noqa: E402
import names as N  # noqa: E402

LISTS = {
    "aws": [["192.0.2.0/25", "aws", "eu-central-1", "Server"]],
    "azure": [["198.51.100.0/24", "azure", "southafricanorth", ""]],
    "networks": [["192.0.2.0/24", "aws", "", ""], ["203.0.113.0/24", "coreweave", "", ""]],
}


@pytest.fixture(autouse=True)
def shelf(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAK_LISTS", str(tmp_path / "lists"))
    monkeypatch.setattr(C, "_mem", {})
    with open(C._shelf(), "w", encoding="utf-8") as fh:
        json.dump({"asked": 0, "lists": {k: {"day": "2027-01-01", "rows": v} for k, v in LISTS.items()}}, fh)
    return tmp_path


def mine(n):
    return n == "acme.example" or n.endswith(".acme.example")


def sample(**k):
    found = {
        "www.acme.example": (["192.0.2.10"], ["web.acme.example", "lb-1.eu-central-1.elb.amazonaws.com"]),
        "pay.acme.example": (["198.51.100.7"], ["acme-pay.azurewebsites.net", "waws.southafricanorth.cloudapp.azure.com"]),
        "help.acme.example": (["192.0.2.99"], ["acme.helpdesk.test", "d1.cloudfront.net"]),
        "gpu.acme.example": (["203.0.113.5"], []),
        "office.acme.example": (["192.88.99.1"], []),
        "www.stranger.example": (["192.0.2.11"], ["x.elb.amazonaws.com"]),
    }
    dead = {"old.acme.example": ["acme-old.azurewebsites.net"], "cdn.acme.example": ["d9.cloudfront.net"], "back.acme.example": ["acme-back.trafficmanager.net"],
            "quiet.acme.example": ["acme-q.azurewebsites.net"], "desk.acme.example": ["acme.helpdesk.test", "gone.azurewebsites.net"], "x.stranger.example": ["y.azurewebsites.net"]}
    now = {"back.acme.example": ("found", ["198.51.100.9"], ["acme-back.trafficmanager.net"]), "quiet.acme.example": ("unknown", [], [])}
    asked = []

    def ask(n):
        asked.append(n)
        return now.get(n, ("none", [], dead[n]))
    hosts = {"192.0.2.99": [{"asn": "AS16509"}], "203.0.113.77": [{"asn": "AS33425"}], "192.88.99.5": [{"asn": "AS401319"}], "192.88.99.6": [{"asn": "AS8075"}]}
    return C.block(found, dead, hosts, mine, ask=ask, guarded=k.get("guarded", lambda n: False)), asked


def test_who_where_and_what_for():
    b, _ = sample()
    r = {x["provider"]: x for x in b["rows"]}
    assert list(r) == ["aws", "azure", "coreweave", "tensorwave"], "large clouds first, then the AI clouds"
    assert r["aws"]["names"] == ["www.acme.example"] and r["aws"]["countries"] == ["DE"] and r["aws"]["services"] == ["Load balancer"] and r["aws"]["regions"] == ["eu-central-1"]
    assert r["azure"]["countries"] == ["ZA"] and r["azure"]["services"] == ["Web app"]
    assert r["coreweave"]["names"] == ["gpu.acme.example"] and "203.0.113.77" in r["coreweave"]["hosts"] and r["coreweave"]["regions"] == []
    assert "stranger" not in json.dumps(b), "a name of somebody else is never told"
    assert r["tensorwave"]["hosts"] == ["192.88.99.5"] and "192.88.99.6" not in json.dumps(b["rows"]), "Microsoft's network also carries mail: that is no server in Azure"


def test_the_cloud_of_a_supplier_is_not_the_companys():
    b, _ = sample()
    assert b["through"] == [{"supplier": "helpdesk.test", "provider": "AWS", "names": ["help.acme.example"]}]
    assert "help.acme.example" not in json.dumps([b["rows"], b["watch"]]) and "192.0.2.99" not in json.dumps(b["rows"])


def test_a_dead_name_needs_two_answers_and_says_what_is_known():
    b, asked = sample()
    assert [(g["name"], g["free"]) for g in b["gone"]] == [("old.acme.example", True), ("cdn.acme.example", False)], "alive again, unknown, a supplier's and a stranger's are not told"
    assert "x.stranger.example" not in asked and "desk.acme.example" not in asked
    assert [s for s, _g in C.finding(b)] == ["HIGH", "LOW"]
    assert [g["free"] for g in sample(guarded=lambda n: True)[0]["gone"]] == [False, False], "a TXT record ties the name to one customer"
    assert C.alias(["acme-a1b2c3d4e5f6a7b8.westeurope-01.azurewebsites.net"])[3] is False and C.alias(["acme.azurewebsites.net"])[3] is True


def test_ask_wants_two_resolvers_to_agree():
    gone, there = {"Status": 3, "Answer": [{"type": 5, "data": "acme-old.azurewebsites.net."}]}, {"Status": 0, "Answer": [{"type": 1, "data": "192.0.2.1"}]}
    assert C.ask("old.acme.example", lambda k, n: gone) == ("none", [], ["acme-old.azurewebsites.net"])
    assert C.ask("old.acme.example", lambda k, n: gone if k else there)[0] == "found"
    assert C.ask("old.acme.example", lambda k, n: gone if k else {"Status": 2})[0] == "unknown"
    assert C.ask("old.acme.example", lambda k, n: gone if k else 1 / 0)[0] == "unknown"
    assert N.read("old.acme.example", gone) == ("none", [], ["acme-old.azurewebsites.net"])


def test_of_run_uses_what_the_run_knows(monkeypatch):
    monkeypatch.setattr(N, "_cache", {"www.acme.com": ("found", ["192.0.2.10"], ["lb.eu-central-1.elb.amazonaws.com"]), "old.acme.com": ("none", [], ["acme-old.trafficmanager.net"]), "no.acme.com": ("none", [], [])})
    monkeypatch.setattr(C.block, "__defaults__", (lambda n: N._cache[n], lambda n: False))
    b = C.of_run({"domains": ["acme.com"], "resolved": {"www.acme.com": ["192.0.2.10"]}}, {})
    assert b["rows"][0]["name"] == "AWS" and [g["name"] for g in b["gone"]] == ["old.acme.com"] and len(b["neo_checked"]) == 10


def test_an_address_the_audit_took_out_leaves_the_slide():
    b, _ = sample()
    fj = {"cloud": b, "findings": [{"hosts": ["203.0.113.77"]}]}
    C.after_audit(fj)
    assert [r["provider"] for r in b["rows"]] == ["aws", "azure", "coreweave"]
    C.after_audit({})


# ---------------------------------------------------------------- the lists
def raw():
    tsv = "3221225984\t3221226239\t33425\tUS\tCOREWEAVE\n3325256704\t3325256959\t64500\tUS\tSOMEBODY\n"
    return {"aws": json.dumps({"prefixes": [{"ip_prefix": "192.0.2.0/25", "region": "eu-west-1", "service": "AMAZON"}, {"ip_prefix": "192.0.2.0/25", "region": "eu-west-1", "service": "EC2"}, {"ip_prefix": "198.51.100.0/24", "region": "GLOBAL", "service": "CLOUDFRONT"}]}).encode(),
            "gcp": json.dumps({"prefixes": [{"ipv4Prefix": "203.0.113.0/24", "scope": "africa-south1"}, {"ipv6Prefix": "2001:db8::/32", "scope": "africa-south1"}]}).encode(),
            "azure": json.dumps({"values": [{"name": "AzureCloud.westeurope", "properties": {"addressPrefixes": ["198.51.100.0/25", "2001:db8::/32"]}}, {"name": "AzureCloud", "properties": {"addressPrefixes": ["198.51.100.0/25"]}}, {"name": "Sql", "properties": {"addressPrefixes": ["192.0.2.0/24"]}}]}).encode(),
            "oracle": json.dumps({"regions": [{"region": "eu-frankfurt-1", "cidrs": [{"cidr": "192.0.2.128/25"}]}]}).encode(), "networks": gzip.compress(tsv.encode())}


def test_each_list_is_read_as_its_owner_writes_it(monkeypatch):
    r = raw()
    assert C._aws(r["aws"]) == [["192.0.2.0/25", "aws", "eu-west-1", "Server"], ["198.51.100.0/24", "aws", "", "Content network"]]
    assert C._gcp(r["gcp"]) == [["203.0.113.0/24", "gcp", "africa-south1", ""]]
    assert C._azure(r["azure"]) == [["198.51.100.0/25", "azure", "", ""], ["198.51.100.0/25", "azure", "westeurope", ""]]
    assert C._oracle(r["oracle"]) == [["192.0.2.128/25", "oracle", "eu-frankfurt-1", ""]]
    assert C._networks(r["networks"]) == [["192.0.2.0/24", "coreweave", "", ""]]


def test_daily_and_a_half_list_never_replaces_a_good_one(monkeypatch):
    r, calls = raw(), []
    page = b'x href="https://download.microsoft.com/download/7/1/d/ab/ServiceTags_Public_20270101.json" y'
    by = {C.SOURCES["aws"]: r["aws"], C.SOURCES["gcp"]: r["gcp"], C.SOURCES["azure"]: page, "https://download.microsoft.com/download/7/1/d/ab/ServiceTags_Public_20270101.json": r["azure"], C.SOURCES["networks"]: r["networks"]}

    def get(u):
        calls.append(u)
        return by[u]
    monkeypatch.setattr(C, "LEAST", dict.fromkeys(C.LEAST, 1))
    assert sorted(C.renew(get=get, now=2e9)) == ["aws", "azure", "gcp", "networks"], "Oracle was silent, the others are new"
    assert C.where("198.51.100.3")[:2] == ("azure", "westeurope") and C.where("192.0.2.200") == ("coreweave", "", "") and C.where("192.0.2.4") == ("aws", "eu-west-1", "Server")
    n = len(calls)
    assert C.renew(get=get, now=2e9 + 3600) == [] and len(calls) == n, "once a day"
    monkeypatch.setattr(C, "LEAST", dict.fromkeys(C.LEAST, 50))
    assert C.renew(get=get, now=2e9 + 90000) == [] and C.where("192.0.2.4")[0] == "aws", "a list with two lines is a fault, not news"
    monkeypatch.setenv("SHIP_GATES_OFFLINE", "1")
    assert C.renew(now=3e9) == []


def test_without_lists_nothing_is_invented():
    os.remove(C._shelf())
    assert C.where("192.0.2.4") == ("", "", "") and C.where("nonsense") == ("", "", "") and C.load() == ({}, {})
    b = C.block({"www.acme.example": (["192.0.2.10"], ["acme.run.app"])}, {}, {}, mine)
    assert b["rows"][0]["name"] == "Google Cloud" and b["rows"][0]["regions"] == []


def test_ten_ai_clouds_and_no_number_twice():
    assert len(C.NEO) == 10
    nums = [n for v in C.WHO.values() for n in v[2]]
    ends = [e for v in C.WHO.values() for e in v[3]]
    assert len(nums) == len(set(nums)) and len(ends) == len(set(ends)) and not {8075, 15169} & set(nums)
    assert C.land("westeurope") == "NL" and C.land("africa-south1") == "ZA" and C.land("mars-north-1") == "" and C.land("us-east-1") == "US" and C.land("southcentralus") == "US"


# ---------------------------------------------------------------- once a day
def test_changes_tell_each_thing_once():
    old = [{"name": "a.acme.com", "to": "acme-a.azurewebsites.net", "provider": "azure"}, {"name": "b.acme.com", "to": "", "provider": "aws"}, {"name": "c.acme.com", "to": "", "provider": "aws"}, {"name": "d.acme.com", "to": "", "provider": "aws"}, {"name": "e.acme.com", "to": "x.elb.amazonaws.com", "provider": "aws"}]
    say = {"a.acme.com": ("none", [], ["acme-a.azurewebsites.net"]), "b.acme.com": ("found", ["198.51.100.4"], []), "c.acme.com": ("unknown", [], []), "d.acme.com": ("none", [], []), "e.acme.com": ("found", ["198.51.100.4"], ["acme.helpdesk.com", "q.trafficmanager.net"])}
    new, news = C.changes(old, say.get, guarded=lambda n: False)
    assert [(n["what"], n["name"]) for n in news if n["name"] != "e.acme.com"] == [("gone", "a.acme.com"), ("moved", "b.acme.com")] and news[0]["free"] is True
    assert [w["name"] for w in new] == ["a.acme.com", "b.acme.com", "c.acme.com", "e.acme.com"]
    assert C.changes(new, say.get, guarded=lambda n: False)[1] == []


@pytest.fixture
def web(tmp_path, monkeypatch):
    from app import cloudwatch as W, extras, leaks, store
    d = str(tmp_path)
    monkeypatch.setattr(W, "DATA_DIR", d)
    monkeypatch.setattr(extras, "DATA_DIR", d)
    monkeypatch.setattr(store, "DATA_DIR", d)
    monkeypatch.setattr(store, "_PATH", os.path.join(d, "colt.sqlite"))
    monkeypatch.setattr(leaks, "stop_reason", lambda c, said=False: "")
    store._init()
    for j, mail in (("j1", "a@acme.example"), ("j2", "b@acme.example")):
        store.create_job(j, mail, "acme.com", "de")
        store.finish_job(j, [], {})
        os.makedirs(tmp_path / j)
        with open(tmp_path / j / "findings.json", "w", encoding="utf-8") as fh:
            json.dump({"cloud": {"watch": [{"name": "a.acme.com", "to": "acme-a.trafficmanager.net", "provider": "azure"}]}}, fh)
    extras._q("INSERT INTO weekly VALUES ('j1','','','','','','de',0,'[]')")
    return W, (lambda email, job: tmp_path / job)


def test_daily_watch_writes_only_to_who_asked(web, monkeypatch):
    import time
    from app import leaks
    W, dir_of = web
    mails, now = [], time.time()
    alive, gone = (lambda n: ("found", ["198.51.100.4"], ["acme-a.trafficmanager.net"])), (lambda n: ("none", [], ["acme-a.trafficmanager.net"]))
    go = lambda look, t: [W.tick(dir_of, look=look, send=lambda *a: mails.append(a), now=t) for _ in range(3)]      # noqa: E731
    assert go(alive, now) == ["same", "same", ""] and mails == []
    assert go(gone, now + 3600) == ["", "", ""], "once a day"
    assert go(gone, now + 90000) == ["told", "told", ""]
    assert mails[0][0] == ["a@acme.example"] and "Cloud-Prüfung" in mails[0][1] and "heute löschen" in mails[0][2]
    assert mails[1][0] is None and mails[1][1].startswith("Cloud check"), "the second person never asked for letters: our own address gets it"
    assert go(gone, now + 180000) == ["same", "same", ""] and len(mails) == 2
    monkeypatch.setattr(leaks, "stop_reason", lambda c, said=False: "under attack")
    assert go(lambda n: pytest.fail("a company under attack is left alone"), now + 270000) == ["stopped", "stopped", ""]


# ---------------------------------------------------------------- the way to the customer
def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


def test_every_hop_is_wired():
    run, rec = read("webapp", "backend", "app", "deep", "runner.py"), read("hermes-skills", "shodan-assessment", "scripts", "shodan_recon.py")
    assert "clouds.renew()" in run and "cloudwatch.tick(dir_of)" in run and "target=cloud," in run
    assert "clouds.of_run(ident, hosts)" in rec and '"cloud": ident.get("cloud")' in rec and "clouds.after_audit(fj)" in read("hermes-skills", "shodan-assessment", "scripts", "run_assessment.py")
    assert '"scripts/clouds.py"' in read("ship.py")
    import findings_export
    b, _ = sample()
    d = findings_export.document({"cloud": b, "findings": []})["cloud"]
    assert d["providers"][0]["countries"] == ["DE"] and d["dead_names"][0]["others_can_order_it"] is True and d["through_suppliers"][0]["supplier"] == "helpdesk.test"


def test_every_word_of_the_slide_is_in_every_language():
    import shodan_recon as R
    js = read("hermes-skills", "shodan-assessment", "scripts", "build_findings_deck.js").split("// YOUR CLOUDS", 1)[1].split("// SECTION DIVIDER", 1)[0]
    words = {w for w in re.findall(r'"([A-Z][^"\\]{4,})"', js) if w not in ("RECTANGLE",)} | {s for _r, s, _f in C.SERVICE} | set(C.AWS_KIND.values())
    t, why, rem, _f = R.TEMPLATES["dangling_cloud"]
    words |= {t} | set(why) | {r[k] for r in rem for k in ("title", "body")}
    assert len(words) > 30
    for lang in ("de", "pt", "ru"):
        have = json.loads(read("hermes-skills", "shodan-assessment", "scripts", "i18n", lang + ".json"))["strings"]
        assert not words - set(have), (lang, sorted(words - set(have)))


def test_the_slide_is_drawn_and_only_when_there_is_something(tmp_path):
    from test_countries import deck_input, slides
    b, _ = sample()
    for lang, head in (("en", "YOUR CLOUDS"), ("de", "IHRE CLOUDS"), ("pt", "AS VOSSAS CLOUDS"), ("ru", "\u0412\u0410\u0428\u0418 \u041e\u0411\u041b\u0410\u041a\u0410")):
        s = slides(tmp_path, dict(deck_input(), cloud=b), lang)
        at = [x for x in s if head in x]
        assert len(at) == 1 and "old.acme.example" in at[0] and "cdn.acme.example" not in at[0] and "helpdesk.test (AWS)" in at[0] and "CoreWeave" in at[0]
        assert {"en": "Germany", "de": "Deutschland", "pt": "Alemanha", "ru": "\u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f"}[lang] in at[0]
        assert lang == "en" or not re.search(r"USED FOR|Load balancer|Somebody else|Your suppliers|Ask your own|Cloud for AI", at[0]), at[0]
        assert {m for x in s for m in re.findall(r"/(\d+)$", x)} == {str(len(s))}, "the page numbers promise what is there"
    assert not [x for x in slides(tmp_path, dict(deck_input(), cloud={"rows": [], "gone": [], "through": []})) if "YOUR CLOUDS" in x]
