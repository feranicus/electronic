"""The deep pass, from a finished first result to version 2 on the page and a letter.

The web search, the registry, the judge, the engine and the mail are injected; every company here is
invented. The real queue, the real steps and the real proof run. What these tests hold:

  * a quote that no page holds counts for nothing, and a domain no page names neither;
  * only the customer's full name brings something into scope by itself; everything else is asked;
  * the judge may take a question away, never put a server into the report;
  * a restart goes on where it stopped and pays for no search twice;
  * version 2 stands beside version 1, and the letter holds a link, no finding and no file.
"""
import importlib
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "webapp", "backend"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)
ME = "eva@s4biz.io"
Q1 = "Example Bank PLC is a commercial bank registered in Angola"
Q2 = "Example Bank PLC completed the purchase of Old Bank in July 2023"
Q3 = "AS64501 is announced by Example Bank PLC"
PAGES = {"who": [{"url": "https://news.example/a", "title": "News", "text": Q1 + "."}],
         "taken": [{"url": "https://news.example/b", "title": "News", "text": Q2 + ". Site: www.oldbank.co.ao, and stranger.com."}],
         "own": [{"url": "https://bgp.example/x", "title": "Net", "text": Q3 + ". Online: examplebankpay.com, their app runs there."}]}
DATA = {"who": {"legal": [{"name": "Example Bank PLC", "quote": Q1}, {"name": "Example Holding", "quote": "Example Holding owns it all, says nobody"}],
                "country": {"code": "ao", "quote": Q1}},
        "taken": {"taken": [{"name": "Old Bank", "domain": "https://www.oldbank.co.ao/", "year": "2023", "quote": Q2},
                            {"name": "Ghost", "domain": "ghost.co.ao", "quote": Q2}, {"name": "Stranger", "domain": "stranger.com", "quote": "They also bought Stranger in 2020"}]},
        "own": {"sites": [{"domain": "examplebankpay.com", "what": "payments", "quote": "Online: examplebankpay.com, their app runs there"}],
                "asns": [{"asn": "AS64501", "quote": Q3}, {"asn": "64999", "quote": Q3}]}}


def ask_ok(req):
    k = "who" if "legal name" in req["prompt"] else "taken" if "take over" in req["prompt"] else "own"
    return {"ok": True, "data": DATA[k], "seen": PAGES[k], "why": ""}


def holder(asn):
    return {"AS64501": "EXAMPLE BANK PLC, AO", "AS64999": "Some Telecom"}.get(asn, "")


def finding(i, sev, ft, *hosts):
    return {"id": i, "sev": sev, "ft": ft, "title": ft, "hosts": list(hosts), "evidence": ["%s:443" % h for h in hosts]}


V1 = {"target": {"company": "Example Bank", "owned": {}}, "identity": {"domains": ["examplebank.com", "angola.examplebank.com"], "seed_country": "AO"},
      "summary": {"critical": 0, "high": 1, "medium": 0, "low": 0}, "findings": [finding("H1", "HIGH", "rdp", "192.0.2.1")]}
V2 = {"target": {"company": "Example Bank", "owned": {"owner_to_confirm": [{"ip": "192.0.2.9"}], "domains": ["examplebank.com"]}}, "identity": V1["identity"],
      "summary": {"critical": 1, "high": 1, "medium": 0, "low": 0},
      "findings": [finding("C1", "CRITICAL", "control_plane", "192.0.2.7"), finding("H1", "HIGH", "rdp", "192.0.2.1")]}


@pytest.fixture()
def D(tmp_path, monkeypatch):
    for k in ("JEV_API_KEY", "OPENAI_API_KEY", "DO_INFERENCE_KEY", "DEEP_PASS", "EVENTS_LOG", "BRAND_THEME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LLM_METER_DB", str(tmp_path / "m.sqlite"))
    monkeypatch.setenv("CAMPAIGN_DB", str(tmp_path / "c.sqlite"))
    from app import store
    monkeypatch.setattr(store, "_PATH", str(tmp_path / "j.sqlite"))
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    store._init()
    from app.campaign import door
    door.engine()
    from app.deep import graph, research, runner
    import countrynews
    monkeypatch.setattr(countrynews, "nearby", lambda cc, **k: {})          # no newspaper is asked, and no test waits six seconds
    runner._stop.clear()

    class K:
        pass
    k = K()
    k.store, k.graph, k.research, k.runner, k.dir, k.mails, k.runs, k.asks = store, graph, research, runner, tmp_path / "jobs", [], [], []

    def ask(req):
        k.asks.append(req)
        return ask_ok(req)

    def engine(row, out, flags, env, say):
        k.runs.append((flags, env))
        say("Shodan recon: query 3 of 40")
        (out / "findings.json").write_text(json.dumps(V2))
        (out / "clarify.json").write_text(json.dumps({"questions": [], "summary": {}}))
        for n in ("X_Herkos_Findings.pptx", "X_Quantum_CBOM.json", "run.log"):
            (out / n).write_text("2")
    k.hands = dict(ask=ask, holder_of=holder, yes=lambda s, q, c="": {}, engine=engine, send=lambda s, b: k.mails.append((s, b)) or True)

    def dir_of(email, job):
        d = k.dir / job
        d.mkdir(parents=True, exist_ok=True)
        return d

    def job(jid="j1", flags=()):
        store.create_job(jid, ME, "examplebank.com", "en")
        (dir_of(ME, jid) / "findings.json").write_text(json.dumps(V1))
        (dir_of(ME, jid) / "X_Herkos_Findings.pptx").write_text("1")
        store.finish_job(jid, [], {"critical": 0}, status="done")
        assert runner.add(jid, ME, "examplebank.com", "en", flags)
    k.job, k.dir_of = job, dir_of
    k.collect = lambda jid, d: [{"name": p.name} for p in sorted(d.glob("*.pptx"), reverse=True)]
    k.tick = lambda **h: runner.tick(dir_of, k.collect, **dict(k.hands, **h))
    return k


