"""test_mechanisms_report.py — every place the four models are used, not just assessments.

THE OPERATOR'S CORRECTION (6 Dec 2026): *"Remember that except for assessments we have release
notes and all the perseus AI SOC is using also our AI models — it needs to provide deep dive
assessment for all of the mechanisms where we use our 4 LLM's."*

He was right, and the report was actively misleading about it. It opened with

    LIFETIME COST : $3.4069   over 664 assessment(s)

which is ONE mechanism, and buried the fact that on his own meter the biggest single spender was
`perseus-incident` at $0.7621 — the AI SOC, not an assessment. Measured over his 30-day window:
AI SOC 50.9%, customer assessments 25.9%, everything else 23.1%.

Worse, **$0.3413 of $1.8522 (18%) was filed under `uvicorn`** — the name of the web server
process, not of any mechanism. `enrich._caller()` falls back to `__main__.__file__`, which is
correct for a script and useless in a long-lived server, so the shield panel, the attack digest,
the deal-registration panel, the assistant and the in-app release notes were one indistinguishable
bucket. `enrich.as_caller()` is the one home for fixing that at the call site, and the five sites
now use it.

What this file pins down:
  * the join is over the METER's rows, never over the MECHANISMS table — a spender the table does
    not know about must be reported as UNKNOWN, never dropped (class 1);
  * a process name is called out as the absence of a label, not listed as if it explained
    something (class 7: a detail that renders identically whether or not anything was measured);
  * the totals add up to the meter's own numbers, so the share percentages cannot drift.
"""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# HIS ACTUAL METER, transcribed from the 6 Dec run.
HIS_METER = {
    "cap_usd": 3.0, "today_usd": 0.0316, "healthy": True,
    "per_caller": [
        {"caller": "perseus-incident", "calls": 1340, "usd": 0.7621},
        {"caller": "run_assessment", "calls": 88, "usd": 0.4364},
        {"caller": "uvicorn", "calls": 319, "usd": 0.3413},
        {"caller": "perseus-rule-review", "calls": 143, "usd": 0.1809},
        {"caller": "release_notes", "calls": 91, "usd": 0.0873},
        {"caller": "author_geopol", "calls": 22, "usd": 0.0278},
        {"caller": "audit_fp", "calls": 11, "usd": 0.0093},
        {"caller": "enrich", "calls": 4, "usd": 0.0071},
    ],
}


