"""Perseus advises, a person says yes (perseus/advice.py)."""
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "perseus"), os.path.join(ROOT, "webapp", "backend")):
    sys.path.insert(0, p)
from perseus import advice as A, ruleset as RS  # noqa: E402

NOW = time.time()
ADMIN = "feranicus@s4biz.io"


@pytest.fixture()
def W(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "ASKED", str(tmp_path / "perseus_advice.json"))
    monkeypatch.setattr(A, "ANSWERS", str(tmp_path / "perseus_answers.json"))
    monkeypatch.delenv("PERSEUS_AUTO", raising=False)
    return tmp_path


def rule(**k):
    return dict({"id": "r1", "pattern": "/xxadmin", "tier": RS.TIER_DETECT, "created": NOW - 3 * 86400, "hits": 9, "clean_hits": 0, "reviewers": ["a", "b", "c"], "why": "guessing"}, **k)


def say(p, answer="yes", i="r1", pattern="/xxadmin", ts=NOW):
    (p / "perseus_answers.json").write_text(json.dumps({i: {"answer": answer, "by": ADMIN, "ts": ts, "pattern": pattern}}))


EV = [{"path": "/xxadmin/a", "status": 404, "service": "web", "ip": "192.0.2.1"}, {"path": "/xxadmin/b", "status": 404, "service": "web", "ip": "192.0.2.2"},
      {"path": "/xxadmin/real", "status": 200, "service": "crm", "ip": "192.0.2.3"}, {"path": "/", "status": 200, "service": "web", "ip": "192.0.2.3"}]


def test_the_message_says_what_was_hit_what_changes_and_what_can_go_wrong(W):
    f = A.facts(rule(), EV, set())
    assert (f["hostile"], f["clean"], f["sources"], f["where"]) == (2, 1, 2, [("web", 2)])
    t = A.text(rule(), f)
    assert "1 of 4 requests" in t and "/xxadmin/a" in t and "Without your yes nothing changes" in t


def test_asked_once_a_week_and_again_when_it_was_not_delivered(W):
    got = []
    assert A.ask({}, [rule()], EV, set(), lambda *a: False, NOW) == []
    assert A.ask({}, [rule()], EV, set(), lambda t, k: got.append(k) or True, NOW) == ["r1"]
    assert A.ask({}, [rule()], EV, set(), lambda *a: got.append(1) or True, NOW + 86400) == [] and len(got) == 1
    assert A.ask({}, [rule()], EV, set(), lambda *a: True, NOW + 8 * 86400) == ["r1"]
    assert [b["callback_data"] for b in got[0]["inline_keyboard"][0]] == ["sh:rule-r1:yes", "sh:rule-r1:no"]


def test_yes_blocks_no_puts_away(W):
    rs = {"rules": [rule()]}
    say(W)
    assert "blocks now" in A.answers(rs, now=NOW)[0][1] and rs["rules"][0]["tier"] == RS.TIER_BLOCK
    rs = {"rules": [rule()]}
    say(W, "no")
    A.answers(rs, now=NOW)
    assert rs["rules"][0]["tier"] == RS.TIER_RETIRED


@pytest.mark.parametrize("r", [rule(clean_hits=1), rule(hits=0), rule(created=NOW), rule(reviewers=["a"]), rule(demoted=NOW + 5), rule(pattern="/other")])
def test_a_yes_helps_no_rule_that_is_not_ready(W, r):
    say(W)
    rs = {"rules": [r]}
    A.answers(rs, now=NOW)
    assert rs["rules"][0]["tier"] == RS.TIER_DETECT


def test_without_a_yes_nothing_may_block(W, monkeypatch):
    assert not A.may_block(rule()) and A.may_block(rule(yes={"by": ADMIN, "ts": NOW})) and not A.may_block(rule(yes={"by": "", "ts": NOW}))
    monkeypatch.setenv("PERSEUS_AUTO", "1")
    assert A.may_block(rule())


