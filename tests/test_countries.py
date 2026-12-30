"""A bank in 16 countries, a reader who cares about one (30 Dec 2026). The chosen country comes first with everything in it,
the others follow, one list each. And two things that report had lost: the cluster and the names of its consoles."""
import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (S, os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    sys.path.insert(0, p)
import findings_export as FE  # noqa: E402
import places  # noqa: E402
import shodan_recon as R  # noqa: E402
from test_findings_proof import node  # noqa: E402


def rec(ip, port, cc, names=(), **k):
    return dict({"ip_str": ip, "port": port, "hostnames": list(names), "location": {"country_code": cc}, "timestamp": "2026-12-28"}, **k)


def test_a_factory_name_is_nobodys_name():
    m = rec("192.0.2.9", 443, "AO", ["ingress.local"])
    assert R._record_names(m) == set()
    assert R._record_names(rec("192.0.2.9", 443, "AO", ["shop.stranger.example"])) == {"shop.stranger.example"}


@pytest.mark.parametrize("names,cc,want", [(["api.ghana.acme.example"], "IE", "GH"), (["grafana.ao.acme.example"], "NL", "AO"), (["app.qa.acme.example"], "NL", "NL"),
                                           (["pay-ao.acme.example"], "NL", "AO"), (["www.acme.example"], "KE", "KE"), (["x.ghana.stranger.example"], "KE", "KE"), ([], "", "")])
def test_the_country_of_a_server(names, cc, want):
    assert R.country_of(rec("192.0.2.1", 443, cc, names), {"acme.example"}) == want


def ask(ip, port, cc, kind, sev, **k):
    return dict({"ip": ip, "port": port, "cc": cc, "kind": kind, "severity_if_owned": sev, "confirmed_neighbours": ["192.0.2.1"], "last_seen": "2026-12-13"}, **k)


@pytest.fixture()
def angola(monkeypatch):
    monkeypatch.setattr(R, "_SEED_CC", ["AO"])


def kinds():
    port = {"port": 10250, "ssl": {"cert": {"issuer": {"CN": "rke2-server-ca"}}}}
    return R.classify_all(port)[0][1], R.cluster_name(port)


def test_the_question_names_the_cluster_and_the_chosen_country_comes_first(angola):
    kind, name = kinds()
    assert "Kubernetes" in name
    cards = R.owner_cards([ask("192.0.2.50", 3389, "KE", "rdp" if "rdp" in R.TEMPLATES else kind, "CRITICAL"), ask("192.0.2.9", 10250, "AO", kind, "CRITICAL", product=name, cn="prod-5", issuer="rke2-server-ca"),
                            ask("192.0.2.8", 443, "AO", "standard" if "standard" in R.TEMPLATES else kind, "LOW")])
    assert cards[0]["country"] == "AO" and cards[0]["sev"] == "CRITICAL" and "Kubernetes" in cards[0]["title"] and "rke2-server-ca" in cards[0]["evidence"][0]
    assert cards[-1]["country"] == "KE" and all(c["ask"] and c["rem"] for c in cards)


def test_a_cluster_without_a_certificate_is_still_named():
    assert R.cluster_name({"port": 2379}) == "etcd client" and R.cluster_name({"port": 443}) == "" and "Docker" in R.cluster_name({"port": 2375})


def test_the_second_certificate_list_steps_in():
    rows = [{"name_value": "grafana.ao.acme.example\n*.acme.example", "not_before": "2026-10-01T00:00:00", "not_after": "2027-01-10T00:00:00", "issuer_name": "C=PL, O=Asseco Data Systems S.A., CN=x"},
            {"name_value": "old.acme.example", "not_before": "2020-01-01T00:00:00", "not_after": "2021-01-01T00:00:00", "issuer_name": ""}]
    got = R.crt_issuances(rows, now="2026-12-30T00:00:00")
    assert len(got) == 1 and got[0]["issuer"]["friendly_name"] == "Asseco Data Systems S.A." and got[0]["revoked"] is None
    import datetime
    import cert_intel
    assert cert_intel.console_names(got, ["acme.example"]) == ["grafana.ao.acme.example"]
    assert [x["name"] for x in cert_intel.expiring(got, {"grafana.ao.acme.example"}, now=datetime.datetime(2026, 12, 30))] == ["grafana.ao.acme.example"]


def deck_input():
    ob = lambda ip, cc: {"address": ip, "port": 443, "service": "x", "last_seen": "2026-12-28", "state": "observed", "cc": cc}     # noqa: E731
    f = lambda i, sev, title, cc, obs: {"id": i, "sev": sev, "title": title, "country": cc, "observed": obs, "evidence": [o["address"] for o in obs], "why": ["w"], "rem": ["Update"], "refs": []}  # noqa: E731
    return {"identity": {"seed_country": "AO"}, "summary": {"critical": 1, "high": 1, "medium": 1, "low": 1}, "findings": [
        f("C1", "CRITICAL", "Kenya only", "", [ob("192.0.2.1", "KE")]), f("H1", "HIGH", "Angola first", "AO", [ob("192.0.2.2", "AO")]),
        f("M1", "MEDIUM", "Everywhere", "", [ob("192.0.2.3", "KE"), ob("192.0.2.4", "GH")]), f("L1", "LOW", "No CAA", "", [])],
        "target": {"company": "Acme", "date": "2026-12-30", "owned": {"owner_cards": [dict(f("Q1", "CRITICAL", "Cluster port", "AO", [ob("192.0.2.9", "AO")]), ask=True)]}}}


TEXT = r"""const J=require('jszip'),fs=require('fs');J.loadAsync(fs.readFileSync(process.argv[1])).then(async z=>{const n=Object.keys(z.files).filter(f=>/^ppt\/slides\/slide\d+\.xml$/.test(f)).sort((a,b)=>a.match(/\d+/)[0]-b.match(/\d+/)[0]);
const o=[];for(const f of n){const x=await z.file(f).async('string');o.push([...x.matchAll(/<a:t>([^<]*)<\/a:t>/g)].map(m=>m[1]).join(' | '));}console.log(JSON.stringify(o));});"""


def slides(tmp_path, doc, lang="en"):
    a, b = tmp_path / "f.json", tmp_path / ("%s.pptx" % lang)
    a.write_text(json.dumps(doc), encoding="utf-8")
    node("process.env.DECK_LANG='%s';process.argv.splice(1,0,'x');require('./build_findings_deck.js')" % lang, str(a), str(b))
    return json.loads(node(TEXT, str(b)).stdout)


def test_the_deck_goes_country_by_country(tmp_path):
    s = slides(tmp_path, deck_input())
    at = lambda *w: [i for i, x in enumerate(s) if all(y in x for y in w)]                       # noqa: E731
    over, div = at("COUNTRY BY COUNTRY", "The whole group", "Angola", "Ghana", "Kenya")[0], at("Angola.")[0]
    ao, ke, gh = at("COUNTRY BY COUNTRY", "Angola", "WHERE")[0], at("COUNTRY BY COUNTRY", "Kenya", "WHERE")[0], at("COUNTRY BY COUNTRY", "Ghana", "WHERE")[0]
    assert over < div < ao < ke < gh and s[over].index("Angola") < s[over].index("Kenya") < s[over].index("Ghana")      # Kenya has the worse finding, Angola was asked for
    assert "Is it yours?" in s[ao] and "Cluster port" in s[ao] and "Kenya only" not in s[ao] and "192.0.2.4" not in s[ke] and "192.0.2.3" not in s[gh]
    assert at("FINDING H1")[0] in range(ao, ke) and at("OWNER TO CONFIRM", "Cluster port", "not counted")[0] in range(ao, ke)
    assert len(at("FINDING H1")) == 1 and at("FINDING C1")[0] > gh                             # no card twice, none lost
    total = {re.findall(r"/(\d+)$", x)[0] for x in s if re.search(r"\d+/(\d+)$", x)}
    assert total == {str(len(s))}, "the page numbers promise what is there"


def test_one_country_and_no_wish_stays_the_short_deck(tmp_path):
    d = deck_input()
    d["identity"], d["target"]["owned"] = {}, {}
    d["findings"] = [dict(f, country="", observed=[dict(o, cc="KE") for o in f["observed"]]) for f in d["findings"]]
    assert not [x for x in slides(tmp_path, d) if "COUNTRY BY COUNTRY" in x]


def test_the_german_deck_is_german(tmp_path):
    s = " ".join(slides(tmp_path, deck_input(), "de"))
    assert "LAND FÜR LAND" in s and "Gehört es Ihnen?" in s and "Kenia" in s and "Is it yours" not in s
    assert "Verwaltungsport" in " ".join(slides(tmp_path, dict(deck_input(), findings=[dict(deck_input()["findings"][1], title=R.TEMPLATES[kinds()[0]][0] + " \u2014 etcd (1 host)")]), "de"))


def test_the_table_has_the_country_and_the_questions():
    d = FE.document(deck_input())
    assert d["owner_to_confirm"][0]["country"] == "AO" and d["owner_to_confirm"][0]["severity_if_yours"] == "CRITICAL"
    assert re.search(r"H1,HIGH,Angola first,AO,192\.0\.2\.2", FE.table(d))


def test_the_page_offers_the_countries_the_engine_knows():
    with open(os.path.join(ROOT, "webapp", "frontend", "src", "countries.js"), encoding="utf-8") as fh:
        assert set(re.search(r'CODES = "([^"]+)"', fh.read()).group(1).split()) == set(places.NAMES)


def test_the_wish_reaches_the_engine():
    pytest.importorskip("fastapi")
    from app import main
    assert main._refine_flags({"focus_country": "ao"}) == ["--country", "AO"] and main._refine_flags({"focus_country": "A;"}) == []
    r = subprocess.run([sys.executable, os.path.join(S, "run_assessment.py"), "--help"], capture_output=True, text=True, env=dict(os.environ, SHIP_GATES_OFFLINE="1"))
    assert "--country" in r.stdout


def test_two_proofs_and_never_one():
    pytest.importorskip("fastapi")
    from app.deep import research
    a = {"kind": "taken over", "domain": "oldbank.example", "p": 0.95}
    assert research.two_proofs([a], ["oldbank.example"]) == ["--acquired", "oldbank.example"]
    for x, beside in ((a, []), (dict(a, p=0.6), ["oldbank.example"]), (dict(a, p=None), ["oldbank.example"]), (dict(a, kind="site"), ["oldbank.example"])):
        assert research.two_proofs([x], beside) == []
    assert "oldbank.example" in research.questions("Acme", "acme.example", beside=["oldbank.example"])[1][1]
