"""test_cost_ledger_backfill.py — the report manufactured the history it reported.

THE OPERATOR'S CHALLENGE (6 Dec 2026): *"I hadn't made any assessments today. According to my colt
bot the last assessment was done on 02/12 and it was done by me. so what kind of 50 assessments are
we talking about and who made those ... Or something is very wrong with your calculations."*

Something was very wrong. `cost_report.py` ran `--backfill --snapshot` on EVERY invocation, two
lines below a docstring promising it "reads it READ-ONLY ... it changes nothing on the droplet".
And the backfill, whose own docstring said "idempotent -- re-running never double-counts", had:

    ts = float(ts or 0) or time.time()

An `assess_done` event with no usable timestamp was given **the moment the backfill ran**. The
dedupe key is `(ts, company)`, so that row could never match an existing one and was re-inserted
on every single run — dated TODAY, because `day` is derived from the same invented timestamp.

Measured consequence, from his own two runs 34 minutes apart with no assessments in between:

    10:21   LIFETIME 639 assessments      2026-12-06   25 runs   $0.0949
    10:55   LIFETIME 664 assessments      2026-12-06   50 runs   $0.1898

Every one of those "runs" was created by the act of asking. The tool was being used to investigate
unexplained spend, and it was inventing the evidence — and the assistant then read those rows back
to him as "your testing". Defect class 1 in its purest form: the measurement changed its subject,
and class 3, because nothing could ever contradict it.

Three properties are pinned here:
  1. an event with no timestamp is SKIPPED and COUNTED, never dated "now";
  2. backfill is genuinely idempotent — run it ten times, the ledger does not move;
  3. the report does not write at all unless asked.
"""
import datetime
import importlib.util
import json
import os
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")


@pytest.fixture()
def cl(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "cost_ledger_under_test", os.path.join(SCRIPTS, "cost_ledger.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.LEDGER = str(tmp_path / "cost_ledger.sqlite")
    return mod


def _events(tmp_path, dated=1, undated=4):
    """events.log holding `dated` events WITH a timestamp and `undated` without one."""
    p = tmp_path / "events.log"
    lines = []
    for i in range(dated):
        lines.append(json.dumps({"evt": "assess_done", "ts": 1764000000.0 + i,
                                 "company": "skon.de", "qwen_cost_usd": 0.0044,
                                 "crit": 1, "high": 2, "med": 3, "low": 4, "total_ms": 12345 + i}))
    for co in ("skon.de", "Sberbank", "heidelberg.com", "Suzuki")[:undated]:
        lines.append(json.dumps({"evt": "assess_done", "company": co, "qwen_cost_usd": 0.0051,
                                 "crit": 0, "high": 1, "med": 1, "low": 0, "total_ms": 999}))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(p)


# ------------------------------------------------------------------ the three properties

def test_an_event_with_no_timestamp_is_skipped_not_dated_today(cl, tmp_path):
    """THE BUG. A row dated 'whenever the report ran' is indistinguishable from real work."""
    ev = _events(tmp_path)
    r = cl.backfill_from_events(ev)
    assert r["added"] == 1, "the dated event should be the only thing inserted: %s" % r
    assert r["undated_skipped"] == 4, "undated events were not counted: %s" % r
    assert cl.totals()["assessments_total"] == 1

    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    days = {d["day"] for d in cl.per_day(30)}
    assert today not in days, (
        "the backfill created rows dated TODAY out of undated events — that is the bug")


def test_backfill_really_is_idempotent(cl, tmp_path):
    """The docstring claimed this for months while the opposite was true. Ten runs, not two:
    the operator's two runs could have been a coincidence; ten cannot."""
    ev = _events(tmp_path)
    cl.backfill_from_events(ev)
    after_first = cl.totals()["assessments_total"]
    for _ in range(9):
        cl.backfill_from_events(ev)
        time.sleep(0.002)          # the old bug needed only the clock to move
    assert cl.totals()["assessments_total"] == after_first, (
        "the ledger grew on re-run: %d -> %d" % (after_first, cl.totals()["assessments_total"]))


def test_the_old_invented_timestamp_would_still_be_caught(cl, tmp_path):
    """CLASS 12/3: prove the fixture reproduces the fault, or this file tests nothing. The old
    line is simulated directly — if `time.time()` comes back as a fallback, rows multiply."""
    ev = _events(tmp_path)
    c = cl._conn()

    def old_shape_backfill():
        added = 0
        for line in open(ev):
            e = json.loads(line)
            ts = float(e.get("ts") or 0) or time.time()          # THE LINE THAT WAS THERE
            co = e.get("company")
            if c.execute("SELECT 1 FROM assessments WHERE ts=? AND company=?",
                         (ts, co)).fetchone():
                continue
            with c:
                c.execute("INSERT INTO assessments (ts,day,company,user,source,model,cost_usd,"
                          "tokens_in,tokens_out,crit,high,med,low,total_ms)"
                          " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (ts, datetime.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d"),
                           co, None, "backfill", None, float(e.get("qwen_cost_usd") or 0), 0, 0,
                           int(e["crit"]), int(e["high"]), int(e["med"]), int(e["low"]),
                           int(e["total_ms"])))
            added += 1
        return added

    first = old_shape_backfill()
    time.sleep(0.01)
    second = old_shape_backfill()
    c.close()
    assert first == 5 and second == 4, (
        "the fixture no longer reproduces the re-insert (%d then %d); without that, the "
        "assertions above measure nothing" % (first, second))


