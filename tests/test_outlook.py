"""The forensic look in every report (outlook.py, leakwatch.py). All names and addresses are invented, nothing reaches the internet."""
import datetime
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (S, os.path.join(ROOT, "tests")):
    sys.path.insert(0, p)
import entry_point as EP  # noqa: E402
import findings_export as FE  # noqa: E402
import leakwatch as L  # noqa: E402
import outlook as O  # noqa: E402
from test_countries import deck_input, slides  # noqa: E402

NOW = datetime.datetime(2026, 12, 30, tzinfo=EP.UTC)


def rec(ip, port, days, cc="KE", title="", data="", **k):
    t = NOW - datetime.timedelta(days=days)
    return dict({"ip_str": ip, "port": port, "transport": "tcp", "timestamp": t.isoformat(), "_at": t, "location": {"country_code": cc}, "http": {"title": title}, "data": data}, **k)


def cc(m):
    return m["location"]["country_code"]


def test_doors_have_a_reason_a_counter_argument_and_a_test():
    hosts = {"192.0.2.1": [rec("192.0.2.1", 3389, 2)], "192.0.2.2": [rec("192.0.2.2", 3389, 3, "AO")], "192.0.2.3": [rec("192.0.2.3", 80, 1)], "192.0.2.4": [rec("192.0.2.4", 5900, 1, "AO")], "192.0.2.5": [rec("192.0.2.5", 3389, 200)]}
    d = O.doors(hosts, cc, "AO", NOW)
    seen = [x for x in d if x["hosts"]]
    assert {h for x in seen for h in x["hosts"]} == {"192.0.2.1:3389", "192.0.2.2:3389", "192.0.2.4:5900"}         # a web page is no door, a record from summer neither
    rdp = [x for x in seen if x["product"] == "Remote Desktop"][0]
    assert rdp["hosts"][0] == "192.0.2.2:3389" and rdp["countries"][0] == "AO"                                       # the chosen country first
    assert all(x["against"] and x["proves"] and x["owner"] for x in d) and [x["tier"] for x in d if not x["hosts"]] == ["always check"] * 2
    assert "incident" not in json.dumps(d) and "%" not in json.dumps(d)
    assert O.doors({"192.0.2.3": [rec("192.0.2.3", 80, 1)]}, cc, "", NOW) == []


def series(port, days, **k):
    return [rec("192.0.2.9", port, x, **k) for x in days]


def kinds(rows, first=None):
    return [c[0] for c in O.changes(rows, NOW, first or rows[0]["_at"])]


def test_what_the_last_months_say():
    old = NOW - datetime.timedelta(days=90)
    assert kinds(series(3389, (10, 5, 1)), old) == ["new"] and kinds(series(3389, (10, 5, 1))) == []                 # a new server is no new port
    assert kinds(series(443, list(range(80, 20, -3)))) == ["silent"]
    assert kinds(series(443, (80, 60, 20))) == []                                                                    # three records prove no silence
    assert kinds(series(443, (60, 50)) + series(443, (47, 5), title="Maintenance")) == ["maintenance"]
    a, b = "HTTP/1.1 200 OK\nLast-Modified: Tue, 04 Aug 2026 10:00:00 GMT", "HTTP/1.1 200 OK\nLast-Modified: Fri, 20 Nov 2026 10:00:00 GMT"
    assert kinds(series(443, (40, 30, 21), data=a) + series(443, (17, 5), data=b)) == ["updated"]
    live = [rec("192.0.2.9", 443, d, data="Last-Modified: Tue, %02d Dec 2026 10:00:00 GMT" % (29 - d)) for d in (9, 7, 5, 3, 1)]
    assert kinds(live) == []                                                                                         # a page made fresh for each visit


def answer(rows):
    return lambda path, q: (200, {"ip_str": path.rsplit("/", 1)[1], "data": [dict({k: v for k, v in r.items() if k != "_at"}, ip_str=path.rsplit("/", 1)[1]) for r in rows]})


