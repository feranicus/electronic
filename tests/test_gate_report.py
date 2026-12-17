"""A red CI gate must say what broke where anyone can read it (2026-12-17, b383fe6).

The step log of a public repo needs a GitHub login; annotations and the job summary do not. The gate
went red and the world could read "exit code 1" and nothing else. ci_gate_report.py turns the tee'd
log into annotations; these tests pin the parser AND the wiring (class 9: correct and unreachable is
not a control).
"""
import os
import sys

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import ci_gate_report as g  # noqa: E402

RED_LOG = """\
  PASS  unbranded CN + count() error      -> refused
  [!] DO_API_TOKEN not found locally. The spend watcher still runs
  $ python -m pytest tests/ -q
....F..
=================================== FAILURES ===================================
Traceback (most recent call last):
  File "x.py", line 1, in <module>
    boom()
KeyError: 'kaneo'
=========================== short test summary info ============================
FAILED tests/test_tasks.py::test_route_written - AssertionError: assert 1 == 0
ERROR tests/test_taskgate.py::test_flow - ImportError: cannot import name 'x'
1 failed, 1 error, 5 passed in 3.2s
[X] a unit test FAILED — not shipping. Fix it, then re-run: python ship.py
"""


def test_every_decisive_line_becomes_a_finding_and_tests_come_first():
    f = g.findings(RED_LOG.splitlines())
    titles = [t for t, _ in f]
    msgs = " | ".join(m for _, m in f)
    assert titles[:2] == ["pytest failed", "pytest error"], titles
    assert "tests/test_tasks.py::test_route_written - AssertionError: assert 1 == 0" in msgs
    assert "ImportError: cannot import name 'x'" in msgs
    assert "a unit test FAILED" in msgs
    # class 25: a traceback's cause is its LAST line, not a frame
    assert ("exception", "KeyError: 'kaneo'") in f
    assert not any("boom()" in m or "File " in m for m in msgs.split(" | "))


def test_advisory_lines_from_a_green_run_are_not_findings():
    """Annotations are capped per step; an advisory line that fires on every run would push the
    real cause off the list (benign-every-time is the enemy)."""
    f = g.findings(RED_LOG.splitlines())
    assert not any("DO_API_TOKEN" in m for _, m in f)
    assert not any("PASS" in m for _, m in f)


def test_a_log_with_no_verdict_says_so_rather_than_passing_silently(tmp_path, capsys):
    p = tmp_path / "gate.log"
    p.write_bytes(b"just noise\n")
    assert g.main(["x", str(p)]) == 0
    assert "names no verdict" in capsys.readouterr().out


def test_an_unreadable_log_is_reported_not_invented(tmp_path, capsys):
    assert g.main(["x", str(tmp_path / "missing.log")]) == 1
    assert "could not be read" in capsys.readouterr().out


def test_annotation_messages_are_escaped():
    assert g._esc("100%\nnext") == "100%25%0Anext"


def test_summary_carries_the_tail_before_the_verdict(tmp_path, monkeypatch):
    log = tmp_path / "gate.log"
    log.write_bytes(RED_LOG.encode("utf-8"))
    summ = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summ))
    g.main(["x", str(log)])
    text = summ.read_text(encoding="utf-8")
    assert "test_route_written" in text and "short test summary info" in text


def _steps():
    with open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), "rb") as fh:
        return yaml.safe_load(fh.read())["jobs"]["quality-and-secrets"]["steps"]


def test_the_gate_log_is_teed_without_losing_the_gates_exit_code():
    gate = [s for s in _steps() if "ship.py --test" in (s.get("run") or "")]
    assert gate, "the gate step is gone"
    run = gate[0]["run"]
    assert "tee" in run and "gate.log" in run, "the gate log is no longer kept for the report"
    # class 42: without pipefail `| tee` reports tee's exit code and a red gate turns green
    assert "set -o pipefail" in run.split("docker run")[0], "pipefail must precede the pipe"


def test_the_report_runs_only_on_failure_and_reads_the_same_log():
    rep = [s for s in _steps() if "ci_gate_report.py" in (s.get("run") or "")]
    assert rep, "nothing turns a red gate into a readable cause"
    assert str(rep[0].get("if", "")).strip() == "failure()"
    assert "gate.log" in rep[0]["run"]
    names = [s.get("name") for s in _steps()]
    assert names.index(rep[0]["name"]) > [i for i, s in enumerate(_steps())
                                         if "ship.py --test" in (s.get("run") or "")][0]
