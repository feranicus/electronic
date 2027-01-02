"""The law: nothing leaves our products without Jev's own yes (1 January 2027). deploy/pipeline/keep.py"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "deploy", "pipeline"))
import keep  # noqa: E402


def test_nothing_is_missing():
    gone = keep.check(ROOT)
    assert not gone, "GONE WITHOUT HIS YES, bring it back: %s" % gone


def test_the_list_sees_each_kind():
    k = keep._load(keep.KEEP)
    for kind, least in (("route", 120), ("page", 15), ("menu", 9), ("source", 60), ("finding", 35), ("engine", 50), ("report", 5), ("language", 9), ("workflow", 8), ("timer", 2), ("test", 2000)):
        assert len(k[kind]) >= least, kind
    assert {"stat.ripe.net", "www.peeringdb.com", "bgp.he.net", "api.shodan.io", "crt.sh"} <= set(k["source"])


def test_taking_one_thing_out_is_seen():
    fs = keep.files(ROOT)
    before = {k: sorted(v) for k, v in keep.inventory(fs).items()}
    for path, old, want in ((keep.ENG + "bgp_resilience.py", "https://www.peeringdb.com", "source: www.peeringdb.com"), ("webapp/frontend/src/components/Sidebar.jsx", '"/app/history"', "menu: /app/history"), ("webapp/backend/app/main.py", '@app.get("/api/admin/cmdb")', "route: GET /api/admin/cmdb"),
                            (keep.ENG + "shodan_recon.py", ' "secrets_manager": (', "finding: secrets_manager")):
        cut = {p: (t.replace(old, "") if p == path or want.startswith("source") else t) for p, t in fs.items()}
        assert want in keep.missing(keep.inventory(cut), before, []), want
    cut = {p: t for p, t in fs.items() if p != keep.ENG + "netfacts.py"}
    assert "engine: netfacts.py" in keep.missing(keep.inventory(cut), before, [])


def test_a_test_file_written_over_by_another_one_is_seen():
    kept = {"test": ["test_a.py::test_1", "test_a.py::test_2", "test_b.py::*"]}
    assert keep.missing({"test": {"test_a.py::test_2", "test_b.py::*"}}, kept, []) == []            # one renamed: fine
    assert keep.missing({"test": {"test_a.py::test_new", "test_b.py::*"}}, kept, []) == ["test: test_a.py (all 2 tests in it)"]
    assert keep.missing({"test": {"test_a.py::test_1"}}, kept, []) == ["test: test_b.py (all 1 tests in it)"]
    assert keep.inventory({"tests/test_a.py": "def test_1():\n    pass\n"})["test"] == {"test_a.py::test_1"}


def test_only_his_words_with_a_day_allow_it():
    kept = {"source": ["a.net"]}
    assert keep.missing({}, kept, [{"kind": "source", "item": "a.net"}]) and keep.missing({}, kept, [{"kind": "source", "item": "a.net", "his_words": "", "day": "2027-01-01"}])
    assert keep.missing({}, kept, [{"kind": "source", "item": "b.net", "his_words": "yes, take it out", "day": "2027-01-01"}])
    assert keep.missing({}, kept, [{"kind": "source", "item": "a.net", "his_words": "yes, take it out", "day": "2027-01-01"}]) == []


def test_record_only_adds(tmp_path, monkeypatch):
    p = tmp_path / "keep.json"
    p.write_text(json.dumps({"source": ["gone.net"]}), encoding="utf-8")
    monkeypatch.setattr(keep, "KEEP", str(p))
    monkeypatch.setattr(keep, "files", lambda r: {"webapp/backend/app/x.py": 'U = "https://new.net/a"'})
    assert keep.record("x") == 1 and json.loads(p.read_text(encoding="utf-8"))["source"] == ["gone.net", "new.net"]


def test_a_release_asks_first():
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    body = src[src.index("def do_tests():"):]
    assert re.search(r"gone = keep\.check\(HERE\)\s+if gone:[\s\S]{0,400}?sys\.exit\(1\)", body) and body.index("keep.check(HERE)") < body.index("compile every")