@pytest.fixture()
def cr():
    spec = importlib.util.spec_from_file_location("cost_report_under_test",
                                                  os.path.join(ROOT, "cost_report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_meter_row_appears_exactly_once(cr):
    """CLASS 1. The meter decides the set of spenders; this table only annotates it. A join that
    drops what it does not recognise is how an unknown spender becomes invisible on a surprise
    bill — which is the exact situation this was written during."""
    rows, total, _unl = cr.mechanisms(HIS_METER)
    assert len(rows) == len(HIS_METER["per_caller"])
    assert [r["caller"] for r in rows] == [c["caller"] for c in HIS_METER["per_caller"]]
    assert round(total, 4) == round(sum(c["usd"] for c in HIS_METER["per_caller"]), 4)


def test_a_caller_the_table_does_not_know_is_UNKNOWN_not_dropped(cr):
    m = {"per_caller": [{"caller": "some-new-thing", "calls": 3, "usd": 1.0}]}
    rows, total, _ = cr.mechanisms(m)
    assert len(rows) == 1 and total == 1.0
    assert rows[0]["kind"] == "unknown"
    assert "UNKNOWN" in rows[0]["what"]


def test_a_process_name_is_flagged_as_the_absence_of_a_label(cr):
    """`uvicorn` is not a mechanism. Listing it as one would answer 'where did the money go?' with
    'the web server', which names nothing actionable (class 26)."""
    rows, total, unlabelled = cr.mechanisms(HIS_METER)
    uv = [r for r in rows if r["caller"] == "uvicorn"][0]
    assert uv["kind"] == "unlabelled"
    assert "NOT A MECHANISM" in uv["what"]
    assert round(unlabelled, 4) == 0.3413, "the unattributed total is wrong: %s" % unlabelled
    assert unlabelled / total > 0.15, "18% of spend unattributed must not round away"


@pytest.mark.parametrize("name", ["uvicorn", "python", "python3", "gunicorn", "unknown", ""])
def test_every_process_name_shape_counts_as_unlabelled(cr, name):
    rows, _t, unlabelled = cr.mechanisms({"per_caller": [{"caller": name, "calls": 1, "usd": 2.0}]})
    assert rows[0]["kind"] == "unlabelled" and unlabelled == 2.0


def test_the_ai_soc_outweighs_assessments_on_his_numbers(cr, capsys):
    """THE CORRECTION ITSELF. If this ever reads the other way the report is lying about which
    half of the system costs money."""
    rows, total, _ = cr.mechanisms(HIS_METER)
    soc = sum(r["usd"] for r in rows if r["caller"].startswith("perseus"))
    ass = sum(r["usd"] for r in rows if r["caller"] in ("run_assessment", "enrich",
                                                        "author_geopol", "audit_fp"))
    assert soc > ass, "the AI SOC (%.4f) should outspend assessments (%.4f) here" % (soc, ass)
    assert round(100 * soc / total) == 51
    cr.render_mechanisms(HIS_METER)
    out = capsys.readouterr().out
    assert "AI SOC (perseus)" in out and "customer assessments" in out
    assert "perseus-incident" in out.split("TOTAL")[0], "the biggest spender is not listed first"


def test_the_render_names_what_fires_each_mechanism(cr, capsys):
    """A cost without a trigger cannot be acted on. 'every 10 min (144/day)' is the sentence that
    explains a steady daily drip; 'per run you start' explains a spike."""
    cr.render_mechanisms(HIS_METER)
    out = capsys.readouterr().out
    assert "every 10 min" in out, "the 144-passes-a-day cadence is not shown"
    assert "Sun 05:20" in out
    assert "per run you start" in out
    assert "every release" in out


def test_an_empty_or_broken_meter_says_so_rather_than_printing_zeros(cr, capsys):
    """Class 1 again: no data is not $0.00 of spend."""
    cr.render_mechanisms({"error": "remote read failed"})
    out = capsys.readouterr().out
    assert "nothing can be attributed" in out
    assert "0.0000" not in out, "it rendered a total from no measurement"


def test_the_in_process_mechanisms_actually_label_themselves(cr):
    """BEHAVIOUR AND WIRING (class 9). The table being right is half of it; the call sites setting
    a label is the half that changes the next invoice. DERIVED from the files, not hand-listed."""
    app = os.path.join(ROOT, "webapp", "backend", "app")
    expected = {"shield_panel.py": "shield-panel", "attack_digest.py": "attack-digest",
                "release_notes.py": "release-notes", "dealreg_panel.py": "dealreg-panel"}
    for fname, label in expected.items():
        src = open(os.path.join(app, fname), encoding="utf-8").read()
        code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
        assert "as_caller(" in code, "%s still reports itself as the process" % fname
        assert '"%s"' % label in code, "%s does not use the label %r" % (fname, label)
        assert label in cr.MECHANISMS, "%s is labelled but MECHANISMS cannot describe it" % label


def test_as_caller_restores_and_pops(cr):
    """The idiom perseus hand-rolled twice. The pop case matters: leaving a stale label behind
    misattributes whatever runs next in the same process."""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts"))
    os.environ.pop("LLM_CALLER", None)
    import enrich as E
    with E.as_caller("shield-panel"):
        assert os.environ["LLM_CALLER"] == "shield-panel"
    assert "LLM_CALLER" not in os.environ, "a stale label was left behind"

    os.environ["LLM_CALLER"] = "outer"
    try:
        with E.as_caller("inner"):
            assert os.environ["LLM_CALLER"] == "inner"
        assert os.environ["LLM_CALLER"] == "outer", "the previous caller was not restored"
        # ...and it must survive an exception, or one failing panel poisons the next one's label.
        try:
            with E.as_caller("boom"):
                raise RuntimeError("x")
        except RuntimeError:
            pass
        assert os.environ["LLM_CALLER"] == "outer"
    finally:
        os.environ.pop("LLM_CALLER", None)
