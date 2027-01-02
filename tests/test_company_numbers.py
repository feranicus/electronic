"""C-BIQ has to stand on the company's own published numbers, and a run has to show its mail and its digital footprint.

2 Jan 2027: a bank in Angola chose its country and got seven times "not found" while its yearly report stood on its own website: version 1 never asked, version 2
threw away every number that was not in dollars or euros. Its country was missing in the table of countries, and two checks said "not checked".
All companies and numbers here are invented."""
import json
import os
import re
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
sys.path[:0] = [SCRIPTS, os.path.join(ROOT, "webapp", "backend")]
import losses  # noqa: E402
import threats  # noqa: E402
import trades  # noqa: E402
from app import footprint, outside  # noqa: E402

PDF = "https://angola.examplebank.test/relatorio-2025.pdf"
NEWS = "https://news.test/q1"
PAGE = "Example Bank Angola. Balanço em 31 de Dezembro de 2025 (valores em milhares de Kwanzas)\nTotal do Activo 175.817.290 150.200.100\nProduto Bancário 17 101 234 15 000 111\nRecursos de clientes 119.890.000 99.000.000\nResultado líquido 5.710.000 1.840.000"


@pytest.fixture(autouse=True)
def quiet(tmp_path, monkeypatch):
    monkeypatch.setenv("LEAK_LISTS", str(tmp_path / "lists"))
    monkeypatch.setenv("SHIP_GATES_OFFLINE", "1")
    for k in ("THREAT_CONTEXT", "THREAT_WAIT_S", "HERKOS_VERSION"):
        monkeypatch.delenv(k, raising=False)


def num(key, value, quote, cur="AOA", period="year", end="2025-12-31", **k):
    return dict({"key": key, "value": value, "currency": cur, "period": period, "end": end, "quote": quote}, **k)


def web(req):
    """What the web search says. The quarter comes from a newspaper, the group from another country in another money."""
    p = req["prompt"]
    if "newest YEARLY" in p:
        return {"data": {"unit": "Example Bank Angola", "trade": "finance", "numbers": [], "reports": [{"url": PDF, "year": "2025"}]}, "seen": [{"url": PDF, "title": "Relatório e Contas 2025", "text": "Example Bank Angola"}]}
    if "newest QUARTERLY" in p:
        q = "o activo total subiu para 185,44 mil milhões de kwanzas"
        return {"data": {"numbers": [num("total_assets", 185.44e9, q, period="quarter", end="2026-03-31")]}, "seen": [{"url": NEWS, "title": "Example Bank Angola", "text": "No primeiro trimestre de 2026 " + q + "."}]}
    if "WHOLE GROUP" in p:
        q = "total assets of N51.56 trillion"
        return {"data": {"unit": "Example Holdings", "numbers": [num("total_assets", 51.56e12, q, cur="NGN"), num("profit", 9e9, "a profit that nobody wrote")]}, "seen": [{"url": "https://exchange.test/fy", "title": "", "text": "Example Holdings 2025: " + q}]}
    return {"data": {}, "seen": []}


def reader(model, prompt):
    assert "=== PAGE 7 ===" in prompt
    rows = [num("total_assets", 175817290000, "Total do Activo 175.817.290 150.200.100"), num("income", 17101234000, "Produto Bancário 17 101 234 15 000 111"), num("deposits", 119890000000, "Recursos de clientes 119.890.000 99.000.000")]
    # the two readers do not agree about the profit: one took the year before
    return {"numbers": rows + [num("profit", 5.71e9 if model == "reader 1" else 1.84e9, "Resultado líquido 5.710.000 1.840.000")]}


def walk(**k):
    said = []
    kw = dict(ask=web, pdf=lambda u: (148, [(1, "cover"), (7, PAGE)]), read=reader, rate=lambda ccs: {"AO": {"per_usd": 912.0, "year": "2025"}, "NG": {"per_usd": 1518.0, "year": "2025"}}, today="2027-01-02", yes=lambda s, q, c: {})
    kw.update(k)
    ctx, _a = outside.gather("examplebank.test", "examplebank.test", "AO", "Angola", "", "en", said.append, **kw)
    return ctx, said


