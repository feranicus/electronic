"""test_release_notes.py — the release notes must actually be written AND actually be sent.

STANDING RULE (operator, 9 Aug 2026): every release, the same four panel models write the notes,
and they go to feranicus@s4biz.io through the Gmail API gateway and to Telegram.

This exists because the rule is worthless if it lives only in prose. The recurring failure in this
repo is not a check that reports the wrong answer; it is a check that quietly stops running —
the ruff gate that skipped for weeks, the model probe that could not see its own key, the roster
check that was always SKIP. So: assert the wiring, not the intention.
"""
import ast
import importlib.util as ilu
import os
import re
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIP = os.path.join(ROOT, "ship.py")
LOCAL = os.path.join(ROOT, "release_notes.py")
REMOTE = os.path.join(ROOT, "webapp", "backend", "app", "release_notes.py")


def _read(p):
    return open(p, encoding="utf-8").read()


def _rn():
    sys.modules.setdefault("app", types.ModuleType("app"))
    spec = ilu.spec_from_file_location("rn_under_test", REMOTE)
    m = ilu.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_same_four_models_that_review_the_gate_write_the_notes():
    """Four vendors, so a provider-wide 429 cannot silence the whole panel."""
    # MECHANISM REWRITTEN 11 NOV 2026, ORIGINAL REASONING KEPT.
    #
    # This used to read SOLDIERS and AUDITORS out of quorum.py as string LITERALS with a regex.
    # That was the right check while they were literals, and it already had one scar: a
    # case-sensitive pattern missed `gemma-4-31B-it` and silently scored the panel as three.
    #
    # They are no longer literals. DigitalOcean retired two chained models and five separate
    # hardcoded rosters went on naming the dead for two days, so quorum.py, release_notes.py and
    # proteus.py now all DERIVE from enrich._FALLBACKS the way perseus already did. Parsing source
    # text cannot see a computed value, so the check now imports and compares the real objects,
    # which asserts the property the old regex was only approximating: one roster, not four.
    import importlib.util as _il
    _qp = os.path.join(ROOT, "deploy", "stagegate", "quorum.py")
    _sp = _il.spec_from_file_location("_quorum_under_test", _qp)
    _q = _il.module_from_spec(_sp)
    _sp.loader.exec_module(_q)
    panel = list(_q.SOLDIERS) + list(_q.AUDITORS)
    assert len(panel) == 4, (
        "expected 4 panel models, quorum.py resolved %d: %s. If the panel legitimately changed "
        "size, the release notes must change with it." % (len(panel), panel))
    assert len(set(panel)) == 4, "the panel contains a duplicate: %s" % panel
    assert list(_rn().MODELS) == panel, (
        "the release notes are written by a different set of models than the staging panel: "
        "%s vs %s. One list, or they drift." % (list(_rn().MODELS), panel))


def test_ship_py_sends_them_on_every_release():
    """A rule that lives only in CLAUDE.md is a rule that stops happening."""
    s = _read(SHIP)
    assert "release_notes.py" in s, (
        "ship.py no longer sends the release notes. Every release must produce them.")
    # It must run AFTER the safe-point tag: notes that name a tag which does not exist are wrong,
    # and notes for a deploy that never verified are worse than none.
    # ANCHOR ON THE CALL SITE, NOT THE NAME. `s.index("tag_known_good()")` matches the DEFINITION
    # (`def tag_known_good():` contains that substring), which is always near the top of the file,
    # so the comparison was true no matter where the notes ran. A check that cannot fail is not a
    # check -- the same defect this file exists to prevent.
    assert s.index("_tag = tag_known_good()") < s.index("release_notes.py"), (
        "release notes are generated BEFORE the safe-point is tagged, so they would name a tag "
        "that does not exist yet")
    # And it must not be able to fail the ship.
    tail = s[s.index("release_notes.py"):s.index("release_notes.py") + 1400]
    assert "except Exception" in tail, (
        "the release-notes step is not wrapped: a rate-limited model or a mail outage would turn "
        "a verified release into a failed one")


def test_both_channels_are_used_and_they_are_independent():
    src = _read(REMOTE)
    assert "notify.telegram(" in src and "notify.email(" in src, (
        "the notes must go to BOTH the Gmail API gateway and Telegram")
    # Called separately on purpose: notify.both() would be fine, but the point is that one
    # channel failing must not silence the other, so they are dispatched independently.
    t = src.index("notify.telegram(")
    e = src.index("notify.email(")
    assert abs(t - e) < 400, "the two channels drifted apart in the code"
    # SMTP is BLOCKED outbound on this droplet. Anyone "fixing" the mail path to SMTP breaks it.
    assert "smtplib" not in src, (
        "SMTP is blocked outbound on this host — mail must go through the Gmail API in notify.py")