def test_only_what_a_page_says_counts_and_only_the_full_name_is_searched_at_once(D):
    p = D.research.prove({k: ask_ok({"prompt": q}) for k, q in D.research.questions("Example Bank", "examplebank.com")}, "Example Bank", "examplebank.com", holder)
    assert p["flags"] == ["--org", "Example Bank PLC", "--domain", "examplebankpay.com", "--asn", "AS64501"], p
    assert [a["domain"] for a in p["ask"]] == ["oldbank.co.ao"] and p["ask"][0]["source"] == "https://news.example/b"
    assert p["country"] == "AO" and p["thrown"] == 4, p          # the holding, the ghost, the stranger, the foreign network


def test_a_domain_inside_another_name_is_not_that_domain(D):
    assert not D.research.named("bank.com", [{"url": "https://n.example", "text": "see oldbank.com and bank.com.br"}])
    assert D.research.named("bank.com", [{"url": "https://n.example", "text": "see bank.com."}])


def test_shared_platforms_never_become_a_question(D):
    a = {"taken": {"data": {"taken": [{"name": "x", "domain": "facebook.com", "quote": "their page is on facebook.com today"}]},
                   "seen": [{"url": "https://n.example", "text": "their page is on facebook.com today"}]}}
    import scope_deny
    assert not D.research.prove(a, "Example Bank", "examplebank.com", holder, scope_deny.is_denied)["ask"]


def test_the_judge_takes_away_and_orders_but_adds_nothing(D):
    ask = [{"domain": d, "name": d, "quote": "q"} for d in ("a.example", "b.example", "c.example", "d.example")]
    got = D.research.judge(ask, "X", lambda s, q, c: {"c0": 0.05, "c1": 0.5, "c2": 0.97})
    assert [a["domain"] for a in got] == ["c.example", "b.example", "d.example"]
    assert [a["domain"] for a in D.research.judge(ask, "X", lambda *a: {})] == [a["domain"] for a in ask]


def test_from_the_first_result_to_version_2_and_the_letter(D):
    D.job(flags=["--pin", "192.0.2.5"])
    assert D.tick() == "done"
    d, job = D.runner.get("j1"), D.store.get_job("j1")
    flags, env = D.runs[0]
    assert flags[:2] == ["--pin", "192.0.2.5"] and "Example Bank PLC" in flags and "oldbank.co.ao" not in flags, flags
    assert int(env["RECON_BUDGET_S"]) > 600 and env["COLT_USER"] == ME
    assert d["state"] == "done" and [n["id"] for n in d["result"]["new"]] == ["C1"] and d["result"]["servers"] == [1, 2]
    assert [x["name"] for x in job["decks"]] == ["v2_X_Herkos_Findings.pptx", "X_Herkos_Findings.pptx"] and job["summary"]["critical"] == 1
    q = json.loads((D.dir / "j1" / "clarify.json").read_text())["questions"][0]
    assert q["options"] == ["oldbank.co.ao"] and q["maps_to"] == "acquired_domains" and q["sources"][0]["quote"] == Q2
    subj, body = D.mails[0]
    assert "https://herkos.net/app?job=j1" in body and "192.0.2" not in body and "control_plane" not in body and "questions" in body
    assert D.tick() == "" and len(D.mails) == 1