def fj(ask=True):
    cards = [{"id": "Q1", "sev": "CRITICAL", "ft": "edge_appliance", "country": "AO", "title": "Firewall", "evidence": ["192.0.2.226:10443", "192.0.2.227:500"]}] if ask else []
    return {"target": {"company": "Example Bank", "country": "AO", "owned": {"owner_cards": cards}}, "identity": {"seed_country": "AO"},
            "findings": [{"id": "M1", "sev": "MEDIUM", "ft": "tls", "title": "Old certificate", "observed": [{"address": "192.0.2.228", "port": 443, "cc": "AO"}]}, {"id": "H1", "sev": "HIGH", "ft": "vpn_appliance", "title": "VPN", "observed": [{"address": "198.51.100.4", "port": 443, "cc": "NG"}]}]}


# ---------------------------------------------------------------- the numbers
def test_the_yearly_report_in_kwanza_reaches_the_report():
    ctx, said = walk()
    m = ctx["money"]
    assert (m["total_assets"], m["income"], m["deposits"], m["currency"]) == (175817290000, 17101234000, 119890000000, "AOA")
    c = losses.build(fj(), "finance", ctx, runs=300)
    assert c["known"] and c["incomeUsed"] == 17101234000 and c["currency"]["symbol"] == "AOA "
    row = next(r for r in c["numbers"] if r["key"] == "total_assets")
    assert row["year"]["value"] == 175817290000 and row["fresh"]["value"] == 185.44e9 and row["fresh"]["end"] == "2026-03-31" and row["group"]["value"] == 51.56e12 and row["group"]["currency"] == "NGN"
    assert c["day"][0]["value"] == pytest.approx(17101234000 / 365) and c["docs"][0]["pages"] == 148
    log = "\n".join(said)
    assert "step 1 of 7" in log and "step 7 of 7" in log and "reader 2 read" in log and "CONTACT:" in log and "LangGraph" in log


def test_a_number_without_proof_or_with_two_values_is_no_number():
    ctx, _s = walk()
    assert "profit" not in ctx["money"] and ctx["books"]["fights"] and "profit" not in ctx["books"]["group"]["year"]


def test_the_size_has_to_be_right():
    t = outside.true_size
    assert t(175817290000, "Total do Activo 175.817.290 150.200.100", PAGE) and not t(175817290, "Total do Activo 175.817.290", PAGE), "the head of the table says thousands"
    assert t(5.71e9, "lucro de 5,71 mil milhões de kwanzas", "") and not t(5.71e6, "lucro de 5,71 mil milhões de kwanzas", "")
    assert t(51.56e12, "total assets of N51.56 trillion", "") and not t(51.56e9, "total assets of N51.56 trillion", "")
    assert t(17101234000, "Produto Bancário 17 101 234 15 000 111", PAGE), "two columns written with spaces"
    assert t(61000, "61.000 clientes", PAGE, False), "a count is never in thousands of kwanzas"


def test_the_group_never_stands_in_for_the_company_in_the_country():
    only = lambda r: web(r) if "WHOLE GROUP" in r["prompt"] else {"data": {}, "seen": []}                                         # noqa: E731
    ctx, _s = walk(ask=only, read=lambda m, p: {})
    c = losses.build(fj(), "finance", ctx, runs=300)
    assert not ctx["money"] and not c["known"] and c["numbers"][0]["group"]["value"] == 51.56e12
    q = "total assets of 5 billion dollars"
    pages = [{"url": "https://exchange.test/fy", "text": "Example Holdings plc 2025, " + q}]
    take = lambda scope: outside.proven([num("total_assets", 5e9, q, cur="USD")], pages, outside.MONEY, scope, "a", "2027-01-02", "AO", "Angola")      # noqa: E731
    assert take("unit") == ([], 1) and take("group")[1] == 0, "a page that never names the country speaks of the group"
    row = lambda v: dict(num("total_assets", v, "x"), scope="unit", by="a", readers=1, src="s", url="u")                          # noqa: E731
    t = outside.table([row(5e9), dict(row(5e9), scope="group")])
    assert not t["unit"]["year"], "the group's number under the name of the country is thrown away"
    assert not outside.of_country("Example Holdings plc", "https://exchange.test/fy", "AO", "Angola") and outside.of_country("", "https://examplebank.ao/r", "AO", "Angola")


