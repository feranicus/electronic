"""test_finops_estate.py — "count all our projects that use DO serverless", and is the bill right.

THE OPERATOR, 6 Dec 2026: *"we definitely need mechanism to count all our projects that are using
the DO serverless, and for now I still do not have answer to any of my finops questions"* - and,
mid-build: *"every day ... end of day correlation between what we used and what DO is counting
... to be sure we are not being overcharged or there is no hack that is using our Serverless DO
LLM"*.

Three faults in what existed, each measured:

  1. THE PROJECT LIST WAS A LIST. `KEY_VARS` named three containers, and was measured the same
     hour to be missing projects that share the key. A list is wrong the moment a project is
     added, retired or forgotten; a RETIRED project whose container still holds the key and
     publishes a public chat endpoint is the case it can never see. The inventory is now derived
     from the droplet: every container docker knows about, running or not. The fixture below
     models that case as `retired-web`.
  2. THE PERIODS DID NOT MATCH. The reconciliation compared DigitalOcean's CALENDAR-MONTH charge
     with our ROLLING-30-DAY meter, so its "UNEXPLAINED" figure described when we started looking
     (class 31).
  3. ONE PROJECT'S METER AGAINST A SHARED KEY. It compared DO's AI charge with cybergod's meter
     alone while three other projects bill the same credential.

The droplet-side program is tested by RUNNING it, against a stub `docker` and a real temporary
events.log - the code path that runs on the droplet, not a re-statement of it (classes 20, 51).
"""
import importlib.util
import json
import os
import stat
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "doo_v1_" + "x" * 64            # a fake, shaped like the real one; never a real credential


