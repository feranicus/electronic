"""test_duplicate_answer.py -- the all-clear that was printed over 689 re-inserted rows.

THE INCIDENT (6 Dec 2026, the ship at 13:04). The duplicate check added to ship.py that morning
printed:

    [ok] cost ledger: no re-inserted rows

on a run whose own database backup, four lines earlier, reported `assessments=689` -- a ledger
holding roughly 75 rows that the old self-writing report had manufactured. Nothing was wrong with
the ledger reader, the ssh, or the container. The check ran BEFORE the deploy, so it questioned
the container still running the PREVIOUS image, whose `cost_ledger.py` had never heard of
`--duplicates`. An unknown flag is not an error: the script ignored it and printed its ordinary
report. That object has no `rows_to_delete` key, and

    _n = int(_j.get('rows_to_delete') or 0)

turned "I did not answer that question" into "the answer is zero".

Defect class 1 in the same shape as the bug it was built to find: a check that could not see its
subject, reporting innocence about it. And class 3, because no ledger contents could ever have
made that line say anything else.

A SECOND FAULT, found while fixing the first and never shipped: the fixed `cost_ledger.py`
__main__ prints the `--duplicates` object AND THEN its ordinary report, so a correct container
answers with TWO top-level JSON objects. `json.loads(everything)` raises "Extra data" on that, so
the first repair would have reported UNKNOWN on every future ship -- honest, but a check that
never once works (class 2). The decoder now reads the objects one at a time.

A THIRD, at the other end of the same wire: `cost_report._remote()` returned only the object
containing "ledger", so `--duplicates` sent the flag, the droplet did the work, and the answer was
dropped on the way home -- the operator would have seen the ordinary report and no mention of
duplicates at all (class 34).

The payloads below are built from cost_ledger.py's real `__main__`, not from an idea of it.
"""
import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def cr():
    spec = importlib.util.spec_from_file_location(
        "cost_report_under_test", os.path.join(ROOT, "cost_report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------- the payloads, as the box prints them

REPORT = {"ledger": "/data/cost_ledger.sqlite",
          "totals": {"assessments_total": 689, "cost_usd_total": 2.6031},
          "per_day": [{"day": "2026-12-06", "runs": 75, "cost_usd": 0.2847}],
          "per_company": [{"company": "skon.de", "runs": 31}]}
DUPES = {"groups": 25, "rows_to_delete": 75, "cost_usd_overstated": 0.2847, "applied": False}


def old_image_output():
    """An image from before the flag existed: the flag is ignored, one object is printed."""
    return json.dumps(REPORT, indent=2) + "\n"


def new_image_output():
    """The current image: the duplicates object, then the ordinary report. TWO objects."""
    return json.dumps(DUPES, indent=2) + "\n" + json.dumps(REPORT, indent=2) + "\n"


# --------------------------------------------------------------- class 12: prove the fixture

def test_the_fixture_reproduces_the_fault(cr):
    """Without this, everything below measures nothing. The old line, run on the old payload,
    must still produce the false zero -- and `json.loads` of the new payload must still die."""
    j = json.loads(old_image_output())
    assert int(j.get("rows_to_delete") or 0) == 0, (
        "the old payload no longer produces the false zero; the fixture is wrong")
    with pytest.raises(ValueError):
        json.loads(new_image_output())          # "Extra data" -- the second fault, reproduced


# --------------------------------------------------------------- the three properties

def test_an_image_that_cannot_answer_raises_instead_of_reporting_zero(cr):
    with pytest.raises(ValueError) as e:
        cr.duplicate_rows_from(old_image_output())
    msg = str(e.value)
    assert "predates --duplicates" in msg, msg
    # CLASS 26: the message must name what it saw, or the next person debugs the wrong thing.
    assert "ledger" in msg and "totals" in msg, (
        "the failure does not say what the container answered instead: %s" % msg)


def test_a_current_image_is_read_correctly_through_two_objects(cr):
    assert cr.duplicate_rows_from(new_image_output()) == (75, 25, 0.2847)


def test_a_clean_ledger_is_distinguishable_from_an_unanswered_question(cr):
    """The whole point. Zero must be reachable, and only from an answer that says zero."""
    clean = dict(DUPES, groups=0, rows_to_delete=0, cost_usd_overstated=0.0)
    out = json.dumps(clean, indent=2) + "\n" + json.dumps(REPORT, indent=2) + "\n"
    assert cr.duplicate_rows_from(out) == (0, 0, 0.0)


@pytest.mark.parametrize("out,why", [
    ("", "no output at all"),
    ("Error response from daemon: No such container: colt-web\n", "no JSON"),
    ("{not json at all", "unparseable"),
])
def test_an_unreadable_answer_raises_and_never_reads_as_clean(cr, out, why):
    with pytest.raises(ValueError):
        cr.duplicate_rows_from(out)


# --------------------------------------------------------------- the other end of the wire

def test_remote_keeps_the_duplicates_object_as_well_as_the_report(cr, monkeypatch):
    """CLASS 34. The flag reached the droplet and the answer came back; the bug was that nobody
    kept it. Assert the value at THIS hop, not just at the one the renderer reads."""
    class _R(object):
        returncode, stdout, stderr = 0, new_image_output(), ""
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **k: _R())
    cr._DUP[0] = "not none, so a failure to set it cannot pass"
    d = cr._remote("--duplicates")
    assert "ledger" in d and d["totals"]["assessments_total"] == 689, d
    assert cr._DUP[0] == DUPES, "the duplicates object was discarded on the way home"


def test_remote_reports_none_when_the_image_did_not_answer(cr, monkeypatch):
    class _R(object):
        returncode, stdout, stderr = 0, old_image_output(), ""
    monkeypatch.setattr(cr.subprocess, "run", lambda *a, **k: _R())
    cr._DUP[0] = {"rows_to_delete": 999}
    cr._remote("--duplicates")
    assert cr._DUP[0] is None, (
        "an image that ignored the flag left a stale answer in place, which renders as a number")


def test_json_objects_reads_a_sequence_in_order(cr):
    objs = cr.json_objects("noise\n" + json.dumps({"a": 1}) + "\n" + json.dumps({"b": 2}) + "\n")
    assert objs == [{"a": 1}, {"b": 2}], objs


# --------------------------------------------------------------- class 9: behaviour AND wiring

def test_both_call_sites_use_the_shared_reader():
    """A correct parser nobody calls is not a repair. ship.py had its own copy for ten minutes;
    `_remote` had a third shape. One home, two call sites, asserted at the call sites."""
    ship = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    ship_code = "\n".join(l for l in ship.split("\n") if not l.lstrip().startswith("#"))
    assert "duplicate_rows_from(_out)" in ship_code, (
        "ship.py no longer reads the answer through the shared reader")
    assert "_j.get('rows_to_delete')" not in ship_code, (
        "the coercing read is back in ship.py")
    assert "def duplicate_rows_from" not in ship_code, (
        "ship.py has its own copy again (class 32)")

    rep = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    rep_code = "\n".join(l for l in rep.split("\n") if not l.lstrip().startswith("#"))
    assert 'rfind(\'{\\n  "ledger"\')' not in rep_code, (
        "_remote is back to slicing for one object and dropping the rest")
    assert "_DUP[0] is None" in rep_code, (
        "cost_report no longer refuses to be silent about an unanswered --duplicates")