def test_the_hub_carries_it_out_and_an_answer_that_came_meanwhile_stays(W, monkeypatch):
    import hub
    rs, sent, pub = {"rules": [rule()]}, [], []
    say(W)
    monkeypatch.setattr(hub, "ADV", A)
    monkeypatch.setattr(hub.RS, "load", lambda: rs)
    monkeypatch.setattr(hub, "publish", lambda r, e: pub.append(r["rules"][0]["tier"]))

    def save(_):
        d = json.loads((W / "perseus_answers.json").read_text())
        (W / "perseus_answers.json").write_text(json.dumps(dict(d, r2={"answer": "no"})))
        return True
    monkeypatch.setattr(hub.RS, "save", save)
    hub.heed(lambda t, k: sent.append(t))
    assert pub == [RS.TIER_BLOCK] and "blocks now" in sent[0] and list(json.loads((W / "perseus_answers.json").read_text())) == ["r2"]
    seen = []
    monkeypatch.setattr(hub, "heed", lambda: seen.append("heed"))
    monkeypatch.setattr(hub.INC, "run", lambda **k: seen.append("run"))
    hub.watch()
    hub.watch(dry_run=True)
    assert seen == ["heed", "run", "run"]


def test_only_an_administrator_and_only_an_open_question(tmp_path, monkeypatch):
    from app import shield_console as SC
    monkeypatch.setattr(SC, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(SC, "DECISIONS", str(tmp_path / "shield_decisions.json"))
    (tmp_path / "perseus_advice.json").write_text(json.dumps({"r1": {"ts": NOW, "pattern": "/xxadmin"}}))
    out = tmp_path / "perseus_answers.json"
    for i, act, by in (("r1", "yes", "stranger@evil.example"), ("r1", "block", ADMIN), ("r9", "yes", ADMIN), ("r1", "yes", "")):
        good, bad = SC._answer_rule(i, act, {"by": by}, NOW)
        assert not good and bad and not out.exists(), (i, act, by)
    (tmp_path / "shield_decisions.json").write_text(json.dumps({"rule-r1": {"action": "yes", "by": ADMIN}}))
    SC.apply_decisions(object())
    assert json.loads(out.read_text())["r1"]["pattern"] == "/xxadmin" and "rule-r1" not in json.loads((tmp_path / "shield_decisions.json").read_text())


@pytest.mark.parametrize("auto,tier", [("0", RS.TIER_DETECT), ("1", RS.TIER_BLOCK)])
def test_the_daily_cycle_asks_and_does_not_block(W, monkeypatch, auto, tier):
    import hub
    monkeypatch.setenv("PERSEUS_AUTO", auto)
    rs, asked = dict(RS.blank(), rules=[rule()]), []
    monkeypatch.setattr(hub, "ADV", A)
    monkeypatch.setattr(hub.RS, "load", lambda *a: rs)
    monkeypatch.setattr(hub.RS, "save", lambda *a, **k: True)
    monkeypatch.setattr(hub, "publish", lambda *a, **k: None)
    monkeypatch.setattr(hub, "served_corpus", lambda *a: ([], 0, ""))
    monkeypatch.setattr(hub, "seed", lambda *a, **k: {"added": []})
    monkeypatch.setattr(hub, "collect", lambda host, days: ([dict(e, _ts=time.time()) for e in EV if e["path"] != "/xxadmin/real"], [], ""))
    for n in ("ask_panel", "ask_rule_review", "ask_thresholds"):
        monkeypatch.setattr(hub, n, lambda *a, _n=n, **k: pytest.fail(_n + " was called"))
    monkeypatch.setattr(hub.AB, "atomic_write", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(hub, "_buttons", lambda t, k: asked.append(t) or True)
    rep, out = hub.cycle(days=2, dry_run=False, panel=False)
    r = [x for x in out["rules"] if x["id"] == "r1"][0]
    assert r["tier"] == tier and len(asked) == (auto == "0") and bool(rep["waiting"]) == (auto == "0")
    assert ("YOUR YES" in hub.render(rep)) == (auto == "0")