def test_jev_sends_out_a_number_that_one_reader_saw_alone():
    ctx, said = walk(yes=lambda s, q, c: {k: 0.05 if "185,44" in json.dumps(s["numbers"][k], ensure_ascii=False) else 0.9 for k in q})
    assert "total_assets" not in ctx["books"]["unit"]["fresh"] and ctx["money"]["total_assets"] == 175817290000 and any("Jev judged" in x for x in said)


def test_a_dollar_range_speaks_the_money_of_the_country():
    b = {"fx": {"AOA": {"per_usd": 912.0, "year": "2025"}}}
    m = {"income": 17e9, "currency": "AOA"}
    with_rate, without = losses.build(fj(), "finance", {"money": m, "books": b}, runs=300), losses.build(fj(), "finance", {"money": m}, runs=300)
    theft = lambda c: c["scenarios"][0]["cost"]                                                                                   # noqa: E731
    assert theft(with_rate)[1] == pytest.approx(912e6) and theft(without)[1] == pytest.approx(0.003 * 17e9), "no rate: no dollars, a part of the income"


def test_a_silent_report_and_a_broken_web_cost_nothing_else():
    def no(u):
        raise OSError("403")
    ctx, said = walk(pdf=no)
    assert ctx["books"]["docs"][0]["why"].startswith("the site did not give it") and ctx["books"]["unit"]["fresh"] and any("was not read" in x for x in said)
    assert outside.best_pages([(1, "nothing")]) == []


def test_a_pdf_is_read_in_its_own_process():
    pytest.importorskip("pypdf")
    text = b"BT /F1 12 Tf 20 100 Td (Total Assets 175,817,290) Tj ET"
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(text), text), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    raw, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(raw))
        raw += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    x = len(raw)
    raw += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in pos) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x
    n, pages = outside.pdf_text(raw)
    assert n == 1 and "175,817,290" in pages[0][1]
    with pytest.raises(ValueError):
        outside.pdf_text(b"%PDF-1.4 broken")


def test_the_deep_question_takes_every_money_too():
    from app.deep import research
    q = "activo total de 185,44 mil milhões de kwanzas"
    a = {"money": {"data": {"unit": "Example Bank Angola", "currency": "AOA", "asof": "2026-03-31", "numbers": [{"key": "total_assets", "value": 185.44e9, "url": NEWS, "quote": q}]}, "seen": [{"url": NEWS, "title": "", "text": "Example Bank Angola: " + q}]}}
    m = research.threat_context(a, "Example Bank", "examplebank.test", "finance", "2027-01-02")["money"]
    assert m["total_assets"] == 185.44e9 and m["currency"] == "AOA"


# ---------------------------------------------------------------- trade and country
def test_a_car_maker_is_not_a_bank():
    assert trades.of("Volkswagen AG") == "automotive" and trades.of("examplebank.test") == "finance" and trades.of("Example") == ""
    car, bank = losses.build(fj(), "automotive", {}, runs=300), losses.build(fj(), "finance", {}, runs=300)
    stop = lambda c: next(s for s in c["scenarios"] if s["id"] == "stop")                                                         # noqa: E731
    assert "assembly line" in stop(car)["tell"] and "card" in stop(bank)["tell"] and car["stopDays"] != bank["stopDays"] and stop(car)["cost"][1] > stop(bank)["cost"][1]
    assert {c["who"] for c in car["real"]} == {"Jaguar Land Rover"} and all(c["sector"] == "finance" for c in bank["real"])
    import run_assessment as RA
    d = {"target": {"company": "Example GmbH"}, "findings": []}
    assert RA._infer_sector(d, {"seed": "example.test"}, {"books": {"sector": "healthcare"}}) == "healthcare" and RA._infer_sector(d, {"seed": "example.test"}) == "manufacturing"


def test_the_chosen_country_stands_first_with_everything_found_there():
    c = losses.build(fj(), "finance", {}, runs=300)
    assert c["self"] == {"cc": "AO", "name": "Angola", "serious": 0, "all": 1, "ask": 1} and c["mine"]["services"] == 2 and c["mine"]["feeds"]["Q1"] and [o["cc"] for o in c["others"]] == ["NG"]
    js = open(os.path.join(SCRIPTS, "build_cbiq_deck.js"), encoding="utf-8").read()
    assert "first.concat(others" in js and "const first = self ?" in js and "if (self) (() =>" in js