@pytest.fixture(scope="module")
def cr():
    spec = importlib.util.spec_from_file_location("cost_report_finops",
                                                  os.path.join(ROOT, "cost_report.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------ one home for every input

def test_the_key_names_come_from_set_secret(cr):
    sys.path.insert(0, ROOT)
    import set_secret
    assert set(cr.inference_key_vars()) == set(set_secret.TWINS), (
        "the inventory reads different env names than set_secret writes")


def test_prices_come_from_model_watch(cr):
    p = cr._prices()
    assert p.get("kimi-k2.6") and p.get("openai-gpt-oss-120b"), "model_watch.PRICES not read"


# ------------------------------------------------------------------ the droplet-side program, RUN

def _stub_docker(tmp_path, inspect_rows):
    """A `docker` on PATH that answers `ps -aq` and `inspect` from a fixture - the platform,
    simulated rather than skipped (class 20)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    payload = tmp_path / "inspect.json"
    payload.write_bytes(json.dumps(inspect_rows).encode())
    script = bindir / "docker"
    script.write_bytes(textwrap.dedent('''\
        #!%s
        import sys
        a = sys.argv[1:]
        if a[:2] == ["ps", "-aq"]:
            print("\\n".join(%r))
        elif a[:1] == ["inspect"]:
            sys.stdout.write(open(%r).read())
        ''' % (sys.executable, [r["Id"] for r in inspect_rows], str(payload))).encode())
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(bindir)


def _run_inventory(cr, tmp_path, inspect_rows):
    env = dict(os.environ)
    env["PATH"] = _stub_docker(tmp_path, inspect_rows) + os.pathsep + env.get("PATH", "")
    r = subprocess.run([sys.executable, "-"], input=cr._inventory_script(days=30),
                       capture_output=True, text=True, env=env, timeout=60)
    return r, cr.parse_inventory(r.stdout + "\n" + r.stderr)


@pytest.fixture()
def estate(tmp_path, cr):
    """Four containers modelled on the real droplet, plus a shared events.log they mount."""
    if os.name == "nt":
        pytest.skip("the stub docker is a #! script; the droplet program itself is POSIX-only")
    logdir = tmp_path / "colt_events"
    logdir.mkdir()
    import time
    now = time.time()
    lines = [
        {"evt": "llm_call", "service": "jhw-web", "model": "deepseek-3.2", "ts": now - 3600,
         "cost_usd": 0.0123, "priced": True, "tokens_in": 900, "tokens_out": 300, "status": "stop"},
        {"evt": "chat", "service": "colt-cassandra", "bot": "cassandra", "result": "ok",
         "model": "deepseek-v4.1-flash-1017", "tokens": 1500, "ts": now - 7200},
        {"evt": "chat", "service": "retired-web", "ok": True, "model": "kimi-k2.6", "ts": now - 60},
        {"evt": "chat", "service": "retired-web", "ok": True, "model": "kimi-k2.6",
         "ts": now - 40 * 86400},                                   # OUTSIDE the window
        {"evt": "http", "service": "retired-web", "path": "/api/chat", "ts": now},   # not a model call
        # CLASS 13: a non-model line that SURVIVES the byte prefilter (it contains `"chat"`), so
        # the evt== check behind it is what must refuse it. The line above never reaches that
        # check, which is why deleting it was a MISSED mutation the first time.
        {"evt": "http", "service": "retired-web", "route": "chat", "ts": now},
        # 19 Dec 2026: jobhw.org's chain head, which its own rate table did not know. The tokens
        # are the API's; only the price is missing. And a stream: no usage block at all.
        {"evt": "llm_call", "service": "jhw-web", "model": "deepseek-v4.1-flash-1017",
         "ts": now - 600, "cost_usd": 3.1, "priced": False, "tokens_known": True,
         "tokens_in": 1000000, "tokens_out": 500000, "status": "200"},
        {"evt": "llm_call", "service": "jhw-web", "model": "mistral-3-14B", "ts": now - 500,
         "cost_usd": 0.0, "priced": True, "tokens_known": False, "tokens_in": 0,
         "tokens_out": 0, "status": "stream"},
    ]
    (logdir / "events.log").write_bytes(
        ("\n".join(json.dumps(x) for x in lines) + "\nnot json\n").encode())

    def ctr(cid, name, state, env, ports=None, project="colt-stack", mount=True):
        return {"Id": cid, "Name": "/" + name,
                "State": {"Status": state, "StartedAt": "2026-12-06T10:00:00Z"},
                "Config": {"Env": env, "Labels": {"com.docker.compose.project": project}},
                "NetworkSettings": {"Ports": ports or {}},
                "Mounts": [{"Source": str(logdir), "Destination": "/var/log/colt"}] if mount else []}

    rows = [
        ctr("a1", "colt-web", "running", ["OPENAI_API_KEY=" + KEY, "PATH=/usr/bin"],
            {"8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8090"}]}),
        ctr("a2", "jhw-web", "running", ["DO_INFERENCE_KEY=" + KEY], project="jhw"),
        ctr("a3", "retired-web", "running", ["OPENAI_API_KEY=" + KEY],
            {"8000/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8000"}]}, project="retired"),
        ctr("a4", "videodead-caddy-1", "running", ["CADDY=1"], mount=False),
    ]
    return _run_inventory(cr, tmp_path, rows)


def test_the_program_runs_and_reports_through_its_marker(estate):
    r, inv = estate
    assert "error" not in inv, (inv, r.stderr[-400:])
    assert len(inv["containers"]) == 4


def test_every_key_holder_is_found_and_the_others_are_not(estate):
    _r, inv = estate
    holders = {c["name"] for c in inv["containers"] if c["keys"]}
    assert holders == {"colt-web", "jhw-web", "retired-web"}, holders


def test_the_key_never_crosses_the_wire(estate, cr):
    """The repo is PUBLIC. Fingerprints only - asserted on the raw output, not on the parse."""
    r, inv = estate
    assert KEY not in r.stdout and KEY[7:30] not in r.stdout, "the secret was printed"
    import hashlib
    fp = hashlib.sha256(KEY.encode()).hexdigest()[:12]
    assert {fp} == {v for c in inv["containers"] for v in c["keys"].values()}


def test_a_container_reachable_without_the_proxy_is_flagged(estate, cr):
    _r, inv = estate
    by = {c["name"]: c for c in inv["containers"]}
    assert cr.reachable_without_proxy(by["retired-web"]["ports"]) is True
    assert cr.reachable_without_proxy(by["colt-web"]["ports"]) is False, (
        "127.0.0.1 is the proxy's door, not a public one")


def test_the_log_is_found_through_the_mounts_not_a_guessed_path(estate):
    _r, inv = estate
    assert len(inv["logs"]) == 1, inv["logs"]
    m = list(inv["logs"].values())[0]
    assert m["lines"] == 9 and m["matched"] == 5, m


def test_spend_is_split_by_service_and_the_window_is_honoured(estate):
    _r, inv = estate
    sp = inv["spend"]
    assert "retired-web|chat|kimi-k2.6" in sp and sp["retired-web|chat|kimi-k2.6"]["calls"] == 1, (
        "the 40-day-old call was counted - the window is not applied")
    assert sp["jhw-web|llm_call|deepseek-3.2"]["usd"] == pytest.approx(0.0123)
    assert "colt-cassandra/cassandra|chat|deepseek-v4.1-flash-1017" in sp
    assert not any("|http|" in k for k in sp), "an http line was counted as a model call"


def test_tokens_without_a_price_are_priced_from_the_tokens_not_left_blind(estate, cr):
    """THE DECEMBER 2026 GAP. jobhw.org wrote priced=false for its chain head, with the API's
    own token counts on every line. Those tokens are a measurement; counting the calls as blind
    turned them into a 1,200-token-per-call ceiling and the bill read UNEXPLAINED. A stream with
    no usage block is the only blind call, and it is NOT a $0 measured call either."""
    import time
    _r, inv = estate
    sp = inv["spend"]
    head = sp["jhw-web|llm_call|deepseek-v4.1-flash-1017"]
    assert not head["usd_rows"], "a priced=false cost (the caller's guess) was counted as measured"
    assert sum(head["day_tin"].values()) == 1000000 and sum(head["day_tout"].values()) == 500000
    stream = sp["jhw-web|llm_call|mistral-3-14B"]
    assert not stream["usd_rows"] and sum(stream["day_blind"].values()) == 1, \
        "a call with no usage block was counted as a measured $0 call"
    today = time.strftime("%Y-%m-01", time.gmtime())
    m = cr.measured_in_period({}, inv, today,
                              prices={"deepseek-v4.1-flash-1017": (0.30, 1.20),
                                      "mistral-3-14B": (0.20, 0.20), "kimi-k2.6": (0.95, 4.0),
                                      "deepseek-3.2": (0.50, 1.60)})
    assert m["estimated"] == pytest.approx(0.30 + 0.60), m
    v, gap = cr.reconcile(0.95, m)
    assert v == "MATCH", (v, gap, m)
    assert m["by_service"]["jhw-web"] == pytest.approx(0.0123 + 0.90), m["by_service"]


def test_a_snapshot_suffix_prices_like_its_product(cr):
    assert cr._rate({"typesafe-jev": (0.042, 0.0)}, "typesafe-jev-1.13.0") == (0.042, 0.0)
    assert cr._rate({"x": (1, 1)}, "y") is None


def test_a_droplet_that_never_answers_is_unknown_not_empty(cr):
    """Class 1: ssh's own error text must never be read as an empty estate."""
    inv = cr.parse_inventory("ssh: connect to host 64.225.108.200 port 22: Connection timed out")
    assert "error" in inv and "Connection timed out" in inv["error"]


# ------------------------------------------------------------------ pricing: say HOW, never invent

def test_a_row_carrying_its_own_cost_is_measured(cr):
    usd, how = cr.price_row("deepseek-3.2", {"usd_rows": 3, "usd": 0.5})
    assert (usd, how) == (0.5, "measured")


def test_a_row_with_tokens_is_estimated_from_prices(cr):
    usd, how = cr.price_row("kimi-k2.6", {"tin": 1_000_000, "tout": 0},
                            prices={"kimi-k2.6": (0.95, 4.00)})
    assert how == "estimated" and usd == pytest.approx(0.95)


def test_a_bare_call_count_is_a_labelled_ceiling(cr):
    usd, how = cr.price_row("kimi-k2.6", {"calls": 1000}, prices={"kimi-k2.6": (0.95, 4.00)})
    assert how.startswith("ceiling") and usd == pytest.approx(1000 * 1200 * 4.00 / 1e6)


def test_an_unknown_model_is_unpriced_never_guessed(cr):
    usd, how = cr.price_row("mystery-9000", {"calls": 5}, prices={})
    assert usd is None and "not in model_watch.PRICES" in how


# ------------------------------------------------------------------ the reconciliation

def _meter(*days):
    return {"per_day": [{"day": d, "usd": u} for d, u in days]}


def test_the_period_is_dos_calendar_month_not_a_rolling_window(cr):
    """CLASS 31. A November row must not be counted against December's invoice."""
    m = cr.measured_in_period(_meter(("2026-11-30", 9.0), ("2026-12-02", 0.25)),
                              {"spend": {}}, "2026-12-01", prices={})
    assert m["meter"] == pytest.approx(0.25), m


def test_every_project_is_counted_not_only_cybergod(cr):
    inv = {"spend": {"jhw-web|llm_call|deepseek-3.2": {
        "usd_rows": 1, "usd": 0.4, "day_usd": {"2026-12-03": 0.4}, "day_calls": {"2026-12-03": 1}}},
        "logs": {"/x/events.log": {}}}
    m = cr.measured_in_period(_meter(("2026-12-03", 0.1)), inv, "2026-12-01", prices={})
    assert m["events"] == pytest.approx(0.4) and m["meter"] == pytest.approx(0.1)


def test_unpriced_calls_raise_the_ceiling_not_the_measurement(cr):
    inv = {"spend": {"retired-web|chat|kimi-k2.6": {
        "usd_rows": 0, "day_calls": {"2026-12-05": 10}, "day_usd": {}}}}
    m = cr.measured_in_period({}, inv, "2026-12-01", prices={"kimi-k2.6": (0.95, 4.00)})
    assert m["events"] == 0 and m["unpriced_calls"] == 10
    assert m["ceiling"] == pytest.approx(10 * 1200 * 4.00 / 1e6)


@pytest.mark.parametrize("do_ai,meter,events,ceiling,want", [
    (None, 0, 0, 0, "UNKNOWN"),
    (1.00, 0.90, 0.05, 0, "MATCH"),
    (5.00, 0.50, 0.00, 6.0, "EXPLAINABLE"),
    (5.00, 0.50, 0.00, 0.10, "UNEXPLAINED"),
    (0.00, 0.00, 0.00, 0.0, "MATCH"),
    (29.58, 40.04, 0.00, 0.0, "AHEAD"),     # 19 Dec 2026: -$10.46 was printed as MATCH
])
def test_the_verdicts_and_only_those(cr, do_ai, meter, events, ceiling, want):
    v, _gap = cr.reconcile(do_ai, {"meter": meter, "events": events, "ceiling": ceiling})
    assert v == want


def test_the_alarm_can_fire(cr):
    """CLASS 3: a reconciliation that cannot say UNEXPLAINED is decoration. Ten dollars against
    a cent of measured spend and no unmetered ceiling must alarm."""
    v, gap = cr.reconcile(10.0, {"meter": 0.01, "events": 0.0, "ceiling": 0.0})
    assert v == "UNEXPLAINED" and gap == pytest.approx(9.99)


def test_the_verdict_is_the_first_line_at_column_zero(cr, capsys):
    """CLASS 6. The one line he reads must be findable without reading the rest."""
    cr.render_reconciliation({"by_product": [("Serverless Inference", 10.0)]}, _meter(), {},
                             today=__import__("datetime").date(2026, 12, 6))
    lines = [l for l in capsys.readouterr().out.splitlines() if l.strip() and set(l) != {"="}]
    assert lines[0] == "VERDICT: UNEXPLAINED", lines[:3]


def test_reconcile_exit_codes_are_what_a_schedule_alarms_on(cr, monkeypatch):
    monkeypatch.setattr(cr, "_do_token", lambda *a, **k: ("t", "test"))
    monkeypatch.setattr(cr, "meter_report", lambda: _meter())
    monkeypatch.setattr(cr, "estate_inventory", lambda *a, **k: {"spend": {}, "logs": {}})
    monkeypatch.setattr(cr, "do_billing", lambda t: {"by_product": [("Serverless Inference", 10.0)]})
    assert cr.reconcile_main() == 3
    monkeypatch.setattr(cr, "do_billing", lambda t: {"by_product": [("Droplets", 30.0)]})
    assert cr.reconcile_main() == 0
    monkeypatch.setattr(cr, "_do_token", lambda *a, **k: ("", "not found"))
    assert cr.reconcile_main() == 2, "no token must be UNKNOWN (exit 2), never a pass"


def test_main_reads_the_estate_once_and_feeds_both_consumers(cr):
    """Class 56: one snapshot, two readers."""
    src = open(os.path.join(ROOT, "cost_report.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    body = code[code.index("def main():"):]
    assert body.count("estate_inventory()") == 1, "main() reads the droplet more than once"
    assert 'render_mechanisms(spend["meter"], estate=spend.get("estate"))' in body
    assert 'render_reconciliation(spend["do"], spend["meter"], spend.get("estate") or {})' in body


# ------------------------------------------------------------------ wiring: ship.py and the schedule

def _ship():
    sys.path.insert(0, ROOT)
    spec = importlib.util.spec_from_file_location("ship_finops", os.path.join(ROOT, "ship.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R(object):
    def __init__(self, out, rc):
        self.stdout, self.stderr, self.returncode = out, "", rc


def test_ship_uploads_the_token_when_the_schedule_lacks_it(monkeypatch):
    ship = _ship()
    import cost_report, ci_key
    pushed = []
    monkeypatch.setattr(cost_report, "_do_token", lambda **k: ("dop_v1_fake", "local .do.env"))
    monkeypatch.setattr(ci_key, "secret_names", lambda *a, **k: {"DROPLET_SSH_KEY"})
    monkeypatch.setattr(ci_key, "push_value", lambda n, v, **k: (pushed.append((n, v)) or (True, "ok")))
    ship.finops_verdict_line(run_reconcile=False)
    assert pushed == [("DO_API_TOKEN", "dop_v1_fake")], pushed


def test_ship_does_not_reupload_a_secret_that_is_already_there(monkeypatch):
    ship = _ship()
    import cost_report, ci_key
    monkeypatch.setattr(cost_report, "_do_token", lambda **k: ("dop_v1_fake", "x"))
    monkeypatch.setattr(ci_key, "secret_names", lambda *a, **k: {"DO_API_TOKEN"})
    monkeypatch.setattr(ci_key, "push_value", lambda *a, **k: pytest.fail("re-uploaded"))
    ship.finops_verdict_line(run_reconcile=False)


@pytest.mark.parametrize("out,rc,want", [
    ("noise\nVERDICT: UNEXPLAINED\n  gap (DO minus measured)     : $9.99\n", 3, "UNEXPLAINED"),
    ("VERDICT: MATCH\n", 0, "MATCH"),
    ("ssh: Connection timed out\n", 2, "UNKNOWN"),
])
def test_ship_reads_the_verdict_and_never_fails_the_release(monkeypatch, capsys, out, rc, want):
    ship = _ship()
    import cost_report, ci_key
    monkeypatch.setattr(cost_report, "_do_token", lambda **k: ("", "none"))
    monkeypatch.setattr(ci_key, "secret_names", lambda *a, **k: None)
    got = ship.finops_verdict_line(run_reconcile=True, runner=lambda *a, **k: _R(out, rc))
    assert got == want
    assert "finops: the bill check says %s" % want in capsys.readouterr().out


def test_a_crashing_reconcile_is_unknown_not_an_exception(monkeypatch):
    ship = _ship()
    import cost_report, ci_key
    monkeypatch.setattr(cost_report, "_do_token", lambda **k: ("", "none"))
    monkeypatch.setattr(ci_key, "secret_names", lambda *a, **k: None)

    def boom(*a, **k):
        raise OSError("no python")
    assert ship.finops_verdict_line(run_reconcile=True, runner=boom) == "UNKNOWN"


def test_ship_main_calls_it(monkeypatch):
    """Class 9: a correct helper nobody calls is not a mechanism."""
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    body = code[code.index("def main("):]
    assert "finops_verdict_line(" in body


def test_the_daily_workflow_runs_the_same_code_and_fails_loudly():
    wf = open(os.path.join(ROOT, ".github", "workflows", "finops-daily.yml"), encoding="utf-8").read()
    code = "\n".join(l for l in wf.split("\n") if not l.lstrip().startswith("#"))
    assert "schedule:" in code and "cron:" in code, "it is not scheduled"
    assert "python cost_report.py --reconcile" in code, "it does not run the operator's own code"
    assert "set -o pipefail" in code, "success would be judged through a pipe (class 42)"
    assert "secrets.DO_API_TOKEN" in code and "secrets.DROPLET_SSH_KEY" in code
    assert "|| true" not in code and "continue-on-error" not in code, (
        "a failing verdict is swallowed - the alarm could never reach anyone")


# --- the whole bill, not just the AI line (7 Dec 2026) -----------------------------------------
# November's real invoice, as DigitalOcean itemised it. AI was 3% of it; a report that shows only
# the AI line hides where the money actually goes.
_NOV = [("Droplets", 56.00), ("Droplet Snapshots", 12.74), ("Spaces", 5.00),
        ("GenAI Serverless Inference", 2.34)]


def test_the_bill_shows_every_product_and_the_ai_share(cr, capsys):
    rows = cr.render_bill({"previous_invoices": [{"period": "2026-11", "by_product": _NOV}]})
    out = capsys.readouterr().out
    assert rows == [("2026-11", 76.08, 2.34)] or (
        rows[0][0] == "2026-11" and abs(rows[0][1] - 76.08) < 1e-6 and abs(rows[0][2] - 2.34) < 1e-6)
    for name, _a in _NOV:
        assert name in out, "a product vanished from the bill: %s" % name
    assert "(3%)" in out


def test_an_unreadable_bill_is_unknown_never_empty_success(cr, capsys):
    assert cr.render_bill(None) == []
    assert "UNKNOWN" in capsys.readouterr().out
    assert cr.render_bill({"invoice_error": "HTTP 403"}) == []
    assert "HTTP 403" in capsys.readouterr().out


def test_the_daily_check_prints_the_whole_bill(cr):
    import inspect
    src = inspect.getsource(cr.reconcile_main)
    assert "render_bill(do)" in src and src.index("render_bill(do)") < src.index("render_reconciliation(")


def test_the_bill_names_which_key_spent_the_ai(cr, capsys):
    """The November invoice named three keys and only one is on our droplet (7 Dec 2026)."""
    cr.render_bill({"previous_invoices": [{"period": "2026-11", "by_product": _NOV,
                    "ai_items": [("Keycybergod", "Kimi K2.6 Output tokens", 0.19)]}]})
    out = capsys.readouterr().out
    assert "Keycybergod" in out and "0.1900" in out
    assert "lag" in out, "the preview-lags-the-balance warning must reach the operator"