def test_the_answer_of_the_page_is_understood_by_the_engine(D):
    from app import main
    assert main._refine_flags({"acquired_domains": ["oldbank.co.ao"], "pin_hosts": ["192.0.2.9"]}) == ["--acquired", "oldbank.co.ao", "--pin", "192.0.2.9"]
    assert main._refine_flags({"acquired_domains": "Old Bank SA"}) == []
    src = open(os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts", "run_assessment.py"), encoding="utf-8").read()
    for f in ("--acquired", "--pin", "--org", "--asn", "--country", "--domain"):
        assert 'ap.add_argument("%s"' % f in src, f


def test_a_restart_goes_on_and_pays_for_no_search_twice(D):
    D.job()

    def dies(*a):
        raise SystemExit("the server went away")
    with pytest.raises(SystemExit):
        D.tick(engine=dies)
    assert len(D.asks) == 5 and D.runner.get("j1")["state"] == "running"
    assert D.runner.after_restart() == 1 and D.tick() == "done"
    assert len(D.asks) == 5, "a search was paid twice"


def test_two_restarts_are_enough(D):
    D.job()
    D.runner._run("UPDATE deep SET state='running', tries=2")
    D.runner.after_restart()
    assert D.runner.get("j1")["state"] == "failed" and D.tick() == ""


def test_a_fault_is_said_and_the_first_result_stays(D):
    D.job()

    def bad(*a):
        raise RuntimeError("the long run ended after 90 min without a result")
    assert D.tick(engine=bad) == "failed"
    assert "90 min" in D.runner.get("j1")["note"] and D.store.get_job("j1")["status"] == "done"
    (subj, body), = D.mails                      # 31 Dec 2026: a bank's version 2 died in the night and nobody was told
    assert "was not made" in subj and "90 min" in body and "?job=j1" in body and "192.0.2" not in body


def test_a_reason_that_passes_is_tried_again_and_then_said(D):
    D.job()
    n = []

    def bad(*a):
        n.append(1)
        raise D.runner.NoResult("Shodan answered none of our questions", again=True)
    assert D.tick(engine=bad) == "again" and D.runner.get("j1")["state"] == "waiting" and not D.mails
    assert D.tick(engine=bad) == ""                                       # not at once: the reason needs time to pass
    for want in ("again", "failed"):
        D.runner._run("UPDATE deep SET began=began-?", D.runner.AGAIN_S + 1)
        assert D.tick(engine=bad) == want
    assert len(n) == 3 and len(D.mails) == 1 and D.runner.states("eva@s4biz.io").get("j1", "failed") == "failed"


def test_the_engine_says_why(D, tmp_path, monkeypatch):
    import sys as _s
    f = tmp_path / "e.py"
    f.write_text("print('PROGRESS: [3%] x')\nprint('NOT ASSESSED: Shodan answered none of our questions')\nraise SystemExit(4)\n")
    monkeypatch.setenv("ENGINE_PYTHON", _s.executable)
    from app import settings
    monkeypatch.setattr(settings, "ENGINE", str(f))
    out = tmp_path / "o"
    out.mkdir()
    with pytest.raises(D.runner.NoResult) as e:
        D.runner.engine_run({"company": "examplebank.com", "lang": "en"}, out, [], dict(os.environ), lambda n: None)
    assert "answered none" in str(e.value) and e.value.again


def test_stop_is_a_stop(D):
    D.job()

    def slow(row, out, flags, env, say):
        D.runner.stop("j1")
    assert D.tick(engine=slow) == "stopped"
    assert D.runner.get("j1")["state"] == "stopped" and not D.mails and not list((D.dir / "j1").glob("v2_*"))


def test_without_the_web_search_the_long_run_still_happens(D):
    D.job()
    assert D.tick(ask=lambda r: {"ok": False, "why": "off", "data": {}, "seen": []}) == "done"
    assert D.runs[0][0] == []


def test_the_run_after_an_answer_does_not_ask_the_web_again(D):
    D.job()
    D.tick()
    D.job("j2", ["--acquired", "oldbank.co.ao"])
    (D.dir / "j2" / "refine_request.json").write_text(json.dumps({"parent": "j1", "answers": {}, "flags": []}))
    assert D.tick() == "done" and len(D.asks) == 5 and "--acquired" in D.runs[1][0]


def test_one_day_has_a_limit(D, monkeypatch):
    monkeypatch.setattr(D.runner, "DAY", 1)
    D.job()
    assert D.runner.add("j9", ME, "x.example", "en") is False


def test_the_same_steps_run_without_langgraph(D, monkeypatch):
    monkeypatch.setitem(sys.modules, "langgraph.graph", None)
    seen = []
    steps = {k: (lambda s, k=k: seen.append(k)) for k in D.graph.STEPS}
    n = [3]

    def web(s):
        seen.append("web")
        n[0] -= 1
    steps["web"] = web
    D.graph.run(steps, {"did": []}, lambda s: None, lambda s: n[0] > 0, note=lambda t: None)
    assert seen == ["read", "web", "web", "web", "prove", "judge", "scan", "deliver"]


def test_langgraph_runs_them_in_the_same_order_and_tries_a_broken_line_again(D):
    pytest.importorskip("langgraph")
    seen, n, bad = [], [2], [1]
    steps = {k: (lambda s, k=k: seen.append(k)) for k in D.graph.STEPS}

    def web(s):
        if bad[0]:
            bad[0] -= 1
            raise ConnectionError("line")
        seen.append("web")
        n[0] -= 1
    steps["web"] = web
    D.graph.run(steps, {"did": []}, lambda s: None, lambda s: n[0] > 0, wait=0.0)
    assert seen == ["read", "web", "web", "prove", "judge", "scan", "deliver"]


def test_the_first_result_is_promised_within_seven_minutes(D):
    """The phases that wait for somebody else, added up, leave a minute for drawing the slides."""
    q = {k: int(v) for k, v in D.runner.QUICK.items()}
    assert q["RECON_BUDGET_S"] + q["ENRICH_WALL_S"] + q["FP_AUDIT_TIMEOUT"] + q["GEOPOL_HTML_TIMEOUT"] <= 370, q
    assert q["ENRICH_BUDGET_S"] <= q["ENRICH_WALL_S"]
    src = ""
    for r, _d, fs in os.walk(os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")):
        src += "".join(open(os.path.join(r, f), encoding="utf-8").read() for f in fs if f.endswith(".py") and not f.startswith("test_"))
    for k in list(D.runner.QUICK) + list(D.runner.LONG):
        assert '"%s"' % k in src, "the engine never reads %s" % k


def test_the_doors_of_the_page_belong_to_the_owner_only(D, monkeypatch):
    from fastapi import HTTPException

    from app import main
    D.job()
    monkeypatch.setattr(main, "store", D.store)
    monkeypatch.setattr(main, "_require_ready", lambda r: "other@s4biz.io")
    for fn in (main.deep_state, main.deep_start, main.deep_stop):
        with pytest.raises(HTTPException) as e:
            fn("j1", None)
        assert e.value.status_code == 404
    assert D.runner.get("j1")["state"] == "waiting"


def test_switched_off_means_the_first_result_keeps_its_time(D, monkeypatch):
    monkeypatch.setenv("DEEP_PASS", "0")
    assert D.runner.add("j1", ME, "x.example", "en") is False and D.runner.start(None, None) is None


def test_the_letter_speaks_every_document_language(D):
    import deck_langs
    for lg in deck_langs.doc_langs():
        assert lg in D.runner.LETTER and lg in D.runner.WORDS
        s, b = D.runner.letter({"lang": lg, "company": "X", "job_id": "j"}, {"new": [], "servers": [1, 2]}, [1])
        assert "app?job=j" in b and "%" not in b and "\u2014" not in s + b


def test_stop_while_it_searches_the_web_starts_no_long_run(D):
    D.job()

    def ask(req):
        D.runner.stop("j1")
        return ask_ok(req)
    assert D.tick(ask=ask) == "stopped" and not D.runs


def test_the_key_of_the_judge_comes_from_jobhw_by_itself(tmp_path):
    import set_secret as S
    jhw, loc, wrote, said = tmp_path / "a", tmp_path / "b", [], []

    def write(n, v):
        wrote.append(n)
        loc.write_text("%s=%s\n" % (n, v))
        return 0

    def go():
        return S.jev_key_from_jobhw(write=write, say=said.append, jhw=str(jhw), local=str(loc))
    assert go() == 0 and not wrote                                  # no jobhw.org on this PC: a sentence, no fault
    jhw.write_text("X=1\nJEV_API_KEY=first\n")
    assert go() == 0 and go() == 0 and wrote == ["JEV_API_KEY"]     # once, not at every ship
    jhw.write_text("JEV_API_KEY=second\n")
    assert go() == 0 and len(wrote) == 2 and "second" in loc.read_text()
    assert "first" not in " ".join(said) and "second" not in " ".join(said)
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    at = src.index("_sj.jev_key_from_jobhw()")
    assert "GATES_OFFLINE" in src[at - 700:at] and "held(" in src[at - 300:at]


def test_a_run_number_from_the_web_never_leaves_the_folder_of_the_runs(tmp_path, monkeypatch):
    from fastapi import HTTPException

    from app import main
    monkeypatch.setattr(main, "JOBS_DIR", str(tmp_path / "jobs"))
    good = main._job_dir(ME, "a" * 32)
    assert good.is_dir() and good.parent.parent == (tmp_path / "jobs").resolve()
    for bad in ("..", "../../x", "/etc", "a/b", "..\\x", "", ".", "a\0b"):
        with pytest.raises(HTTPException) as e:
            main._job_dir(ME, bad)
        assert e.value.status_code == 404, bad
    with pytest.raises(HTTPException):
        main._job_dir("..", "a" * 32)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["jobs"]