def test_history_is_bounded_and_says_what_it_did_not_read():
    ips = ["192.0.2.%d" % i for i in range(1, 11)]
    h = O.history(ips, cc, answer(series(443, (60, 50)) + series(443, (47, 5), title="Maintenance")), NOW, cap=4)
    assert (h["checked"], h["of"], len(h["rows"])) == (4, 10, 4) and h["oldest"] == "2026-10-31"
    assert O.history(ips, cc, None, NOW, cap=0) == {} and O.history([], cc, None, NOW, cap=5) == {}
    asked = []
    h = O.history(ips, cc, lambda p, q: asked.append(p) or (403, {}), NOW, cap=10)
    assert h["checked"] == 0 and h["why"] and len(asked) == 3                                                        # refused is not empty, and nobody asks ten times
    t = iter(range(0, 1000, 200))
    assert O.history(ips, cc, answer(series(443, (5,))), NOW, cap=10, wall=300, clock=lambda: next(t))["why"] == "the time was over"


def test_half_of_all_silent_on_one_day_is_a_pause_of_the_source():
    quiet = answer(series(443, list(range(80, 20, -3))))
    assert O.history(["192.0.2.%d" % i for i in range(1, 7)], cc, quiet, NOW, cap=9)["rows"] == []


def test_names_that_look_alike():
    got = O.lookalikes("acmebank.example", ["acmebank.example", "acmebank.org"], "AO", make=lambda d: ["acmebamk.example", "acmebank.org"], cap=500,
                       resolve=lambda ns: {n: ["198.51.100.7"] for n in ns if n in ("acmebamk.example", "acmebank-angola.com", "acmebank.org")}, mx=lambda n: ["mx"] if "angola" in n else [])
    assert [(r["name"], r["mail"]) for r in got["rows"]] == [("acmebank-angola.com", True), ("acmebamk.example", False)] and got["alive"] == 2                     # their own name is left out
    many = O.lookalikes("acmebank.example", [], "", make=lambda d: ["x%d.example" % i for i in range(9)], cap=500, resolve=lambda ns: {n: ["198.51.100.9"] for n in ns if n.startswith("x")}, mx=lambda n: ["m"])
    assert all(r["parked"] for r in many["rows"]) and O.lookalikes("acmebank.example", [], cap=0) == {}