def test_the_notes_are_correct_even_when_every_model_fails():
    """The deterministic facts ARE the release notes; the models add prose on top.

    Same doctrine as the deck: enrichment failing must degrade the prose, never the facts.
    """
    rn = _rn()
    facts = {"commit": "abc1234", "tag": "good-20260809-1300", "message": "a real change",
             "staging": "GO", "tests": "56 passed",
             "commits": ["abc1234 a real change"], "files": ["M\tship.py"], "files_total": 1}
    body = rn.compose(facts, [{"model": m, "error": "HTTP 429"} for m in rn.MODELS])
    assert "0 of 4 models" in body, "the notes must say how many models actually answered"
    for must in ("abc1234", "good-20260809-1300", "a real change", "GO", "56 passed", "ship.py"):
        assert must in body, "a deterministic fact (%s) vanished when the models failed" % must


def test_it_is_a_building_block_not_a_second_command():
    """Operating principle 7: the operator runs ONE command, `python ship.py`."""
    src = _read(LOCAL)
    assert "BUILDING BLOCK" in src, (
        "release_notes.py must document that ship.py calls it and the operator does not")
    # The facts gatherer must be pure: it may read git, but it must not need the droplet to
    # produce them, or `--facts-only` could never be used to debug a delivery failure.
    tree = ast.parse(src)
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert {"gather", "send"} <= names, "gather() and send() must stay separable"

def test_notes_are_sent_on_a_FAILED_release_too():
    """The releases most worth reading were the ones that stayed silent.

    10 Aug 2026: the operator asked why he never got release notes. `ok = do_verify(...)` was False
    (the new shield was blocking /api/me), and BOTH the safe-point tag and the release notes sat
    behind the same `if ok and not DRY:`. So a release that went wrong produced no tag — correct —
    and no notification at all — the opposite of the standing rule, which exists precisely so that
    "a release nobody was told about is a release nobody can review".
    The tag stays gated on success. The notes do not.
    """
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    i = src.index("release_notes.py")
    guard = src.rindex("if ", 0, i)
    block = src[guard:i]
    assert "if ok and not DRY" not in block, (
        "the release notes are gated on a SUCCESSFUL deploy again — a failed release would be "
        "silent, which is the exact defect the operator reported")
    assert '"--result"' in src and '"GO" if ok else "FAIL"' in src, (
        "the notes must carry the deploy outcome")
    assert "VERIFY_FAILURES" in src, "the notes must carry WHICH checks failed, not just a boolean"
    # ...and the tag must still be earned.
    assert "tag_known_good() if ok else" in src, (
        "a failed deploy must never be tagged as the last known good state")


def test_the_failing_checks_are_captured_not_just_printed():
    """A reason printed to a terminal the operator has already closed is not a report."""
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    i = src.index("def do_verify(")
    j = src.index("\ndef ", i + 10)
    body = src[i:j]
    # LOOK AT A WINDOW, NOT ONE LINE. The first version flagged every bare `ok = False`, including
    # the bot-gate branch that records its reasons on the four lines above it — so it reported a
    # correct block as a defect while a genuinely unrecorded one (the stale-engine check) sat in
    # the same list. It still caught that real gap, which is why the window is small.
    lines = body.splitlines()
    stray = []
    for n, ln in enumerate(lines):
        if "ok = False" not in ln or "_vfail(" in ln:
            continue
        window = "\n".join(lines[max(0, n - 5):n + 1])
        if "VERIFY_FAILURES" not in window and "_vfail(" not in window:
            stray.append(ln.strip() + "   (line %d of do_verify)" % n)
    assert not stray, ("these verify failures are printed but never recorded, so the release "
                       "notes cannot quote them: %s" % stray[:3])


def test_the_outcome_reaches_the_models_and_the_message():
    """A model told only about the commits will write a cheerful note about a broken release."""
    app_rn = open(os.path.join(ROOT, "webapp", "backend", "app", "release_notes.py"),
                  encoding="utf-8").read()
    assert "Deploy result:" in app_rn, "the facts handed to the model must state the outcome"
    assert "FAILED CHECK:" in app_rn, "and name the checks that failed"
    assert "LEAD with that" in app_rn, "the prompt must tell the model not to gloss over a failure"


