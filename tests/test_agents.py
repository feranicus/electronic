"""AI attack agents (ARTEX) in every findings report (agents.py). All names and addresses are invented."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (S, os.path.join(ROOT, "tests")):
    sys.path.insert(0, p)
import agents as A  # noqa: E402
import findings_export as FE  # noqa: E402
from test_countries import deck_input, slides  # noqa: E402


def f(i, ft, sev, hosts, cc="", **k):
    return dict({"id": i, "ft": ft, "sev": sev, "hosts": hosts, "observed": [{"address": h, "cc": cc} for h in hosts]}, **k)


def row(fj, step):
    return [r for r in A.block(fj)["rows"] if r["step"] == step][0]


def test_each_step_names_what_the_report_found():
    fj = {"findings": [f("M1", "exposed_panel", "MEDIUM", ["192.0.2.5"]), f("H1", "vpn_appliance", "HIGH", ["192.0.2.1", "192.0.2.2"]), f("C1", "db_exposed", "CRITICAL", ["192.0.2.3"])],
          "radar": {"rows": [{"hosts": ["192.0.2.9"]}]}}
    assert row(fj, "login")["hosts"] == ["192.0.2.1", "192.0.2.2", "192.0.2.5"] and row(fj, "login")["findings"] == ["H1", "M1"]
    assert row(fj, "data")["hosts"] == ["192.0.2.3"] and row(fj, "flaw")["hosts"] == ["192.0.2.9"]
    assert A.block(fj)["open"] == 3


def test_nothing_seen_is_never_safe():
    b = A.block({"findings": []})
    assert b["open"] == 0 and {r["none"] for r in b["rows"]} == {A.NOTHING, A.INSIDE} and len(b["rows"]) == 5
    assert not re.search(r"(?i)\bsafe\b|secure|protected", json.dumps(b["rows"]))


def test_a_question_to_the_owner_is_no_finding_and_the_chosen_country_comes_first():
    assert not row({"findings": [f("Q1", "rdp", "HIGH", ["192.0.2.1"], ask=True)]}, "login")["hosts"]
    fj = {"identity": {"seed_country": "AO"}, "findings": [dict(f("H1", "rdp", "HIGH", ["192.0.2.1", "192.0.2.2"]), observed=[{"address": "192.0.2.1", "cc": "KE"}, {"address": "192.0.2.2", "cc": "AO"}])]}
    assert row(fj, "login")["hosts"][0] == "192.0.2.2"


def test_every_kind_is_a_kind_the_engine_makes():
    with open(os.path.join(S, "shodan_recon.py"), encoding="utf-8") as fh:
        src = fh.read()
    known = set(re.findall(r'^\s?"(\w+)":\s*\("', src, re.M))
    assert not {k for st in A.STEPS for k in st[3]} - known


def full():
    d = deck_input()
    d["findings"][1]["ft"], d["findings"][1]["hosts"] = "vpn_appliance", ["192.0.2.2", "vpn.a-very-long-name.of-a-branch.acme.example", "192.0.2.6", "192.0.2.7", "192.0.2.8"]
    d["agents"] = A.block(d)
    return d


@pytest.mark.parametrize("lang,words", [("en", ("AI ATTACK AGENTS", "Guesses logins", "192.0.2.2", "+3", "H1", "Nothing seen from outside", "Nothing here says that such a program attacked you")),
                                        ("de", ("KI-ANGRIFFSAGENTEN", "Errät Anmeldungen", "Von außen nichts gesehen")), ("ru", ("ИИ-АГЕНТЫ АТАКИ", "Подбирает пароли")), ("pt", ("AGENTES DE ATAQUE COM IA", "Adivinha acessos"))])
def test_the_page_in_four_languages(tmp_path, lang, words):
    s = slides(tmp_path, full(), lang)
    page = [x for x in s if words[0] in x]
    assert len(page) == 1 and not [w for w in words if w not in page[0]]
    assert "/%d" % len(s) in s[-1], "the page numbers promise what is there"
    if lang != "en":
        assert not [t for st in A.STEPS for t in (st[1], st[2], st[4], st[5]) if t in page[0]]


def test_an_old_file_without_the_part_has_no_page(tmp_path):
    assert "AI ATTACK AGENTS" not in " ".join(slides(tmp_path, deck_input()))


def test_the_same_facts_for_machines_and_the_place_in_the_run():
    assert [x["step"] for x in FE.document(full())["ai_attack_agents"]] == ["find", "login", "flaw", "data", "keys"]
    with open(os.path.join(S, "run_assessment.py"), encoding="utf-8") as fh:
        src = fh.read()
    assert src.index("fj = _audit(a.outdir") < src.index("agents.block(fj)") < src.index("cj = derive_cbiq(fj, ident)"), "after the audit, before the first deck"
