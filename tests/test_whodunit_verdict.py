"""test_whodunit_verdict.py — a probe is not a payment.

THE RUN THAT ASKED FOR THIS (6 Dec 2026). The operator's DigitalOcean inference balance was
auto-reloading $5 roughly every three days after a month of silence, and he ran
`python cost_report.py --whodunit` to find out who was spending it. It answered:

    VERDICT: THE PROXY IS THE PATH
      the addresses above spent on the shared key through jobhuntwow's proxy.
      ... rotate it to cut off the ones that should not.

The evidence under that verdict was TWELVE requests, on ONE day, from two addresses, and **every
one of them a GET**:

    2026-12-03 21:08 UTC  35.254.236.66   200  /v1/chat/completions
    2026-12-03 21:08 UTC  35.254.236.66   301  /api/v1/chat/completions
    2026-12-03 13:26 UTC  136.111.104.75  404  /v1/chat/completions      ...

An inference call is a POST carrying a JSON body. A GET on that path returns a route, not a
completion, and twelve of them cannot be $5. The report also searched for the two model ids from
the September abuse and found **zero** lines naming either, in any stream.

So the verdict named an attacker who did not exist, over traffic that is a scanner walking a
known-valuable URL, and recommended rotating a token that had never been used. The cause was one
line:

    elif out["proxy_hits"] > 0:
        out["verdict"] = "THE PROXY IS THE PATH"

A check that cannot tell a probe from a payment is not a check (class 3), and a verdict that names
the wrong subject sends the next investigation down the wrong road (class 26). This one was about
to send a letter to the vendor.

The HTTP method was in the log line the whole time and was discarded while parsing it.
"""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cr():
    spec = importlib.util.spec_from_file_location("cost_report_under_test",
                                                  os.path.join(ROOT, "cost_report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# The operator's REAL twelve hits, transcribed from his 6 Dec run.
HIS_RUN = ([{"ts": 1, "day": "2026-12-03", "ip": "136.111.104.75", "status": "404",
             "method": "GET", "path": "/v1/chat/completions"}] * 3 +
           [{"ts": 2, "day": "2026-12-03", "ip": "35.254.236.66", "status": s,
             "method": "GET", "path": "/v1/chat/completions"}
            for s in ("404", "200", "301", "301", "200", "404", "404", "200", "301")])


def _run(mod, rows, jhw_visible=True):
    """Drive whodunit() with a stubbed correlator — no droplet, no network (class 18)."""
    def stub(host, days=10):
        return {"loki": "ok",
                "series": [{"title": "CAN WE SEE jobhuntwow AT ALL",
                            "rows": [{"name": "a", "total": 104599 if jhw_visible else 0}]}],
                "samples": [], "hourly": [],
                "file": {"jhw_lines": 861474 if jhw_visible else 0, "proxy": rows,
                         "per_ip": {"x": len(rows)}, "per_day": {}, "mount": "/v",
                         "env": ["EVENTS_LOG=/x"], "file": "/x"}}
    mod.loki_correlate = stub
    return mod.whodunit("droplet", days=10)


def test_the_operators_twelve_get_probes_do_not_accuse_anyone():
    """THE INCIDENT, VERBATIM. This exact evidence produced 'THE PROXY IS THE PATH'."""
    w = _run(_cr(), HIS_RUN)
    assert w["proxy_hits"] == 12, w["proxy_hits"]
    assert w["billable_hits"] == 0, "a GET was counted as billable"
    assert "NOT THE PATH" in w["verdict"], (
        "twelve GET probes still accuse the proxy: %r" % w["verdict"])
    assert "rotate" not in w["action"].lower() or "would change nothing" in w["action"].lower(), (
        "it still tells the operator to rotate a token nothing used: " + w["action"])


def test_a_real_post_that_was_answered_still_accuses_the_proxy():
    """THE RECALL HALF. The September abuse was POSTs answered 200, and this must still catch it —
    a fix that only ever says 'innocent' is worse than the bug it replaced (class 3)."""
    rows = HIS_RUN + [{"ts": 3, "day": "2026-12-03", "ip": "35.254.236.66", "status": "200",
                       "method": "POST", "path": "/v1/chat/completions"}]
    w = _run(_cr(), rows)
    assert w["billable_hits"] == 1
    assert w["verdict"] == "THE PROXY IS THE PATH", w["verdict"]
    # The comparison, not a bare verdict (class 5): "1 of the 13". Thirteen, because the billable
    # POST is added to the twelve probes — the first version of this assertion looked for "12" and
    # failed on correct output, which is the same mistake in miniature as the bug under test:
    # asserting a number I expected instead of the one the code actually compared.
    assert "1 of the 13" in w["action"], (
        "the action does not print the comparison it made: " + w["action"])


def test_a_refused_post_is_not_spend():
    """A POST the allowlist or auth REFUSED cost nothing. Only a 2xx returned tokens."""
    rows = HIS_RUN + [{"ts": 3, "day": "d", "ip": "1.2.3.4", "status": "401",
                       "method": "POST", "path": "/v1/chat/completions"}]
    w = _run(_cr(), rows)
    assert w["billable_hits"] == 0, "a 401 was counted as money"
    assert "NOT THE PATH" in w["verdict"]


def test_hits_without_a_method_are_unknown_never_innocent():
    """CLASS 1. With no method we have not learned the hits were harmless, we have learned
    nothing — and the dangerous direction here is a false clean bill."""
    rows = [{"ts": 1, "day": "d", "ip": "a", "status": "200", "method": "?",
             "path": "/v1/chat/completions"}] * 5
    w = _run(_cr(), rows)
    assert w["method_known"] is False
    assert "CANNOT DECIDE" in w["verdict"], w["verdict"]
    assert "UNMEASURED" in w["action"], "it does not say the shape was never measured"
    assert "not read this as innocence" in w["action"].lower()


def test_zero_hits_with_a_visible_project_still_points_at_the_raw_key():
    """UNCHANGED BEHAVIOUR. The branch that matters when nothing touched the proxy at all."""
    w = _run(_cr(), [])
    assert "NOT THE PROXY" in w["verdict"] and "ROTATE" in w["verdict"], w["verdict"]


def test_an_invisible_project_is_blind_not_innocent():
    """UNCHANGED BEHAVIOUR, and the oldest lesson in this file."""
    w = _run(_cr(), [], jhw_visible=False)
    assert "BLIND" in w["verdict"], w["verdict"]


def test_the_method_is_parsed_out_of_the_log_line_at_all():
    """BEHAVIOUR AND WIRING (class 9). The verdict can only be right if the parser kept the method;
    it was in the line all along and was being dropped on the floor."""
    src = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    i = code.index('fe["proxy"].append(')
    assert '"method"' in code[i:i + 320], (
        "the proxy row is built without the HTTP method, so every verdict below it is guessing")


def test_the_docstring_records_the_corrected_doctrine():
    """CLASS 17. A doc that still describes the old rule teaches the old rule."""
    mod = _cr()
    doc = mod.whodunit.__doc__ or ""
    assert "POST" in doc and "GET" in doc, "the fork no longer explains what makes a hit billable"
    assert "2026-12-06" in doc, "the correction is undated, so nobody can find the run behind it"


@pytest.mark.parametrize("status,method,billable", [
    ("200", "POST", True), ("201", "POST", True), ("299", "POST", True),
    ("200", "GET", False), ("301", "POST", False), ("404", "POST", False),
    ("500", "POST", False), ("401", "POST", False), ("403", "POST", False),
])
def test_only_a_post_answered_2xx_counts_as_money(status, method, billable):
    """The boundary, enumerated — so 'billable' cannot quietly drift to mean 'reached us'."""
    rows = [{"ts": 1, "day": "d", "ip": "a", "status": status, "method": method,
             "path": "/v1/chat/completions"}]
    w = _run(_cr(), rows)
    assert (w["billable_hits"] == 1) is billable, (
        "%s %s -> billable_hits=%d" % (method, status, w["billable_hits"]))