@pytest.fixture()
def lists(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAK_LISTS", str(tmp_path))
    return tmp_path


def world(down=()):
    def get(url, stream=False):
        if url in down:
            raise RuntimeError("down")
        return {L.POSTS: {"posts": [{"group_name": "g", "post_title": "Acme Bank SA", "discovered": "2026-12-29T10:00:00Z"}]},
                L.BREACHES: [{"Name": "Acme", "Title": "Acme portal", "Domain": "acmebank.example", "AddedDate": "2025-01-01T00:00:00Z"}],
                L.FAKES: ['"DomainAddress": "acmebank.login7.cfd",', '"InsertDate": "2026-12-28T01:00:00",', '"DeleteDate": null']}[url]
    return get


def test_the_lists_are_compared_here_and_silence_is_not_clean(lists):
    asked = []
    L.renew(lambda u, s=False: asked.append(u) or world((L.BREACHES,))(u, s))
    assert not [u for u in asked if "acme" in u.lower()]                                                              # no customer's name leaves
    r = L.check(["Acme Bank"], ["acmebank.example"])
    assert [(h["kind"], h["how"]) for h in r["hits"]] == [("claim", "name"), ("fake", "name")]
    assert {s["name"]: bool(s["asof"]) for s in r["sources"]} == {"RansomLook": True, "Have I Been Pwned": False, "CERT Polska": True}
    n = len(asked)
    L.renew(lambda u, s=False: asked.append(u) or world()(u, s))
    assert asked[n:] == [L.BREACHES]                                                                                  # each list once a day, a missing one again


def test_old_posts_are_kept_although_the_source_forgets_them(lists):
    L.renew(world())
    p = L._file("RansomLook")
    os.utime(p, (time.time() - 2 * 86400,) * 2)
    L.renew(lambda u, s=False: {"posts": [{"group_name": "h", "post_title": "Other", "discovered": "2026-12-30T10:00:00Z"}]} if u == L.POSTS else world()(u, s), now=time.time())
    assert {x["title"] for x in L._rows("RansomLook")} == {"Other", "Acme Bank SA"}


def test_a_report_never_waits_for_a_list(lists):
    import threading
    stop = threading.Event()
    a = L.Ahead(lambda u, s=False: stop.wait(20) and {})
    t = time.monotonic()
    r = a.result(["Acme"], [], most=0.1)
    stop.set()
    assert time.monotonic() - t < 5 and not any(s["asof"] for s in r["sources"])


def full():
    d = deck_input()
    d["outlook"] = {"doors": O.doors({"192.0.2.2": [rec("192.0.2.2", 3389, 3, "AO")]}, cc, "AO", NOW), "scripts": [], "lookalikes": {"asked": 9, "alive": 1, "rows": [{"name": "acme-angola.example", "mail": True, "parked": False}]},
                    "history": {"checked": 4, "of": 9, "oldest": "2026-10-01", "rows": [{"host": "192.0.2.2:80", "cc": "AO", "kind": "new", "what": O.changes(series(80, (10, 1)), NOW, NOW - datetime.timedelta(days=90))[0][1]}]}}
    d["leaks"] = {"sources": [{"name": "RansomLook", "url": "https://x.example", "kind": "claim", "asof": "", "n": 0}], "hits": []}
    return d


@pytest.mark.parametrize("lang,words", [("en", ("DOORS TO CHECK FIRST", "THE LAST MONTHS", "YOUR NAME OUT THERE", "Not checked", "acme-angola.example")),
                                        ("pt", ("PORTAS A VERIFICAR", "OS ÚLTIMOS MESES", "O SEU NOME", "Não verificado", "Esta porta não era vista", "equipa de servidores"))])
def test_the_three_pages(tmp_path, lang, words):
    s = slides(tmp_path, full(), lang)
    t = " ".join(s)
    assert all(w in t for w in words), [w for w in words if w not in t]
    assert "/%d" % len(s) in s[-1]
    assert lang == "en" or not [x for x in ("Shodan saw it open", "server team", "Logins from unknown") if x in t]


def test_no_data_no_page(tmp_path):
    t = " ".join(slides(tmp_path, deck_input()))
    assert "DOORS TO CHECK" not in t and "THE LAST MONTHS" not in t and "YOUR NAME" not in t


def test_the_same_facts_for_machines():
    d = FE.document(full())
    assert d["doors_to_check_first"][0]["proves"] and d["changes"][0]["kind"] == "new" and d["lookalike_names"][0]["mail"] and d["leaks"]["sources"][0]["asof"] == ""


def test_the_quick_run_takes_a_short_look_only():
    """Until 2 Jan 2027 version 1 left both out, and its report said "not checked" (the owner: "why???"). Now it looks, but for a minute at most."""
    pytest.importorskip("fastapi")
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app.deep import runner
    assert int(runner.LONG["HISTORY_CAP"]) > 0 and int(runner.LONG["LOOKALIKE_CAP"]) > 0
    q = {k: int(runner.QUICK[k]) for k in ("HISTORY_CAP", "HISTORY_S", "LOOKALIKE_CAP", "LOOK_S")}
    assert 0 < q["HISTORY_CAP"] <= 20 and 0 < q["LOOKALIKE_CAP"] <= 400 and q["HISTORY_S"] + 1.4 * q["LOOK_S"] <= 60 and not {"HISTORY_S", "LOOK_S"} & set(runner.LONG)
    with open(os.path.join(S, "shodan_recon.py"), encoding="utf-8") as fh:
        assert '"outlook": _outlook(ident, hosts, _mine),' in fh.read()