def test_the_console_names_the_model_that_did_not_answer():
    """Class 26: a diagnostic that does not NAME its subject sends the next hunt down four roads.

    11 Nov 2026: the ship ended `release_notes: 3/4 models answered`. The staging panel on the
    SAME run reported 4 of 4, so one model had failed on this call and only on this call — and
    the line gave the operator no way to know which, or why. The error text was already being
    recorded (compose() prints `[model] did not answer: ...` into the delivered notes), but the
    notes are read hours later, if at all; the console is read now. So the console gets it too.

    The test drives main(), not compose(), because main() is where the operator-facing line is
    produced and compose() was already correct.
    """
    import io
    import json as _json

    rn = _rn()
    facts = {"commit": "abc1234", "tag": "good-20261111-101918", "message": "m",
             "staging": "GO", "tests": "1 passed"}
    dead = rn.MODELS[-1]

    real_ask, real_stdin = rn._ask, sys.stdin
    rn._ask = lambda m, ft: ({"model": m, "error": "ReadTimeout: took too long"} if m == dead
                             else {"model": m, "headline": "h", "summary": [], "customer_value": [],
                                   "watch": [], "tokens_out": 1})
    sys.stdin = io.StringIO(_json.dumps(facts))
    try:
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = rn.main()
        out = buf.getvalue()
    finally:
        rn._ask, sys.stdin = real_ask, real_stdin

    assert rc == 0, "a silent model must never fail the ship"
    assert "3/4 models answered" in out, "the count must still be there (fixture proof)"
    assert dead in out.split("models answered", 1)[1], (
        "the console must NAME the model that went silent, after the count: %r" % out)
    assert "ReadTimeout" in out, "and say WHY, or the next step is still a guess"
    for alive in rn.MODELS[:-1]:
        assert alive not in out.split("models answered", 1)[1], (
            "only the silent model is named; listing the healthy ones re-creates the hunt")



# ------------------------------------------------------------------ SUPER KISS (6 Dec 2026)

def test_the_notes_have_exactly_three_buckets():
    """THE OPERATOR'S INSTRUCTION, verbatim: *"I want in super KISS format each time to understand
    both in release notes and here what we fixed, what features we introduced if any, what are our
    next steps if any. otherwise its all bla bla bla"*.

    The old contract was headline + summary + customer_value + watch: four keys, one of them free
    prose and one of them an invitation to pad ("monitor this"). Three buckets, fixed order."""
    src = _read(REMOTE)
    i = src.index("Return STRICT JSON")
    contract = src[i:i + 500]
    for k in ('"fixed"', '"new"', '"next"'):
        assert k in contract, "%s is not in the JSON contract: %s" % (k, contract[:300])
    assert '"customer_value"' not in contract and '"watch"' not in contract, (
        "the old four-key contract is back in the prompt")


def test_an_empty_bucket_says_none_instead_of_vanishing():
    """A heading that disappears when empty leaves the reader unable to tell "the model skipped
    it" from "there was nothing to say" - and those need opposite reactions."""
    rn = _rn()
    out = rn.compose({"tag": "t", "commit": "c", "result": "GO"},
                     [{"model": "m", "headline": "h", "fixed": ["one thing"], "new": [],
                       "next": []}])
    assert "FIXED one thing" in out, out
    assert "NEW   none" in out and "NEXT  none" in out, out


def test_the_three_buckets_are_rendered_in_the_fixed_order():
    rn = _rn()
    out = rn.compose({"tag": "t", "commit": "c", "result": "GO"},
                     [{"model": "m", "headline": "h", "fixed": ["f"], "new": ["n"],
                       "next": ["x"]}])
    assert out.index("FIXED") < out.index("NEW") < out.index("NEXT"), out


def test_a_model_answering_in_the_old_shape_is_still_readable():
    """RECALL. The four models are not redeployed with the prompt; one may answer in the previous
    shape for a release or two. Dropping its text would read as a silent model, which is a
    different finding with a different repair."""
    rn = _rn()
    got = rn._shape({"headline": "h", "summary": ["s1"], "customer_value": ["c1"],
                     "watch": ["w1"]}, "m", 0) if hasattr(rn, "_shape") else None
    if got is None:
        src = _read(REMOTE)
        assert 'j.get("fixed") or j.get("summary")' in src, (
            "an old-shape answer is dropped on the floor")
        assert 'j.get("new") or j.get("customer_value")' in src
        assert 'j.get("next") or j.get("watch")' in src
