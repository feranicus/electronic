"""30 Dec 2026: a bank's first result had one finding, because finding names used up all the time and Shodan was never asked.
And the person did not see the deep pass that was running, because the tab was older than the release."""
import importlib
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (S, os.path.join(ROOT, "webapp", "backend")):
    sys.path.insert(0, p)
import shodan_recon as R  # noqa: E402


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture()
def B(monkeypatch):
    monkeypatch.setattr(R, "_CUTS", {})
    c = Clock()
    b = R.ReconBudget(180, clock=c).start()
    return b, c


def test_names_stop_at_their_share_and_shodan_gets_the_rest(B):
    b, c = B
    ident = {}
    c.t = 82.0
    assert b.check(ident, "identity discovery", "naming-convention candidates", 0, 220)
    assert not b.check(ident, "identity discovery", "CT name resolutions", 0, 684)      # these are always tried
    c.t = 97.0
    assert b.check(ident, "identity discovery", "CT name resolutions", 0, 684)
    assert not b.check(ident, "Shodan queries", "queries", 0, 13) and "recon_truncated" not in ident
    assert {v["found"] for v in R._CUTS.values()} == {220, 684}                         # written down, not hidden
    c.t = 181.0
    assert b.check(ident, "Shodan queries", "queries", 9, 13) and ident["recon_truncated"]["phase"] == "Shodan queries"


def test_a_name_that_does_not_answer_holds_up_nobody_else(monkeypatch):
    names, left, all_fast = ["slow%d" % i for i in range(3)] + ["n%d" % i for i in range(60)], [60], threading.Event()
    lock = threading.Lock()

    def ask(n):
        if n.startswith("slow"):
            return ["192.0.2.1"] if all_fast.wait(8) else []         # answers only after every other name is done
        with lock:
            left[0] -= 1
            if not left[0]:
                all_fast.set()
        return ["192.0.2.2"]
    monkeypatch.setattr(R, "_resolve", ask)
    monkeypatch.setattr(R, "DNS_WORKERS", 4)
    assert len(R._resolve_many(names)) == 63


def test_the_slow_certificate_list_does_not_hold_up_the_other(monkeypatch):
    never = threading.Event()
    monkeypatch.setattr(R, "_CUTS", {})
    monkeypatch.setattr(R, "CRTSH_WAIT_S", 0.05)
    monkeypatch.setattr(R, "_crtsh_get", lambda u: never.wait(5) and [])
    monkeypatch.setattr(R, "_certspotter_domains", lambda d: {"vpn.acme.example"})
    try:
        assert R._crtsh_domains("acme.example") == ["vpn.acme.example"] and R._CUTS
    finally:
        never.set()


def test_no_service_seen_is_no_grade():
    from report5 import build
    q = build.build({"target": {}, "crypto_services": []})
    assert q["score"] is None and q["grade"] is None


def test_the_long_run_shows_its_log(tmp_path):
    pytest.importorskip("fastapi")
    from app.deep import runner
    assert runner.tail(tmp_path) == []
    (tmp_path / "deep").mkdir()
    (tmp_path / "deep" / "run.log").write_text("first\n" + "".join('line %d\n{"evt": "x"}\n' % i for i in range(100)))
    got = runner.tail(tmp_path)
    assert len(got) == 40 and got[-1] == "line 99" and not [x for x in got if "evt" in x]


def test_the_page_is_never_an_old_one(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from app import main
    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr(main, "_DIST", tmp_path)
    import inspect
    fn = [r.endpoint for r in main.app.routes if getattr(r, "path", "") == "/{full_path:path}"][-1]
    args = {"full_path": "app"}
    if "request" in inspect.signature(fn).parameters:
        args["request"] = None
    r = fn(**args)
    if inspect.isawaitable(r):
        import asyncio
        r = asyncio.run(r)
    assert r.headers["cache-control"] == "no-cache"