def test_geopol_shows_the_products_of_the_company_and_no_dead_end():
    d = dict(fj(), outlook={"doors": [{"product": "Fortinet FortiGate", "hosts": ["198.51.100.4:443"], "countries": ["NG"], "flaw": "CVE-2099-1", "evidence": ["seen"]}]})
    g = threats.build(d, "finance", ctx={})
    assert [(y["product"], y["here"], y["flaw"]) for y in g["yours"]] == [("Firewall", True, ""), ("Fortinet FortiGate", False, "CVE-2099-1")] and g["yours"][0]["ask"] and g["version"] == 1
    from app.deep import runner
    assert int(runner.QUICK["HISTORY_CAP"]) > 0 and int(runner.QUICK["LOOKALIKE_CAP"]) > 0, "version 1 looks at the past and at look-alike names too"


def test_the_engine_waits_for_the_numbers_and_never_for_long(tmp_path, monkeypatch):
    p = tmp_path / "ctx.json"
    monkeypatch.setenv("THREAT_CONTEXT", str(p))
    monkeypatch.setenv("THREAT_WAIT_S", "20")
    threading.Timer(0.3, lambda: p.write_text('{"money": {"income": 1}}', encoding="utf-8")).start()
    assert threats.context() == {"money": {"income": 1}}
    monkeypatch.setenv("THREAT_CONTEXT", str(tmp_path / "never.json"))
    monkeypatch.setenv("THREAT_WAIT_S", "0")
    assert threats.context() == {}


# ---------------------------------------------------------------- the footprint and the mail
def test_the_footprint_says_what_was_looked_at_and_what_not():
    from app import mailrep
    k = next(iter(mailrep.LISTS))
    mail = {"hits": [{"what": "192.0.2.9", "list": k, "shared": False}], "setup": [], "lists": [{"key": k, "state": "ok"}], "points": 40}
    d = dict(fj(), leaks={"hits": [{"kind": "claim", "title": "<script>x</script>", "day": "2026-12-01", "url": "javascript:alert(1)"}, {"kind": "claim", "title": "two", "day": "", "url": "ftp://bad.test/x"}], "sources": [{"asof": "2027-01-01"}]}, outlook={})
    st = {p["key"]: p["state"] for p in footprint.parts(d, mail, {})}
    assert st["claims"] == "look" and st["mail"] == "look" and st["doors"] == "look" and st["names"] == "clear" and st["gone"] == "later" and st["press"] == "open" and st["act"] == "open"
    assert {p["key"]: p["state"] for p in footprint.parts(d, None, {}, deep=True)}["gone"] == "open" and {p["key"]: p["state"] for p in footprint.parts(d)}["mail"] == "open", "not asked is never clear"
    page = footprint.build(d, mail, {})
    assert "<script>" not in page and "javascript:" not in page and "ftp:" not in page and page.count("NOT COVERED") == len(footprint.MISSING) and "Stolen passwords" in page


def test_a_run_makes_both_pages_and_the_list_shows_them(tmp_path):
    (tmp_path / "findings.json").write_text(json.dumps(fj()), encoding="utf-8")
    said = []
    footprint.finish(tmp_path, "example/../bank.test", (None, {}), said.append)
    got = [p.name for p in tmp_path.glob("*_Digital_Footprint.html")]
    assert got == ["example_.._bank.test_Digital_Footprint.html"] and any(x.startswith("[footprint]") for x in said)
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    assert src.index("footprint.finish, jobdir") < src.index("decks = _collect_decks(job_id, jobdir)\n" if "\r" not in src else "decks = _collect_decks(job_id, jobdir)") and "**_beside" in src and '"*_Digital_Footprint.html"' in src and '"*_Mail_Reputation.html"' in src
    assert footprint.on() is False, "off in the gates"


def test_the_log_names_every_model():
    import run_log
    src = open(os.path.join(SCRIPTS, "run_assessment.py"), encoding="utf-8").read()
    assert re.search(r'print\("\[models\] writers: %s \| auditor .*judge: %s"', src)
    t = run_log.build("[models] writers: A | auditor (never the writer): B | judge: C\n[company] result: 5 numbers\n[mail] 80 of 100 points\nsomething else", "x", "en")
    assert "judge: C" in t and "result: 5 numbers" in t and "80 of 100" in t and "something else" not in t