# ------------------------------------------------------------------ the repair

def test_duplicates_are_found_reported_and_only_deleted_when_asked(cl, tmp_path):
    """The books are the operator's. A dry run is the default; deleting is a decision."""
    ev = _events(tmp_path)
    c = cl._conn()
    for run in range(4):                       # four report runs, the old way
        for line in open(ev):
            e = json.loads(line)
            ts = float(e.get("ts") or 0) or time.time()
            with c:
                c.execute("INSERT INTO assessments (ts,day,company,user,source,model,cost_usd,"
                          "tokens_in,tokens_out,crit,high,med,low,total_ms)"
                          " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (ts, datetime.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d"),
                           e["company"], None, "backfill", None, float(e["qwen_cost_usd"]), 0, 0,
                           e["crit"], e["high"], e["med"], e["low"], e["total_ms"]))
        time.sleep(0.01)
    c.close()
    before = cl.totals()["assessments_total"]
    # 5 events x 4 runs, inserted unconditionally here because this fixture reproduces the
    # RE-INSERT, not the dedupe. (First draft asserted 17, carried over from a probe that did
    # dedupe the dated row — the number has to come from what this fixture actually does.)
    assert before == 20, before

    dry = cl.prune_duplicates(apply=False)
    assert dry["applied"] is False
    assert dry["rows_to_delete"] > 0
    assert cl.totals()["assessments_total"] == before, "a DRY RUN deleted rows"
    assert dry["cost_usd_overstated"] > 0, "it does not say how much cost was overstated"

    done = cl.prune_duplicates(apply=True)
    assert done["applied"] is True
    assert cl.totals()["assessments_total"] == 5, cl.totals()

    again = cl.prune_duplicates(apply=True)
    assert again["rows_to_delete"] == 0, "pruning is not stable: %s" % again


def test_pruning_keeps_the_earliest_row_of_each_group(cl):
    """The earliest row is the one whose timestamp came from the EVENT; the later copies are the
    ones a backfill stamped with its own clock."""
    c = cl._conn()
    for ts in (1000.0, 2000.0, 3000.0):
        with c:
            c.execute("INSERT INTO assessments (ts,day,company,user,source,model,cost_usd,"
                      "tokens_in,tokens_out,crit,high,med,low,total_ms)"
                      " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (ts, "2026-01-01", "acme.com", None, "x", None, 0.01, 0, 0, 1, 1, 1, 1, 42))
    c.close()
    groups = cl.duplicate_groups()
    assert len(groups) == 1 and groups[0]["keep_ts"] == 1000.0, groups
    cl.prune_duplicates(apply=True)
    c = cl._conn()
    left = c.execute("SELECT ts FROM assessments").fetchall()
    c.close()
    assert [r[0] for r in left] == [1000.0]


def test_two_genuinely_different_runs_are_not_treated_as_duplicates(cl):
    """RECALL. total_ms is a wall-clock in milliseconds, so two real assessments of the same
    company essentially never match on it. A pruner that eats real history is worse than the bug."""
    c = cl._conn()
    for ms in (41111, 52222):
        with c:
            c.execute("INSERT INTO assessments (ts,day,company,user,source,model,cost_usd,"
                      "tokens_in,tokens_out,crit,high,med,low,total_ms)"
                      " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (1000.0 + ms, "2026-01-01", "acme.com", None, "x", None,
                       0.01, 0, 0, 1, 1, 1, 1, ms))
    c.close()
    assert cl.duplicate_groups() == []
    assert cl.prune_duplicates(apply=True)["rows_to_delete"] == 0
    assert cl.totals()["assessments_total"] == 2


# ------------------------------------------------------------------ the report stops writing

def test_the_report_is_read_only_unless_explicitly_asked():
    """BEHAVIOUR AND WIRING (class 9). Fixing the backfill is half of it; the other half is that
    an instrument you reach for BECAUSE the numbers look wrong must not change the numbers."""
    src = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index('args = "--backfill" if')
    seg = code[i:i + 400]
    assert '"--backfill" in sys.argv' in seg, (
        "backfill is not gated on an explicit flag — the report writes on every run again")
    assert '"--no-backfill"' not in code, (
        "the old opt-OUT flag is still there; the default must be not to write")
    assert '--snapshot' in seg and 'in sys.argv' in seg, (
        "the snapshot (which appends to events.log) is not gated either")


def test_the_docstring_no_longer_claims_what_was_false():
    """CLASS 17. A doc that says 'idempotent' and 'changes nothing' about code that did neither is
    worse than no doc: it is why nobody looked here for months."""
    rep = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    led = open(os.path.join(SCRIPTS, "cost_ledger.py"), encoding="utf-8").read()
    assert "It is idempotent -- re-running never double-counts." not in led, (
        "cost_ledger still asserts the claim that was false")
    assert "2026-12-06" in rep, "the correction is undated; nobody can find the run behind it"
    assert "--duplicates" in rep, "the repair is not documented where the operator will look"
