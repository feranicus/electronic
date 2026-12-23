"""The fleet page must distinguish BLIND from QUIET, and the endpoint must be admin-only.

WHY THIS EXISTS. The operator asked why he receives nothing on Telegram from jev.best, jobhuntwow or
polara. Three facts, measured not assumed:
  * `perseus_client.py` was copied into jobhuntwow and jev.best and imported by NOTHING;
  * even wired, that client is enforcement-only -- no telemetry, no alerting;
  * every alert he gets comes from colt-web's notify.py, which those projects do not run.
So nothing was broken. Nothing was built. This module makes that state visible, and the test that
matters most is the one asserting SILENT is never rendered as healthy.
"""
import asyncio
import json
import os
import re
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
sys.path.insert(0, ROOT)

from app import fleet  # noqa: E402


# STAND-IN for an own-log project. klimaanlage-preise.de (polara-web) was the real one until it was
# removed from PROJECTS on 6 Dec 2026 (retired 19 Nov). s4biz.io is the only live own-log project
# left; these tests need a SECOND one so a property about the category is not a property of one
# row, so a throwaway is added per test and the committed list stays honest.
_OWNLOG = {"key": "ownlog-web", "name": "ownlog.example", "service": "ownlog-web",
           "own_log": "ownlog_events"}


@pytest.fixture(autouse=True)
def _ownlog_project(monkeypatch):
    monkeypatch.setattr(fleet, "PROJECTS", list(fleet.PROJECTS) + [dict(_OWNLOG)])




# jev.best WAS the real instance of "a project on the SHARED log whose lines nothing carries" - the
# case that must read BLIND, never zero. It was retired and removed from PROJECTS on 6 Dec 2026.
# The category still matters, so a THROWAWAY project stands in for it (class 8: the negative
# control goes on a throwaway, where proving it is free and no real project is implicated).
_PROBE_PROJECT = {"key": "probe-web", "name": "probe.example", "service": "probe-web"}


def _with_probe(monkeypatch, mod):
    rows = list(mod.PROJECTS)
    probe = (_PROBE_PROJECT if rows and isinstance(rows[0], dict)
             else (_PROBE_PROJECT["service"], _PROBE_PROJECT["name"]))
    monkeypatch.setattr(mod, "PROJECTS", rows + [probe])


def _events(tmp, rows):
    p = os.path.join(tmp, "events.log")
    with open(p, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return p


def _setup(monkeypatch, tmp_path, rows, beats):
    ev = _events(str(tmp_path), rows)
    bd = os.path.join(str(tmp_path), "beats")
    os.makedirs(bd, exist_ok=True)
    for svc, doc in (beats or {}).items():
        with open(os.path.join(bd, "%s.json" % svc), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    monkeypatch.setattr(fleet, "EVENTS", ev)
    monkeypatch.setattr(fleet, "BEAT_DIR", bd)
    monkeypatch.setattr(fleet, "BLOCKLIST", os.path.join(str(tmp_path), "nope.json"))
    # The Loki beat cache is MODULE state and survives a test, so one case's stubbed heartbeat would
    # silently satisfy the next case's assertion. That is the cross-test pollution this repo has
    # already paid for once (the colt_auth reload in test_auth); clear it for every setup.
    fleet._LOKI_CACHE["ts"] = 0.0
    fleet._LOKI_CACHE["beats"] = {}
    fleet._LOKI_EVENTS.update(ts=0.0, rows=[], ok=False, partial=False, busy=False)
    monkeypatch.delenv("LOKI_URL", raising=False)


def _load_client(monkeypatch, **env):
    """Import perseus/client.py FRESH under a given environment.

    The paths it derives are read at import time, so a reload is the only honest way to test them.
    """
    import importlib.util
    for k, v in env.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location(
        "_perseus_client_probe", os.path.join(ROOT, "perseus", "client.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_beat_dir_follows_the_event_log_it_was_given(monkeypatch):
    """THE jev.best DEFECT. BEAT_DIR was hardcoded to /var/log/colt/perseus_beats, but jev-api mounts
    the shared colt_events volume at /coltevents. os.makedirs() then SUCCEEDED into the container's
    own ephemeral overlay, so the beat was written where nothing reads it and no error was ever
    raised -- the Fleet page reported UNGUARDED for a sidecar that was running correctly."""
    c = _load_client(monkeypatch, EVENTS_LOG="/coltevents/events.log", PERSEUS_BEATS=None)
    assert c.BEAT_DIR == os.path.join("/coltevents", "perseus_beats"), (
        "the beat must land beside the event log on the SAME mounted volume; got %r" % c.BEAT_DIR)
    assert "/var/log/colt" not in c.BEAT_DIR.replace("\\", "/"), (
        "a hardcoded /var/log/colt beat path is exactly the jev.best defect")


def test_the_shared_volume_projects_do_not_regress(monkeypatch):
    """cybergod and jobhuntwow mount colt_events at /var/log/colt. The derivation must leave them
    byte-identical, or fixing jev.best would have broken the two that already worked."""
    c = _load_client(monkeypatch, EVENTS_LOG="/var/log/colt/events.log", PERSEUS_BEATS=None)
    assert c.BEAT_DIR == os.path.join("/var/log/colt", "perseus_beats")


def test_an_explicit_beats_override_still_wins(monkeypatch):
    c = _load_client(monkeypatch, EVENTS_LOG="/coltevents/events.log",
                     PERSEUS_BEATS="/somewhere/else")
    assert c.BEAT_DIR == "/somewhere/else"


def test_the_beat_is_printed_so_an_own_volume_project_is_still_observable(monkeypatch, capsys):
    """klima beats onto polara_events and s4biz onto s4biz_events; colt-web mounts neither and must
    not. Their beat can therefore never reach the Fleet page's directory read -- but stdout is
    scraped by the docker log driver on this box, so it stays observable in Loki."""
    c = _load_client(monkeypatch, EVENTS_LOG="/var/log/colt/events.log", SERVICE="klima-web",
                     PERSEUS_BEATS=str(tmpdir_unwritable()))
    c._CACHE["beat"] = 0
    c._beat(7)
    printed = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()
               if ln.strip().startswith("{") and '"perseus_beat"' in ln]
    assert printed, "the heartbeat must reach stdout even when the directory write fails"
    assert printed[0]["service"] == "klima-web" and printed[0]["cycle"] == 7


def tmpdir_unwritable():
    """A directory whose PARENT IS A FILE cannot be created on ANY operating system, so this
    reproduces 'the beat directory is unreachable' identically on Windows and Linux."""
    import tempfile
    fd, p = tempfile.mkstemp()
    os.close(fd)
    return os.path.join(p, "beats")


def test_an_own_log_project_is_never_called_not_installed(monkeypatch, tmp_path):
    """ABSENCE OF EVIDENCE IS NEVER A FINDING, in the sidecar column too. klima and s4biz both carry
    perseus_client AND call add_middleware (measured 2026-09-09), and both rendered as
    'not installed' purely because their beat lands on a volume this container does not mount."""
    _setup(monkeypatch, tmp_path, [], {})
    own = [p for p in fleet.PROJECTS if p.get("own_log")]
    assert own, "the fixture is meaningless if no project writes to its own volume"
    rows = {r["service"]: r for r in fleet.status()["projects"]}
    for proj in own:
        r = rows[proj["service"]]
        assert r["state"] == "elsewhere"
        assert r["sidecar"] != "not installed", (
            "%s: claiming 'not installed' for a beat we structurally cannot see reports OUR "
            "blindness as a fact about THEM" % proj["service"])
        assert r["sidecar"] == "unverifiable"


class _Resp:
    def __init__(self, body):
        self._b = body.encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _loki_body(service, ts, cycle=4):
    line = json.dumps({"evt": "perseus_beat", "service": service, "ts": int(ts), "cycle": cycle})
    return json.dumps({"data": {"result": [{"values": [["1", line]]}]}})


def _arm_loki(monkeypatch, handler):
    """Point fleet at a Loki and reset the per-minute cache, which would otherwise mask the call."""
    import urllib.request
    monkeypatch.setenv("LOKI_URL", "http://videodead-loki-1:3100/loki/api/v1/push")
    fleet._LOKI_CACHE["ts"] = 0.0
    fleet._LOKI_CACHE["beats"] = {}
    fleet._LOKI_EVENTS.update(ts=0.0, rows=[], ok=False, partial=False, busy=False)
    monkeypatch.setattr(urllib.request, "urlopen", handler)


def _enable_traffic(monkeypatch):
    """Opt IN to the Loki traffic lookup for the tests that are about it.

    It ships OFF (see test_the_loki_traffic_lookup_is_OFF_until_it_has_been_seen_working): it broke
    the Admin page twice and has never been observed working. The code and these tests stay, so the
    feature can be turned on per box and verified from its own telemetry rather than rewritten from
    scratch later. Enabling it explicitly here also keeps the default honest -- a test that quietly
    flipped it would leave nothing asserting the shipped value."""
    monkeypatch.setattr(fleet, "LOKI_EVENTS_ON", True)


def _rows_after_refresh():
    """status() READS the traffic cache and never fills it -- that is what stopped the Admin page
    hanging, and it is asserted separately in test_the_page_never_waits_on_loki.

    So a test about the NUMBERS must prime the cache the way the background refresh does, and prime
    it SYNCHRONOUSLY. Waiting on the daemon thread instead would make every count assertion a race,
    which is the failure mode that teaches an operator to re-run a suite rather than read it."""
    fleet._loki_events(block=True)
    return {x["service"]: x for x in fleet.status()["projects"]}


def test_an_own_log_project_is_proven_by_its_stdout_beat(monkeypatch, tmp_path):
    """klima's beat FILE lands on a volume this container does not mount, but perseus_client also
    prints the beat and promtail ships stdout to the shared Loki. That is the only way this page can
    ever say more than 'we cannot see it' without coupling cybergod's deploy to a sibling."""
    _setup(monkeypatch, tmp_path, [], {})
    _arm_loki(monkeypatch, lambda url, timeout=0: _Resp(_loki_body("ownlog-web", time.time())))
    rows = _rows_after_refresh()
    r = rows["ownlog-web"]
    assert r["sidecar"] == "active", "a heartbeat seen on stdout proves the sidecar is running"
    assert r["state"] == "elsewhere", "traffic counts are still unreachable; only the beat is proven"
    assert "stdout" in r["why"]


def test_a_dead_loki_degrades_to_unverifiable_and_never_raises(monkeypatch, tmp_path):
    """A status page must not break, or get WORSE, because an optional lookup failed. Absence of
    evidence is not evidence, so the honest badge is the one we had before Loki was consulted."""
    def boom(url, timeout=0):
        raise OSError("connection refused")
    _setup(monkeypatch, tmp_path, [], {})
    _arm_loki(monkeypatch, boom)
    rows = _rows_after_refresh()
    assert rows["ownlog-web"]["sidecar"] == "unverifiable"
    assert rows["s4biz-web"]["sidecar"] == "unverifiable"


def test_the_beat_file_outranks_loki_and_loki_is_not_consulted_for_it(monkeypatch, tmp_path):
    """colt-web writes its own beat file and reads it back, so the file cannot lie about itself.
    Loki answers only the question the file physically cannot."""
    called = []

    def watch(url, timeout=0):
        called.append(url)
        return _Resp(_loki_body("colt-web", 0, cycle=99))     # a stale, wrong answer

    _setup(monkeypatch, tmp_path, [], {"colt-web": {"service": "colt-web", "ts": int(time.time()),
                                                    "cycle": 7}})
    _arm_loki(monkeypatch, watch)
    rows = _rows_after_refresh()
    # Loki MUST actually have been asked, or the precedence assertion below is vacuous: a file beat
    # trivially "wins" a race nobody else entered. (The query is fleet-wide, so it is asked on
    # behalf of klima and s4biz and happens to carry a colt-web line too.)
    assert called, "Loki was never consulted, so this test proves nothing about precedence"
    assert rows["colt-web"]["sidecar_cycle"] == 7, "the file's own beat must win over Loki's line"
    assert rows["colt-web"]["sidecar"] == "active"


def test_the_query_url_is_derived_from_the_push_endpoint(monkeypatch):
    monkeypatch.setenv("LOKI_URL", "http://videodead-loki-1:3100/loki/api/v1/push")
    assert fleet._loki_query_url() == "http://videodead-loki-1:3100/loki/api/v1/query_range"
    monkeypatch.delenv("LOKI_URL", raising=False)
    assert fleet._loki_query_url() == "", "no LOKI_URL must mean no lookup, not a guessed host"


# ------------------------------------------------- the ZEROS, and the alerting behind them (09-10)
# klima and s4biz rendered `0 requests · 0 attack-shaped · 0 visitors · 0 alerts` while plainly
# serving traffic, because every count came from a FILE this container does not mount. The same
# read feeds watch(), so neither project could page the operator about a scanner. Their promtails
# already push to the SAME Loki, so the lines were there the whole time.

def _http_line(service, ip, path, ts=None):
    return json.dumps({"evt": "http", "service": service, "ip": ip, "path": path,
                       "ts": int(ts or time.time())})


def _loki_lines(lines):
    return json.dumps({"data": {"result": [{"values": [["1", ln] for ln in lines]}]}})


def _loki_router(traffic):
    """One stub Loki: the heartbeat query gets a beat, a service query gets that service's lines."""
    def h(url, timeout=0):
        if "perseus_beat" in url:
            return _Resp(_loki_body("ownlog-web", time.time()))
        for svc, lines in traffic.items():
            if svc in url:
                return _Resp(_loki_lines(lines))
        return _Resp(_loki_lines([]))
    return h


def test_an_own_log_project_gets_REAL_counts_from_loki_not_zeros(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, [], {})
    _enable_traffic(monkeypatch)
    _arm_loki(monkeypatch, _loki_router({"ownlog-web": [
        _http_line("ownlog-web", "203.0.113.5", "/"),
        _http_line("ownlog-web", "203.0.113.6", "/produkte"),
        _http_line("ownlog-web", "45.148.10.5", "/.env"),
    ]}))
    r = _rows_after_refresh()["ownlog-web"]
    assert r["requests_24h"] == 3, "a project we CAN read must not render as zero"
    assert r["attacks_24h"] == 1, "the same probe_shape classifier must run over its paths"
    # THE DOCTRINE THIS ASSERTION ENCODED WAS WRONG, AND IT IS KEPT HERE SO THE WHY SURVIVES.
    # It used to read `r["visitors_24h"] == 3`, because VISITORS was `len(set(ip))` over every
    # evt=http line -- a curl one-liner and a Chrome user were both "a visitor", and the `bot`
    # field was sitting unread in the same record. One of these three lines is `/.env` from a
    # scanner and it was being counted as a visitor on the operator's own dashboard.
    # These stub lines carry no `bot`, no `hv` and no `sf`, which is EXACTLY the shape of every
    # line a sibling project wrote before that change shipped. So the honest answer is: we know
    # three distinct addresses arrived, and we cannot say which of them were people.
    assert r["addresses_24h"] == 3, "the address total must survive; it is the one figure that " \
        "means the same thing on every row"
    assert r["visitors_24h"] is None and r["clients_24h"] is None, \
        "lines carrying no client evidence must render as NOT DETERMINABLE, never as a count"
    assert r["visitor_split"] == "none"
    assert r["unjudged_24h"] == 3
    assert r["state"] == "live", "we can see its traffic and its beat; that is not 'elsewhere'"
    assert "Loki" in r["why"] and "volume mount" in r["why"], \
        "the row must say where its numbers came from"


def test_one_request_logged_twice_is_counted_once(monkeypatch, tmp_path):
    """The project's OWN telemetry and the perseus sidecar BOTH print evt=http to stdout, so Loki
    holds two lines for one request. Doubling every number is a confident wrong figure, which is
    worse than the zero it replaces."""
    ts = int(time.time())
    app = json.dumps({"evt": "http", "service": "ownlog-web", "ip": "203.0.113.5", "method": "GET",
                      "path": "/", "ts": ts, "browser": "Chrome", "bot": False, "country": "DE"})
    side = json.dumps({"evt": "http", "service": "ownlog-web", "ip": "203.0.113.5", "method": "GET",
                       "path": "/", "ts": ts, "ms": 3})
    _setup(monkeypatch, tmp_path, [], {})
    _enable_traffic(monkeypatch)
    _arm_loki(monkeypatch, _loki_router({"ownlog-web": [app, side]}))
    r = _rows_after_refresh()["ownlog-web"]
    assert r["requests_24h"] == 1, "the same request was counted twice (%d)" % r["requests_24h"]
    # Was `visitors_24h == 1`. The app line here carries `bot: False` but neither `hv` nor `sf`,
    # and the sidecar line carries nothing at all -- the pre-change shape on both sides. The
    # address total is still exactly one, which is what this test is actually about; whether that
    # one address was a person is a question these two lines cannot answer.
    assert r["addresses_24h"] == 1
    assert r["visitors_24h"] is None, "a bare `bot: false` is a header's claim, not evidence"


def test_a_dead_loki_never_renders_an_own_log_project_as_a_confident_zero(monkeypatch, tmp_path):
    """The zero is the whole defect. If we cannot read a project, the page says so in words; it
    does not print a number that reads as 'no attacks'."""
    def boom(url, timeout=0):
        raise OSError("connection refused")
    _setup(monkeypatch, tmp_path, [], {"ownlog-web": {"service": "ownlog-web",
                                                      "ts": int(time.time()), "cycle": 3}})
    _enable_traffic(monkeypatch)
    _arm_loki(monkeypatch, boom)
    r = _rows_after_refresh()["ownlog-web"]
    assert r["requests_24h"] == 0
    assert r["state"] == "elsewhere", "a project we cannot read is never reported as live"
    low = r["why"].lower()
    assert "blind spot" in low and "not a quiet project" in low, \
        "zeros must be labelled as OUR blindness, not as the project's silence: %r" % r["why"]


def test_the_alerting_loop_pages_on_an_own_log_project_scanner(monkeypatch, tmp_path):
    """THE SECURITY HALF, and the reason this matters more than the cosmetics. watch() applies
    cybergod's OWN detection to every other project. Reading only the mounted file meant klima and
    s4biz were scanned in silence -- the jobhuntwow shape exactly."""
    ip = "185.177.72.56"
    _setup(monkeypatch, tmp_path, [], {})
    _enable_traffic(monkeypatch)
    _arm_loki(monkeypatch, _loki_router({"ownlog-web": [
        _http_line("ownlog-web", ip, p)
        for p in ("/.env", "/wp-login.php", "/.git/config", "/phpinfo", "/admin/config.php")
    ]}))
    pages = []
    fleet.watch(0, pages.append)
    assert pages, "a five-path scanner on klima produced no alert at all"
    assert "ownlog.example" in pages[0] and ip in pages[0], pages[0]


def test_a_heartbeat_line_is_never_counted_as_traffic(monkeypatch, tmp_path):
    """The beat is on stdout too and carries the same service name, so it comes back with the
    traffic query. Counting ~1440 beats a day as requests would inflate every own-log row and eat
    the line budget that real requests need."""
    _setup(monkeypatch, tmp_path, [], {})
    _enable_traffic(monkeypatch)
    _arm_loki(monkeypatch, lambda url, timeout=0: _Resp(_loki_body("ownlog-web", time.time())))
    r = _rows_after_refresh()["ownlog-web"]
    assert r["requests_24h"] == 0 and r["attacks_24h"] == 0
    assert r["sidecar"] == "active", "...but it is still proof the sidecar is running"


def test_a_dead_loki_is_not_re_probed_on_every_request(monkeypatch, tmp_path):
    """The cache is stamped BEFORE the request. Otherwise every admin page load would pay the full
    timeout against a Loki that is down -- a status page that hangs is its own outage."""
    n = [0]

    def boom(url, timeout=0):
        n[0] += 1
        raise OSError("down")

    _setup(monkeypatch, tmp_path, [], {})
    _enable_traffic(monkeypatch)
    _arm_loki(monkeypatch, boom)
    _rows_after_refresh()
    first = n[0]
    assert first, "the stub Loki was never called, so this proves nothing about caching"
    _rows_after_refresh()
    assert n[0] == first, "a failed lookup must be cached like a successful one"


def test_the_page_never_waits_on_loki(monkeypatch, tmp_path):
    """THE OUTAGE THIS CAUSED, 2026-09-10: `Could not read the fleet status.`

    The first version of the traffic read ran INSIDE the request: two own-log projects x three
    candidate selectors x a 3s timeout, on 24-hour/thousand-line queries instead of the heartbeat's
    15-minute/200-line one. The Admin page stopped loading. The comment on the beat cache had
    already written the rule -- a status page that hangs is its own outage -- and the change ignored
    it, which is defect class 33 against my own file.

    So the property is asserted, not commented: any events query issued on the REQUEST thread fails
    this test. The heartbeat query is exempt by name because it is the small, bounded one that was
    always inline and never hung; exempting it by URL rather than by silence keeps the exemption
    visible."""
    import threading
    import urllib.request
    here, inline = threading.current_thread(), []

    def watch(url, timeout=0):
        if threading.current_thread() is here and "perseus_beat" not in url:
            inline.append(url)
        raise OSError("down")

    _setup(monkeypatch, tmp_path, [], {})
    _enable_traffic(monkeypatch)
    _arm_loki(monkeypatch, watch)
    st = fleet.status()
    assert st["projects"], "the page must still render on a COLD cache, with no numbers yet"
    assert not inline, (
        "status() queried Loki for traffic on the request thread; that is the hang that took the "
        "Admin page down: %r" % inline)


def test_the_counts_and_the_badge_come_from_ONE_snapshot(monkeypatch, tmp_path):
    """status() needs the traffic rows twice: once for the numbers, once to say which projects Loki
    actually answered for. Reading the cache twice lets the background refresh land in between, so a
    project can be badged `live` -- readable -- while its numbers came from the older, emptier
    snapshot. `live` beside 0 requests is a confident wrong number, which is worse than the honest
    `elsewhere` it replaced.

    Asserted deterministically rather than by racing a thread: the cache read is stubbed to hand
    back a DIFFERENT answer every time it is called, which is the strongest form of that
    interleaving, and the count of reads is the property itself."""
    _setup(monkeypatch, tmp_path, [], {"ownlog-web": {"service": "ownlog-web",
                                                      "ts": int(time.time()), "cycle": 3}})
    answers = [([], False, False),
               ([{"evt": "http", "service": "ownlog-web", "ip": "203.0.113.9", "path": "/",
                  "ts": int(time.time())}], True, False)]
    calls = [0]

    def flip(block=False):
        calls[0] += 1
        return answers[min(calls[0] - 1, len(answers) - 1)]

    monkeypatch.setattr(fleet, "_loki_events", flip)
    r = {x["service"]: x for x in fleet.status()["projects"]}["ownlog-web"]
    assert calls[0] == 1, \
        "status() read the traffic cache %d times; one response must be built from one snapshot" % calls[0]
    assert not (r["state"] == "live" and r["requests_24h"] == 0), \
        "badged as readable while showing no traffic - the two reads disagreed"


def test_a_project_with_no_logs_is_silent_not_quiet(monkeypatch, tmp_path):
    """THE ASSERTION THIS FILE EXISTS FOR. A project shipping no logs must never render as a
    healthy one with zero attacks -- that is the same defect as a backup reporting success while
    copying nothing."""
    _with_probe(monkeypatch, fleet)
    now = int(time.time())
    _setup(monkeypatch, tmp_path,
           [{"ts": now - 60, "evt": "http", "service": "colt-web", "ip": "1.2.3.4", "path": "/"}],
           {})
    st = fleet.status()
    by = {p["service"]: p for p in st["projects"]}
    assert by["probe-web"]["state"] == "silent"
    assert "BLIND" in by["probe-web"]["why"]
    assert by["probe-web"]["attacks_24h"] == 0 and by["probe-web"]["requests_24h"] == 0
    assert st["blind"] >= 1
    assert "never that it is safe" in st["caveat"]


def test_logging_without_a_heartbeat_is_observed_and_unguarded(monkeypatch, tmp_path):
    """The state jobhuntwow and jev.best are actually in: we can see them, nothing is defending
    them. Collapsing this into 'OK' is what let it sit unnoticed."""
    now = int(time.time())
    _setup(monkeypatch, tmp_path,
           [{"ts": now - 30, "evt": "http", "service": "jhw-web", "ip": "9.9.9.9", "path": "/"}],
           {})
    by = {p["service"]: p for p in fleet.status()["projects"]}
    assert by["jhw-web"]["state"] == "observed"
    assert by["jhw-web"]["sidecar"] == "not installed"
    assert "UNGUARDED" in by["jhw-web"]["why"]


def test_a_fresh_heartbeat_makes_it_live(monkeypatch, tmp_path):
    now = int(time.time())
    _setup(monkeypatch, tmp_path,
           [{"ts": now - 30, "evt": "http", "service": "colt-web", "ip": "1.1.1.1", "path": "/"}],
           {"colt-web": {"service": "colt-web", "ts": now - 10, "cycle": 5, "checks": 42}})
    by = {p["service"]: p for p in fleet.status()["projects"]}
    assert by["colt-web"]["state"] == "live"
    assert by["colt-web"]["sidecar"] == "active"
    assert by["colt-web"]["sidecar_cycle"] == 5


def test_a_stale_heartbeat_is_not_active(monkeypatch, tmp_path):
    """A sidecar that stopped beating an hour ago is a dead sidecar. Reporting it as active because
    a file exists is the 'a control that is correct and unreachable is not a control' defect with a
    green light on top."""
    now = int(time.time())
    _setup(monkeypatch, tmp_path,
           [{"ts": now - 30, "evt": "http", "service": "colt-web", "ip": "1.1.1.1", "path": "/"}],
           {"colt-web": {"service": "colt-web", "ts": now - 4000, "cycle": 5}})
    by = {p["service"]: p for p in fleet.status()["projects"]}
    assert by["colt-web"]["sidecar"] == "stale"
    assert by["colt-web"]["state"] == "observed"


def test_the_project_list_is_committed_so_an_absence_can_be_noticed(monkeypatch, tmp_path):
    """A list built from whatever appears in the log could never report a project as missing -- it
    would simply stop mentioning it. Every committed project must appear in every response."""
    _setup(monkeypatch, tmp_path, [], {})
    got = {p["service"] for p in fleet.status()["projects"]}
    assert got == {p["service"] for p in fleet.PROJECTS}
    assert "ownlog-web" in got
    # REWRITTEN 6 Dec 2026: this also asserted "jev-web" in got. jev.best was retired on 19 Nov and
    # removed from PROJECTS today. A retired project leaves the list EXPLICITLY, which is the
    # opposite of the drift this test guards against: absence by decision, not by silence.
    assert "jev-web" not in got


def test_attack_counting_uses_the_one_shield_implementation(monkeypatch, tmp_path):
    """probe_shape is the single detector. A second copy here would drift from the thing that
    actually blocks, which is how the coverage metric became circular once already."""
    now = int(time.time())
    _setup(monkeypatch, tmp_path, [
        {"ts": now - 10, "evt": "http", "service": "colt-web", "ip": "1.1.1.1", "path": "/.env"},
        {"ts": now - 10, "evt": "http", "service": "colt-web", "ip": "1.1.1.1", "path": "/app"},
    ], {})
    by = {p["service"]: p for p in fleet.status()["projects"]}
    assert by["colt-web"]["requests_24h"] == 2
    assert by["colt-web"]["attacks_24h"] == 1, "/.env is a probe, /app is not"


def test_an_unreadable_events_log_does_not_crash_the_page(monkeypatch, tmp_path):
    """A status page that 500s is a status page nobody can use during the incident it exists for."""
    monkeypatch.setattr(fleet, "EVENTS", os.path.join(str(tmp_path), "missing.log"))
    monkeypatch.setattr(fleet, "BEAT_DIR", os.path.join(str(tmp_path), "missing"))
    st = fleet.status()
    assert len(st["projects"]) == len(fleet.PROJECTS)
    # Not all "silent" any more: the two projects that keep their OWN event volume are `elsewhere`,
    # which is the honest label. What must hold is that NONE of them claims to be healthy.
    assert all(p["state"] in ("silent", "elsewhere") for p in st["projects"])
    assert not [p for p in st["projects"] if p["state"] in ("live", "observed")]


# ---------------------------------------------- the page shipped broken behind a GREEN suite (09-10)
# 663 tests passed while https://cybergod.ai/app/admin -> Fleet rendered nothing but "Could not read
# the fleet status.", three deploys running. The reason is in this file: EVERY test above calls
# _setup(), which repoints EVENTS / BEAT_DIR / BLOCKLIST at a tmp dir and DELETES LOKI_URL. The
# suite therefore never once exercised the code path the container runs. A fixture that replaces
# the thing under test is a test of the fixture.

def test_status_answers_with_the_MODULE_DEFAULTS_not_only_a_fixture(monkeypatch):
    """status() with NO monkeypatching of paths -- the shape the container actually runs.

    On any machine that is not the droplet /var/log/colt does not exist, and that is the point:
    every one of those reads is supposed to degrade to a state, never to an exception. This is the
    test whose absence let a 500 ship green three times."""
    import urllib.request

    def offline(url, timeout=0):
        raise OSError("tests must not reach the internet")

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    fleet._LOKI_CACHE.update(ts=0.0, beats={})
    fleet._LOKI_EVENTS.update(ts=0.0, rows=[], ok=False, partial=False, busy=False)

    st = fleet.status()
    assert isinstance(st, dict) and "projects" in st
    assert len(st["projects"]) == len(fleet.PROJECTS)
    for p in st["projects"]:
        assert p["state"] in ("live", "observed", "silent", "elsewhere"), p
        assert p["why"], "every row must carry its own reason, including on the degraded path"


def test_a_typo_in_an_env_number_cannot_stop_the_module_importing(monkeypatch, capsys):
    """`int(os.environ.get(...))` at module level is a 500 on EVERY request, because the route does
    `from . import fleet` inside the handler -- and the page cannot say why. Fall back, and NAME it:
    a swallowed exception returning a plausible default is indistinguishable from a measurement."""
    monkeypatch.setenv("PERSEUS_LOKI_TTL", "five minutes")
    assert fleet._num("PERSEUS_LOKI_TTL", 300, int) == 300
    assert "fleet_config_bad" in capsys.readouterr().out, "a bad value must be named, not hidden"
    monkeypatch.setenv("PERSEUS_LOKI_TTL", "60")
    assert fleet._num("PERSEUS_LOKI_TTL", 300, int) == 60, "a GOOD value must still be honoured"


def test_the_route_renders_the_CAUSE_instead_of_a_blank_500(monkeypatch):
    """THE THREE WASTED CYCLES. Any exception became a 500 with an empty body, so the operator got
    a dead page and no cause and I got to guess. The handler now catches, prints the traceback to
    stdout (promtail ships it to Loki) and returns a RENDERED page carrying the error -- with NO
    projects, because a fleet page that invents rows is the defect this module exists to prevent."""
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import main as _main

    monkeypatch.setattr(_main, "_require_admin", lambda request: None)

    def boom():
        raise RuntimeError("the thing that actually broke")

    monkeypatch.setattr(fleet, "status", boom)
    d = _main.admin_fleet(None)
    assert d["projects"] == [], "an unknown state must never be rendered as healthy rows"
    assert "the thing that actually broke" in d["error"], d.get("error")
    assert d["error_where"], "the page must say WHERE it broke, not only that it did"
    assert d["guarded"] == 0 and d["blind"] == 0


def test_the_deploy_proves_the_fleet_endpoint_computes_in_the_container():
    """A route that COMPUTES something is not proven by /api/me answering 401. The deploy must run
    status() inside the container, with the real .env and the real mounts, and `set -e` must make a
    failure fail the DEPLOY. Asserted on the call site, not on a comment."""
    src = open(os.path.join(ROOT, "deploy_web_direct.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
    assert "set -e" in code, "without set -e a failing check does not fail the deploy"
    assert "docker exec colt-web python3" in code and "fleet.status()" in code, \
        "the deploy must actually call fleet.status() inside the container"
    assert "sys.exit(1" in code, "the check must be able to FAIL, or it is not a check"


# ------------------------------------------------- the observer was the one unobserved thing (09-10)
# Operator: "we don't have visibility that that is what causing the issue now". Every request on
# this box is observed except the page whose entire job is observing, so when it broke there was
# nothing to read. Defect class 1, aimed at the observer itself.

def test_every_call_to_the_page_reports_what_it_did(monkeypatch, tmp_path):
    """One telemetry line per call, through the SAME writer as access logging, carrying the things
    this page can be wrong about: how long it took, how many projects, the state histogram, and
    whether the Loki lookup was on, answered, and how stale its cache is."""
    seen = []
    monkeypatch.setattr(fleet, "_emit", lambda **k: seen.append(k))
    _setup(monkeypatch, tmp_path, [], {})
    fleet.status()
    assert len(seen) == 1, "exactly one line per call, not zero and not one per project"
    e = seen[0]
    assert e["evt"] == "fleet_status" and e["outcome"] == "ok"
    assert e["projects"] == len(fleet.PROJECTS)
    assert sum(e["states"].values()) == len(fleet.PROJECTS), "the histogram must cover every row"
    for k in ("ms", "loki_events_on", "loki_rows", "loki_cache_age_s", "beats_dir", "events_log"):
        assert k in e, "the line must carry %s or it cannot explain a slow or blind page" % k
    # A cache that has NEVER been filled has no age. The first shipped line reported
    # loki_cache_age_s=1789033753 -- seconds since 1970 wearing a cache-age label, because
    # `now - 0.0` is not an age. This page refuses to print unmeasured numbers for the projects;
    # its own telemetry does not get an exemption.
    assert e["loki_cache_age_s"] is None, \
        "an unfilled cache has no age, and %r is an epoch, not one" % e["loki_cache_age_s"]
    fleet._LOKI_EVENTS.update(ts=time.time() - 42)
    seen.clear()
    fleet.status()
    assert 40 <= seen[0]["loki_cache_age_s"] <= 45, \
        "...but a cache that HAS been filled must report a real age (%r)" % seen[0]["loki_cache_age_s"]


def test_a_failure_is_reported_before_it_is_raised(monkeypatch, tmp_path):
    """The route renders the cause for the operator; this line is what makes it SEARCHABLE later,
    under the same evt name as the success path so one query shows both."""
    seen = []
    monkeypatch.setattr(fleet, "_emit", lambda **k: seen.append(k))
    monkeypatch.setattr(fleet, "_status", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    try:
        fleet.status()
    except RuntimeError:
        pass
    else:
        assert False, "status() must still RAISE - the route is what decides how to render it"
    assert seen and seen[0]["outcome"] == "error" and "boom" in seen[0]["err"]
    assert seen[0]["evt"] == "fleet_status", "same key as the success path, or one query misses half"


def test_telemetry_can_never_break_the_page_it_observes(monkeypatch, tmp_path):
    """A page that dies because its logging died is worse than a page with no logging."""
    def boom(**k):
        raise RuntimeError("the log volume is full")
    _setup(monkeypatch, tmp_path, [], {})
    import app.telemetry as _t
    monkeypatch.setattr(_t, "emit", boom)
    st = fleet.status()
    assert len(st["projects"]) == len(fleet.PROJECTS)


def test_the_page_does_not_count_its_own_telemetry_as_traffic(monkeypatch, tmp_path):
    """_emit writes to the shared events log, which status() reads. The browser polls every 30s, so
    without this the page would invent ~2,880 lines a day for colt-web and be measuring itself."""
    now = int(time.time())
    _setup(monkeypatch, tmp_path, [
        {"ts": now - 5, "evt": "fleet_status", "service": "colt-web", "outcome": "ok"},
        {"ts": now - 4, "evt": "perseus_beat", "service": "colt-web", "cycle": 3},
        {"ts": now - 3, "evt": "http", "service": "colt-web", "ip": "1.1.1.1", "path": "/app"},
    ], {})
    by = {p["service"]: p for p in fleet.status()["projects"]}
    assert by["colt-web"]["lines_24h"] == 1, "only the real request counts (%d)" % by["colt-web"]["lines_24h"]
    assert by["colt-web"]["requests_24h"] == 1


def test_the_loki_traffic_lookup_is_OFF_until_it_has_been_seen_working(monkeypatch, tmp_path):
    """IT HAS NEVER BEEN OBSERVED WORKING. It is the only thing the last two ships put on the
    request path and the Admin page was dead for both. Default OFF returns status() to the path the
    operator last saw working; the env var turns it on per box once the telemetry above shows what
    the endpoint is really doing. A test, not a comment, because a default is exactly the kind of
    thing that gets flipped back by accident."""
    assert fleet.LOKI_EVENTS_ON is False, "the traffic lookup must default OFF"
    calls = []
    _setup(monkeypatch, tmp_path, [], {})
    _arm_loki(monkeypatch, lambda url, timeout=0: calls.append(url) or _Resp(_loki_lines([])))
    rows, ok, partial = fleet._loki_events(block=True)
    assert (rows, ok, partial) == ([], False, False)
    assert not [u for u in calls if "perseus_beat" not in u], \
        "with the lookup off, no TRAFFIC query may be issued at all: %r" % calls


def test_the_beat_lookup_survives_the_retreat(monkeypatch, tmp_path):
    """Turning the traffic lookup off must NOT take the heartbeat with it. The stdout beat via Loki
    was already working in production - it is what proves klima's and s4biz's sidecars are alive -
    and removing it would make the page worse than the version being retreated to."""
    _setup(monkeypatch, tmp_path, [], {})
    _arm_loki(monkeypatch, lambda url, timeout=0: _Resp(_loki_body("ownlog-web", time.time())))
    r = {x["service"]: x for x in fleet.status()["projects"]}["ownlog-web"]
    assert r["sidecar"] == "active", "the heartbeat must still be read from stdout via Loki"
    assert r["state"] == "elsewhere"


def test_a_broken_fleet_page_pages_the_operator_once(monkeypatch):
    """It was dead for three ships while the loop printed one line into a log nobody read. An alert
    nobody gets is not an alert. Edge-triggered, so a page broken all day does not page every 5
    minutes, and the recovery is announced."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    i = src.index("async def _fleet_loop()")
    body = src[i:src.index("_aio.create_task(_decisions_loop())")]
    code = "\n".join(l for l in body.splitlines() if not l.strip().startswith("#"))
    assert "FLEET PAGE IS BROKEN" in code, "the failure path must page, not just print"
    assert "FLEET PAGE RECOVERED" in code, "a recovery the operator is never told about is a bug"
    assert "page_ok" in code and "page_ok is not False" in code, \
        "the alert must be edge-triggered, or it trains the operator to read past it"


# ---------------------------------------------------- the brain never ran, for weeks (2026-09-10)
# Operator: "I explicitly said many times that I need shield.py present in every project and it to
# act automatically ... 4 LLM consensus per incident ... daily and weekly ... automated SOC."
# He is right that none of it was operating, and the reason is one line, not a design argument:
# perseus.service runs `docker exec colt-web python3 /opt/perseus/perseus/hub.py --cycle`, the
# package was installed to /opt/perseus ON THE HOST, and colt-web mounts only colt_webdata:/data
# and colt_events:/var/log/colt. Every nightly run died on ENOENT. hub.cycle() increments
# rs["cycle"] to 1 on its first success, so `enforcing cycle 0` on all five rows means no cycle has
# EVER completed -> publish() never wrote a blocklist -> check() iterates an empty pattern list ->
# nothing is blocked on any of the five sites. The consensus, the promotion gate and the abuse
# reporting were all built, and none of them has executed once in production.

def test_the_hub_is_in_the_image_that_runs_it():
    """The unit execs the hub INSIDE colt-web, so colt-web's image must carry it. Asserted across
    all three wiring points, because a COPY whose source is not packed fails the build and a unit
    whose path is not in the image fails silently at 04:40 every morning."""
    unit = open(os.path.join(ROOT, "perseus.py"), encoding="utf-8").read()
    assert "docker exec colt-web python3 /opt/perseus/perseus/hub.py" in unit, \
        "the ExecStart form changed - re-check which filesystem it resolves against"

    dockerfile = open(os.path.join(ROOT, "webapp", "Dockerfile"), encoding="utf-8").read()
    assert "COPY perseus /opt/perseus/perseus" in dockerfile, (
        "colt-web's image does not carry the hub, so `docker exec colt-web ... /opt/perseus/...` "
        "cannot resolve and the nightly cycle dies on ENOENT")

    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_dwd_for_test", os.path.join(ROOT, "deploy_web_direct.py"))
    dwd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dwd)
    assert "perseus" in dwd.INCLUDE, \
        "perseus/ is not packed, so the Dockerfile COPY has no source and the build fails"


def test_the_installer_can_report_that_the_brain_is_dead():
    """`TIMER_OK` only says systemd will CALL something. The old state line then listed
    /var/log/colt on the HOST -- not the volume -- and printed "(no state yet - first run)" on every
    single ship. A message printed on every run means the thing has never once executed."""
    src = open(os.path.join(ROOT, "perseus.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
    assert "no state yet - first run" not in code, \
        "that line printed forever and was read as normal; it hid an empty blocklist for weeks"
    assert "BRAIN_DEAD" in code and "exit 1" in code, \
        "the installer must FAIL when no blocklist with cycle>=1 exists - or it is not a check"
    assert "docker exec colt-web test -f" in code, \
        "the blocklist must be checked where the CLIENTS read it, inside the container"


def test_publish_says_what_it_did():
    """`except: pass` around the ONE consequence the whole cycle exists to produce. A silent success
    and a silent failure were indistinguishable, which is how cycle 0 stayed invisible.

    NEVER A POSITION. The first version sliced `src[i:i+1400]` and went red the moment publish()
    grew a route corpus - the prints were still there, 1400 bytes was not. Defect class 4 says
    "never a position" and I wrote the rule hours before breaking it. Parse the function."""
    import ast
    src = open(os.path.join(ROOT, "perseus", "hub.py"), encoding="utf-8").read()
    fn = next((n for n in ast.walk(ast.parse(src))
               if isinstance(n, ast.FunctionDef) and n.name == "publish"), None)
    assert fn is not None, "perseus.hub.publish() is gone - the clients read what it writes"
    body = ast.get_source_segment(src, fn) or ""
    assert body.count("perseus_publish") >= 2, \
        "publish() must print its outcome on BOTH the success and the failure path"


def test_the_deploy_never_replaces_the_shared_caddyfile_inode():
    """/etc/caddy/Caddyfile is a single-FILE bind mount, so the container follows an INODE. `sed -i`
    writes a temp file and renames it, which gives the file a new one and leaves videodead-caddy-1
    -- the process holding :443 for all six domains -- reading a file nobody can see.

    MEASURED on the 2026-09-10 ship: caddyguard's timer landed in the window and reported `stale
    mount repaired by restart`, restarting the shared proxy (`Up 20 seconds`, against `Up 51
    minutes` the ship before). Whether any given deploy briefly drops every site depended on where
    a 10-minute timer fell, which is a coin-flip outage.

    Asserted on the write, not on a comment: caddyguard/agent.py has documented this rule in its own
    docstring the whole time, and the deploy ignored it.

    ASSERT THE SCRIPT THAT RUNS, NOT THE SOURCE THAT BUILDS IT. The first version of this test
    grepped deploy_web_direct.py's TEXT for `> "$CF"`, which is never there: the source contains an
    escaped form because it is a Python string literal. It failed on a CORRECT fix. Defect class 4,
    inside the test written to enforce defect class 54 - render the bash and search that."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_dwd_inode", os.path.join(ROOT, "deploy_web_direct.py"))
    dwd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dwd)
    script = dwd.remote(True)          # the exact bash the droplet executes
    body = "\n".join(l for l in script.splitlines() if not l.strip().startswith("#"))

    for bad in ("sed -i", 'mv "$CF"', "mv $CF"):
        assert bad not in body, (
            "%r rewrites the shared Caddyfile through a NEW inode; the single-file bind mount "
            "keeps the old one. Filter to a variable and truncate with `> \"$CF\"`." % bad)
    assert '> "$CF"' in body, "the config must be written by truncating the existing inode"
    assert "wc -c" in body and "REFUSING" in body, \
        "a failed substitution must never blank the file that serves six domains"


# --------------------------------------------------------- AI SOC: one word, and it means DECIDING
# Operator: "below each project there needs to be one word: AI Soc, Telegram Reporting ... AI SOC
# active meaning it needs to make its own full decisions based on every attack, based on daily
# results, based on weekly results."

def _soc(monkeypatch, tmp_path, *, local, enforcing, daily, weekly, watch, svc="colt-web",
         rows=None):
    """One row, with every input to the AI SOC word under the test's control.

    `svc` matters: fleet.py sets alerting="self" for colt-web unconditionally, because colt-web owns
    notify.py. To exercise the BLIND branch the subject must be an own-log project. I asserted on
    that before reading it and the test was wrong; the parameter exists so the next person does not
    have to make the same mistake to find out."""
    now = int(time.time())
    beat = {"service": svc, "ts": now, "cycle": 3, "local": local, "enforcing": enforcing}
    if rows is None:
        rows = [{"ts": now - 5, "evt": "http", "service": svc, "ip": "1.1.1.1", "path": "/"}]
    _setup(monkeypatch, tmp_path, rows, {svc: beat})
    monkeypatch.setattr(fleet, "_cycle", lambda: {
        "cycle": 4 if daily else 0, "patterns": 2, "age_s": 60, "readable": True,
        "enforcing": bool(daily), "generated": now, "path": "x", "err": None})
    monkeypatch.setattr(fleet, "_fresh", lambda p, m: (
        (weekly, 10) if "weekly" in p else (watch, 10)))
    return {r["service"]: r for r in fleet.status()["projects"]}[svc]


def test_ai_soc_is_ACTIVE_only_when_all_three_loops_decide(monkeypatch, tmp_path):
    """The positive control first, so the assertions below cannot pass by never being reachable."""
    r = _soc(monkeypatch, tmp_path, local=True, enforcing=True,
             daily=True, weekly=True, watch=True)
    assert r["soc"] == "active", r["soc_why"]
    assert r["telegram"] == "active"


def test_ai_soc_is_never_ACTIVE_when_a_loop_is_stale(monkeypatch, tmp_path):
    """Each loop is defeated ON ITS OWN, with the other two healthy, so a pass cannot come from
    some other guard. `active` is a conjunction or it is a decoration."""
    for name, kw in (("per-incident", dict(watch=False)),
                     ("daily", dict(daily=False)),
                     ("weekly", dict(weekly=False))):
        base = dict(local=True, enforcing=True, daily=True, weekly=True, watch=True)
        base.update(kw)
        r = _soc(monkeypatch, tmp_path, **base)
        assert r["soc"] == "partial", "%s loop stale but SOC said %r" % (name, r["soc"])
        assert r["soc_why"], "a one-word verdict with no reason is unreadable on a bad day"


def test_a_sidecar_that_is_up_but_not_armed_is_OFF_not_active(monkeypatch, tmp_path):
    """THE WHOLE POINT. `enforcing cycle 0` looked like health for weeks. A process being up is what
    the sidecar column says; this column may only ever mean decisions are being taken."""
    r = _soc(monkeypatch, tmp_path, local=True, enforcing=False,
             daily=True, weekly=True, watch=True)
    assert r["soc"] == "off"


def test_a_project_the_brain_cannot_read_is_PARTIAL_and_its_telegram_is_OFF(monkeypatch, tmp_path):
    """No traffic reaching the brain means no incident here is ever judged and no message is ever
    sent. Reporting that as `active` because the sidecar is alive is the confident-zero defect."""
    # polara-web keeps its own event volume, so with the traffic lookup off (the shipped default)
    # and no rows, fleet.py reports alerting="blind" - a measured gap, not our blindness.
    r = _soc(monkeypatch, tmp_path, local=True, enforcing=True,
             daily=True, weekly=True, watch=True, svc="ownlog-web", rows=[])
    assert r["alerting"] == "blind", "the fixture did not reach the blind branch (%s)" % r["alerting"]
    assert r["soc"] == "partial", r["soc_why"]
    assert r["telegram"] == "off"


def test_an_old_sidecar_that_cannot_report_is_UNKNOWN_never_off(monkeypatch, tmp_path):
    """A heartbeat from before the local shield existed carries no `local` key. Absence of evidence
    is not evidence: it is not proof the project is unguarded, and must not be drawn as such."""
    r = _soc(monkeypatch, tmp_path, local=None, enforcing=None,
             daily=True, weekly=True, watch=True)
    assert r["soc"] == "unknown", r["soc_why"]


def test_every_soc_word_exists_in_all_six_locales():
    """The catalogue gate fails the BUILD on a missing key, and this says which one before the ship
    spends four minutes finding out."""
    import re as _re
    loc = os.path.join(ROOT, "webapp", "frontend", "src", "locales")
    need = ["fleet.colSoc", "fleet.colTg"] + \
           ["fleet.soc." + w for w in ("active", "partial", "off", "unknown")]
    for lang in ("en", "de", "it", "fr", "es", "pl"):
        src = open(os.path.join(loc, "%s.js" % lang), encoding="utf-8").read()
        missing = [k for k in need if '"%s"' % k not in src]
        assert not missing, "%s.js is missing %s" % (lang, missing)
        for k in need:
            v = _re.search(r'"%s":\s*"([^"]*)"' % _re.escape(k), src)
            assert v and v.group(1).strip(), "%s: %s is empty" % (lang, k)


def test_the_row_carries_no_paragraph_any_more():
    """The operator: "the too much text is terrible". Every row rendered its full explanation as
    body text and the numbers fell off the screen. The words are kept, on `title`."""
    src = open(os.path.join(ROOT, "webapp", "frontend", "src", "pages", "Fleet.jsx"),
               encoding="utf-8").read()
    assert '<div className="fleet-why">{p.why}</div>' not in src, \
        "the per-row explanation is back as body text; it belongs on title="
    assert "title={p.why}" in src, "the explanation must still be REACHABLE, just not shouted"
    assert "title={p.soc_why}" in src, "a one-word verdict must carry its reason somewhere"


def test_the_endpoint_is_admin_only():
    """Hiding a tab is presentation. The route must depend on _require_admin, or anyone can issue
    the request the tab would have issued."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    i = src.index('@app.get("/api/admin/fleet")')
    body = src[i:i + 900]
    body = "\n".join(l for l in body.splitlines() if not l.strip().startswith("#"))
    assert "_require_admin(request)" in body


def test_the_fleet_watch_is_edge_triggered():
    """A project silent for a month must not page every hour. An alert that fires every time is how
    the one that matters gets read past -- already paid for with the roster warning and the 8/10
    bot-gate line."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    i = src.index("async def _fleet_loop()")
    body = src[i:src.index("_aio.create_task(_decisions_loop())")]
    code = "\n".join(l for l in body.splitlines() if not l.strip().startswith("#"))
    assert "was is not None and was != p[\"state\"]" in code, \
        "the alert must fire on a CHANGE of state, never on the state itself"
    assert "if changed:" in code
    assert "_aio.create_task(_fleet_loop())" in src, "and the loop must actually be started"


def test_the_client_heartbeat_is_rate_limited_and_fails_open():
    """The heartbeat is what makes 'is the sidecar connected' measurable. It must never become a
    disk write per request, and it must never raise into a request path."""
    src = open(os.path.join(ROOT, "perseus", "client.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
    assert 'if now - _CACHE["beat"] < BEAT_S:' in code, "a heartbeat per request is a disk write per request"
    i = code.index("def _beat(")
    beat = code[i:code.index("def check(")]
    assert "except Exception:" in beat and "os.replace(" in beat, \
        "it must be atomic and must swallow every failure"
    assert "_beat(" in code[code.index("def check("):], "check() must actually leave a trace"


# ---------------------------------------------------------------------------------------------
# THE SIDECAR ITSELF: it must BLOCK, REPORT and BEAT, and it must be WIRED IN.
#
# The operator's complaint was not that the page was missing -- it was that jev.best, jobhuntwow
# and polara say nothing. The client could only ever block; it had no way to report, and it was
# imported by nothing. Both halves are asserted here, because behaviour without wiring is exactly
# the state that produced the silence.
# ---------------------------------------------------------------------------------------------
import importlib


def _client(tmp_path, monkeypatch, patterns=()):
    monkeypatch.setenv("EVENTS_LOG", str(tmp_path / "events.log"))
    monkeypatch.setenv("PERSEUS_BEATS", str(tmp_path / "beats"))
    monkeypatch.setenv("PERSEUS_BLOCKLIST", str(tmp_path / "bl.json"))
    monkeypatch.setenv("PERSEUS_RELOAD_S", "0")
    monkeypatch.setenv("SERVICE", "jhw-web")
    with open(str(tmp_path / "bl.json"), "w", encoding="utf-8") as fh:
        json.dump({"cycle": 9, "patterns": [{"id": "r1", "pattern": p} for p in patterns],
                   "thresholds": {}}, fh)
    sys.path.insert(0, os.path.join(ROOT, "perseus"))
    import client as C
    return importlib.reload(C)


async def _ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def _call(C, path, app=_ok_app, xff=b"5.6.7.8, 10.0.0.1"):
    out = []

    async def send(m):
        out.append(m)

    async def recv():
        return {"type": "http.request", "body": b""}

    scope = {"type": "http", "path": path, "method": "GET", "client": ("10.0.0.1", 1),
             "headers": [(b"x-forwarded-for", xff), (b"user-agent", b"curl/8")]}
    asyncio.run(C.Middleware(app)(scope, recv, send))
    return out[0]["status"]


def _lines(tmp_path):
    p = str(tmp_path / "events.log")
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def test_the_sidecar_reports_every_request(tmp_path, monkeypatch):
    """The half that was missing entirely. Without this line nothing downstream can ever say who
    visited jev.best, which is the question that was asked."""
    C = _client(tmp_path, monkeypatch)
    assert _call(C, "/app") == 200
    rows = _lines(tmp_path)
    assert len(rows) == 1 and rows[0]["evt"] == "http" and rows[0]["service"] == "jhw-web"
    assert rows[0]["path"] == "/app" and rows[0]["status"] == 200


def test_the_sidecar_blocks_and_still_reports(tmp_path, monkeypatch):
    """A blocked request is the MOST interesting one. Reporting only what got through would hide
    exactly the traffic the operator wants to know about."""
    C = _client(tmp_path, monkeypatch, patterns=[r"/\.env$"])
    assert _call(C, "/.env") == 429
    rows = _lines(tmp_path)
    assert rows and rows[-1]["status"] == 429 and rows[-1]["path"] == "/.env"


def test_the_client_ip_is_the_first_forwarded_entry(tmp_path, monkeypatch):
    """Exactly one proxy sits in front of every site on this box. Taking the last entry would
    record the proxy and make every visitor look like 10.0.0.1."""
    C = _client(tmp_path, monkeypatch)
    _call(C, "/")
    assert _lines(tmp_path)[0]["ip"] == "5.6.7.8"


def test_an_app_that_raises_still_gets_reported(tmp_path, monkeypatch):
    """The request that crashed the app is evidence too. A `finally` is what keeps it."""
    C = _client(tmp_path, monkeypatch)

    async def boom(scope, receive, send):
        raise RuntimeError("kaboom")

    try:
        _call(C, "/crash", app=boom)
    except RuntimeError:
        pass
    assert any(r["path"] == "/crash" for r in _lines(tmp_path))


def test_the_sidecar_never_takes_the_site_down(tmp_path, monkeypatch):
    """An unwritable event log must not turn telemetry into an outage -- and it must SAY SO once,
    because jobhuntwow ran its whole life with that write silently failing."""
    C = _client(tmp_path, monkeypatch)
    monkeypatch.setattr(C, "EVENTS", os.path.join(str(tmp_path), "nope", "deep", "x.log"))
    assert _call(C, "/still-serves") == 200


def test_ip_hashing_is_available_for_gdpr(tmp_path, monkeypatch):
    """An IP is personal data (CJEU C-582/14 Breyer). Hashing keeps correlation and drops the
    identifier; it is off by default only because forensics were explicitly asked for."""
    monkeypatch.setenv("PERSEUS_HASH_IPS", "1")
    C = _client(tmp_path, monkeypatch)
    _call(C, "/")
    ip = _lines(tmp_path)[0]["ip"]
    assert ip.startswith("h:") and "5.6.7.8" not in ip


def test_the_sidecar_holds_no_telegram_credentials():
    """ONE BRAIN. Five copies of a bot token is the 'one value, several homes' defect, and five
    copies of the rules is five things that drift. The client reports; colt-web decides and pages."""
    src = open(os.path.join(ROOT, "perseus", "client.py"), encoding="utf-8").read()
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    for forbidden in ("BOT_TOKEN", "api.telegram.org", "sendMessage", "smtplib"):
        assert forbidden not in code, "the thin client must never learn to send: %s" % forbidden


def test_copying_the_client_also_wires_it_in(tmp_path):
    """THE DEFECT THAT CAUSED THE SILENCE. perseus_client.py sat in two projects imported by
    NOTHING while the copy step printed 'copied'. Copying a file is not installing a control."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("perseus_cli", os.path.join(ROOT, "perseus.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    d = str(tmp_path)
    with open(os.path.join(d, "main.py"), "w", encoding="utf-8") as fh:
        fh.write('from fastapi import FastAPI\napp = FastAPI(title="x")\n\n@app.get("/")\ndef r(): return 1\n')
    assert m.wire_middleware(d) == ("main.py", "WIRED")
    assert m.wire_middleware(d)[1] == "already wired", "wiring must be idempotent"
    src = open(os.path.join(d, "main.py"), encoding="utf-8").read()
    __import__("ast").parse(src)                      # the rewritten module must still parse
    assert "app.add_middleware(perseus_client.Middleware)" in src
    # AND IT MUST REFUSE RATHER THAN GUESS. A silent no-op here is the failure being fixed.
    empty = str(tmp_path / "empty")
    os.makedirs(empty, exist_ok=True)
    fn, how = m.wire_middleware(empty)
    assert fn is None and "by hand" in how


def test_the_brain_alerts_on_another_projects_scanner(tmp_path, monkeypatch):
    """The rules and the credentials stay in ONE place: the other projects emit evt=http, colt-web
    reads it and pages. Five copies of alerts.py is five things that drift."""
    now = int(time.time())
    rows = [{"ts": now - 5, "evt": "http", "service": "jhw-web", "ip": "9.9.9.9", "path": p}
            for p in ("/.env", "/wp-login.php", "/.git/config", "/phpinfo", "/vendor/phpunit")]
    _setup(monkeypatch, tmp_path, rows, {})
    sent = []
    fleet.watch(0, lambda m: sent.append(m))
    assert sent and "SCANNER" in sent[0] and "9.9.9.9" in sent[0]
    assert "jobhw.org" in sent[0], "the alert must name the project, not the service id"


def test_a_real_visitor_on_another_project_is_not_alerted(tmp_path, monkeypatch):
    """VARIETY, NOT VOLUME. One address missing the same stale link many times is a person; two
    real visitors were nearly blocked on 10 Aug for exactly this."""
    now = int(time.time())
    # THE FIRST VERSION OF THIS FIXTURE PROVED NOTHING. It used /app, which is not probe-shaped
    # at all, so it never reached the variety threshold and lowering that threshold to 1 changed
    # nothing. To test a threshold the fixture has to actually be counted BY it: one probe-shaped
    # path, hit many times, is a stale inbound link or one opportunistic try -- not a scan.
    rows = ([{"ts": now - 5, "evt": "http", "service": "jhw-web", "ip": "8.8.8.8", "path": "/.env"}
             for _ in range(60)] +
            [{"ts": now - 5, "evt": "http", "service": "jhw-web", "ip": "8.8.8.8", "path": "/app"}
             for _ in range(200)])
    _setup(monkeypatch, tmp_path, rows, {})
    sent = []
    fleet.watch(0, lambda m: sent.append(m))
    assert not sent, "an ordinary visitor must never page the operator: %r" % sent[:1]


def test_the_brain_does_not_double_alert_on_cybergod_itself(tmp_path, monkeypatch):
    """colt-web already alerts on its own traffic through alerts.py. Two paths would double every
    message, and a doubled alert is how an operator learns to ignore alerts."""
    now = int(time.time())
    rows = [{"ts": now - 5, "evt": "http", "service": "colt-web", "ip": "9.9.9.9", "path": p}
            for p in ("/.env", "/wp-login.php", "/.git/config", "/phpinfo", "/vendor/x")]
    _setup(monkeypatch, tmp_path, rows, {})
    sent = []
    fleet.watch(0, lambda m: sent.append(m))
    assert not sent


def test_the_watch_advances_so_it_cannot_re_alert(tmp_path, monkeypatch):
    """An alert loop that re-reads the same lines pages forever about one scanner."""
    now = int(time.time())
    rows = [{"ts": now - 5, "evt": "http", "service": "jhw-web", "ip": "9.9.9.9", "path": p}
            for p in ("/.env", "/wp-login.php", "/.git/config", "/phpinfo")]
    _setup(monkeypatch, tmp_path, rows, {})
    sent = []
    ts = fleet.watch(0, lambda m: sent.append(m))
    assert len(sent) == 1 and ts >= now - 5
    fleet.watch(ts, lambda m: sent.append(m))
    assert len(sent) == 1, "the same lines must not alert twice"


def test_wiring_into_a_PACKAGE_uses_a_relative_import():
    """THE DEFECT THE FLEET PAGE CAUGHT ON ITS FIRST REAL RUN.

    cybergod deployed with the middleware wired and still showed `sidecar: not installed`. The
    page was right: `webapp/backend/app` has an __init__.py and every sibling is imported with
    `from . import store, assistant, brand`. My auto-wiring emitted a BARE `import perseus_client`,
    which raises ModuleNotFoundError there -- and the wrapper's `except` swallowed it, so colt-web
    ran UNGUARDED while the deploy reported success.

    CLAUDE.md already records exactly this: "app is a PACKAGE -- use `from . import telemetry`; a
    bare `import telemetry` fails at runtime and the except-swallow would hide it."
    """
    import ast
    import importlib.util
    import tempfile
    spec = importlib.util.spec_from_file_location("pcli", os.path.join(ROOT, "perseus.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    pkg = tempfile.mkdtemp()
    open(os.path.join(pkg, "__init__.py"), "w").close()
    with open(os.path.join(pkg, "main.py"), "w", encoding="utf-8") as fh:
        fh.write('from fastapi import FastAPI\napp = FastAPI(title="x")\n')
    assert m.wire_middleware(pkg)[1] == "WIRED"
    src = open(os.path.join(pkg, "main.py"), encoding="utf-8").read()
    ast.parse(src)
    assert "from . import perseus_client" in src, "a package needs a RELATIVE import"

    plain = tempfile.mkdtemp()                       # no __init__.py -> bare import is correct
    with open(os.path.join(plain, "main.py"), "w", encoding="utf-8") as fh:
        fh.write('from fastapi import FastAPI\napp = FastAPI()\n')
    m.wire_middleware(plain)
    src = open(os.path.join(plain, "main.py"), encoding="utf-8").read()
    assert "from . import" not in src and "import perseus_client" in src


def test_a_multiline_fastapi_constructor_is_found():
    """It reported 'no ASGI app found' for jobhuntwow, Klima AND jev.best, because it required the
    whole `app = FastAPI(...)` call on one line and all three span several."""
    import ast
    import importlib.util
    import tempfile
    spec = importlib.util.spec_from_file_location("pcli", os.path.join(ROOT, "perseus.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "main.py"), "w", encoding="utf-8") as fh:
        fh.write('from fastapi import FastAPI\napp = FastAPI(\n    title="x (y)",\n'
                 '    docs_url=None,\n)\n\n@app.get("/")\ndef r(): return 1\n')
    assert m.wire_middleware(d)[1] == "WIRED"
    src = open(os.path.join(d, "main.py"), encoding="utf-8").read()
    ast.parse(src)                                   # the rewritten module must still parse
    assert src.index("add_middleware") > src.index("docs_url=None"), \
        "the insert must land AFTER the whole call, not inside it"


def test_the_live_cybergod_wiring_is_a_relative_import():
    """The file that actually shipped unguarded. Assert the deployed shape, not just the generator."""
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
    i = src.index("app.add_middleware(perseus_client.Middleware)")
    block = src[max(0, i - 300):i]
    assert "from . import perseus_client" in block, \
        "app/ is a package: a bare import raises and the except-swallow hides it"


def test_a_swallowed_wiring_failure_is_printed_loudly():
    """It must never fail silently again. The whole incident is that the deploy said success while
    the control was not installed."""
    src = open(os.path.join(ROOT, "perseus.py"), encoding="utf-8").read()
    assert "PERSEUS SIDECAR NOT WIRED" in src


def test_a_project_with_its_OWN_event_volume_is_still_seen(monkeypatch, tmp_path):
    """THE BLIND SPOT WAS MINE, NOT THEIRS.

    klima writes to `polara_events` and s4biz to `s4biz_events` -- their own volumes, each with its
    own promtail. Reading only `colt_events` reported both as "no log line at all, we CANNOT SEE
    this project", which was a true statement about where I was looking and a false one about them.
    Same family as the Loki query that returned nothing because it was malformed.

    colt-web now mounts those volumes read-only and fleet reads every one it can reach.
    """
    now = int(time.time())
    shared = os.path.join(str(tmp_path), "colt.log")
    polara = os.path.join(str(tmp_path), "polara.log")
    for path, svc in ((shared, "colt-web"), (polara, "ownlog-web")):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": now - 30, "evt": "http", "service": svc,
                                 "ip": "1.1.1.1", "path": "/"}) + "\n")
    monkeypatch.setattr(fleet, "EVENTS", shared)
    monkeypatch.setattr(fleet, "EXTRA_EVENTS", [polara])
    monkeypatch.setattr(fleet, "BEAT_DIR", os.path.join(str(tmp_path), "beats"))
    by = {p["service"]: p for p in fleet.status()["projects"]}
    assert by["ownlog-web"]["state"] != "silent", \
        "a project on its own volume must not read as unseeable once we mount it"
    assert by["ownlog-web"]["requests_24h"] == 1
    assert by["colt-web"]["requests_24h"] == 1, "the shared log must still be read"


def test_an_unmounted_extra_log_is_skipped_not_fatal(monkeypatch, tmp_path):
    """A box where a project is not deployed has no such volume. The page must still render."""
    now = int(time.time())
    shared = os.path.join(str(tmp_path), "colt.log")
    with open(shared, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": now - 30, "evt": "http", "service": "colt-web",
                             "ip": "1.1.1.1", "path": "/"}) + "\n")
    monkeypatch.setattr(fleet, "EVENTS", shared)
    monkeypatch.setattr(fleet, "EXTRA_EVENTS", ["/nope/never/events.log"])
    monkeypatch.setattr(fleet, "BEAT_DIR", os.path.join(str(tmp_path), "beats"))
    assert fleet.status()["projects"]


def test_the_service_names_match_what_each_project_actually_stamps():
    """jev-api is the CONTAINER; it stamps `service=jev-web`. Looking for the container name is why
    a project with lines in the log read as unseeable. The list must hold the STAMPED value."""
    svcs = {p["service"] for p in fleet.PROJECTS}
    # REWRITTEN 6 Dec 2026, reasoning kept above: jev.best (the case that taught it) is retired and
    # gone from the list. The rule outlives it - no CONTAINER name may stand in for a stamped one.
    assert "jev-api" not in svcs and "jev-web" not in svcs
    assert all(not s.endswith("-api") for s in svcs), svcs


def test_cybergods_deploy_never_depends_on_a_sibling_project():
    """THE STAGING GATE CAUGHT THIS AND PRODUCTION WAS NEVER TOUCHED.

        external volume "klima-shop_polara_events" not found
        [X] remote deploy failed ... STAGING GATE: NO-GO

    I mounted klima's and s4biz's event volumes into colt-web with `external: true` so the Fleet
    page could read them. Two defects in one change:
      1. I GUESSED the compose project prefix. This repository already records that lesson from
         dbbackup -- compose prefixes volume names with the project name, and the only honest way
         to know one is to ASK docker. I quoted that rule in the commit that broke it.
      2. Far worse: `external: true` makes colt-web UNDEPLOYABLE anywhere the volume is absent.
         Staging does not run Klima, so cybergod's own deploy required a sibling to exist.

    A STATUS PAGE IS NEVER WORTH COUPLING A DEPLOY. The page reports `elsewhere` instead, and
    `python fleet.py` reads every project's own log over ssh, where no coupling is needed.
    """
    src = open(os.path.join(ROOT, "docker-compose.web.yml"), encoding="utf-8").read()
    for vol in ("polara_events", "s4biz_events"):
        assert vol not in src, \
            "colt-web must not require %s: a missing sibling volume blocks its own deploy" % vol


def test_a_project_that_keeps_its_own_log_is_ELSEWHERE_not_blind(monkeypatch, tmp_path):
    """Collapsing this into SILENT would repeat the error the page exists to prevent: reporting
    where WE looked as a fact about THEM. klima and s4biz write to their own event volumes."""
    _with_probe(monkeypatch, fleet)
    now = int(time.time())
    _setup(monkeypatch, tmp_path,
           [{"ts": now - 30, "evt": "http", "service": "colt-web", "ip": "1.1.1.1", "path": "/"}],
           {})
    monkeypatch.setattr(fleet, "EXTRA_EVENTS", [])
    st = fleet.status()
    by = {p["service"]: p for p in st["projects"]}
    for svc in ("ownlog-web", "s4biz-web"):
        assert by[svc]["state"] == "elsewhere", by[svc]
        assert "own event volume" in by[svc]["why"]
        assert "fleet.py" in by[svc]["why"], "it must say how to actually read them"
        assert "BLIND" not in by[svc]["why"]
    assert st["elsewhere"] == 2
    # probe.example writes to the SHARED volume, so its absence really is blindness.
    assert by["probe-web"]["state"] == "silent"


# ------------------------------------------------------- the namespace-package trap (2026-09-07)
# `__init__.py` ALONE IS THE WRONG DISCRIMINATOR. jobhuntwow's backend/app has none and is still a
# package: Python 3 namespace packages make `from . import x` work, and serve.py imports it as
# `app.main`. The old heuristic emitted a bare import there, which cannot resolve from /app, so the
# wrapper's except would have swallowed it and a project taking ~6000 attacks a day would have
# stayed UNGUARDED while the deploy reported success -- the same shape that left cybergod bare.

def _perseus_script():
    """NOTE: `import perseus` gets the perseus/ PACKAGE, not the root perseus.py SCRIPT -- the repo
    has both and the package wins. Load the script by path or every assertion below silently
    measures the wrong module."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "perseus_script", os.path.join(ROOT, "perseus.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _wire(tmp_path, main_src, init=False):
    perseus = _perseus_script()
    d = tmp_path / "app"
    d.mkdir()
    if init:
        (d / "__init__.py").write_text("", encoding="utf-8")
    (d / "main.py").write_text(main_src, encoding="utf-8")
    perseus.wire_middleware(str(d))
    return (d / "main.py").read_text(encoding="utf-8")


def test_a_namespace_package_gets_the_relative_import(tmp_path):
    """No __init__.py, but it imports its siblings relatively -- that is a package by construction."""
    out = _wire(tmp_path, "from . import store\napp = FastAPI(\n    title='x',\n)\n")
    assert "from . import perseus_client" in out
    assert "\n    import perseus_client\n" not in out


def test_a_genuinely_flat_module_dir_keeps_the_bare_import(tmp_path):
    """jev.best's webapp is a flat directory on sys.path; a relative import would fail there."""
    out = _wire(tmp_path, "import os\napp = FastAPI()\n")
    assert "\n    import perseus_client\n" in out
    assert "from . import perseus_client" not in out


def test_the_emitted_import_actually_resolves_in_the_real_layout(tmp_path):
    """STRING MATCHING IS NOT PROOF. Reproduce jobhuntwow's container layout -- WORKDIR /app, the
    package at /app/app, the sidecar at /app/app/perseus_client.py, entered via `app.main` -- and
    RUN it. The bare form raises ModuleNotFoundError here; that is the whole defect."""
    import subprocess
    root = tmp_path / "root"
    (root / "app").mkdir(parents=True)
    (root / "app" / "perseus_client.py").write_text("Middleware = object\n", encoding="utf-8")
    (root / "app" / "main.py").write_text(
        "from . import perseus_client\napp = perseus_client.Middleware\n", encoding="utf-8")
    (root / "serve.py").write_text("from app import main\nprint('IMPORTED OK')\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "serve.py"], cwd=str(root),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0 and "IMPORTED OK" in (r.stdout or ""), \
        "the relative form must resolve in the real layout: %s" % (r.stderr or "")[-300:]

    # ...and prove the OLD form genuinely fails, or the test above proves nothing.
    (root / "app" / "main.py").write_text(
        "import perseus_client\napp = perseus_client.Middleware\n", encoding="utf-8")
    r2 = subprocess.run([sys.executable, "serve.py"], cwd=str(root),
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r2.returncode != 0 and "ModuleNotFoundError" in (r2.stderr or ""), \
        "the bare form must FAIL here, otherwise this fixture is not reproducing the defect"


def test_every_project_carries_the_import_form_its_own_layout_needs():
    """The five real projects, checked against the rule rather than against a remembered answer."""
    perseus = _perseus_script()
    for d, _name in perseus.CLIENT_TARGETS:   # (dir, filename) tuples, not strings
        p = os.path.join(d, "main.py")
        if not os.path.exists(p):
            continue
        s = open(p, encoding="utf-8").read()
        if "perseus_client" not in s:
            continue
        pkg = (os.path.exists(os.path.join(d, "__init__.py"))
               or re.search(r"^\s*from\s+\.\s*import\s|^\s*from\s+\.\w", s, re.M) is not None)
        want = "from . import perseus_client" if pkg else "import perseus_client"
        got = re.search(r"^\s*(from \. import perseus_client|import perseus_client)$", s, re.M)
        assert got and got.group(1) == want, \
            "%s is wired as %r but its layout needs %r" % (d, got and got.group(1), want)


# --------------------------------------------------------------- the fleet rollout (2026-09-07)
# The sidecar was wired into five repos and running in one container. `--rollout` deploys the other
# four through their OWN orchestrators, because reimplementing a project's deploy is the "two homes
# for one job" defect, and their ship.py already owns their tests, staging gate and commit.

def test_the_rollout_deploys_cybergod_too_and_deploys_it_last():
    """DOCTRINE CORRECTED 2026-09-10, and the old reasoning is kept because deleting it loses why.

    This test used to read `test_the_rollout_never_deploys_cybergod_into_itself` and assert that
    cybergod's repo was ABSENT, on the stated grounds that "including it here would recurse".
    That was false. ship.py invokes `perseus.py --clients` and `perseus.py --install-only`, never
    `--rollout`, and --install-only returns before the cycle. Nothing recursed.

    What the exclusion actually cost: the Fleet page is SERVED BY cybergod, so a rollout that
    deployed the four siblings and not cybergod could never show its own work. Two consecutive
    green rollouts left klima and s4biz reading "not installed", because the badge that fixes it
    was in the repo and not in the running container.

    The real anti-recursion property is asserted below, against ship.py, where it belongs."""
    perseus = _perseus_script()
    names = [n for n, _r, _a in perseus.ROLLOUT]
    assert any("cybergod" in n for n in names), \
        "the fleet command must also deploy the project that RENDERS the fleet page"
    assert "cybergod" in names[-1], \
        "cybergod is LAST: the page should be rebuilt after the things it describes, got %r" % names

    root = [r for n, r, _a in perseus.ROLLOUT if "cybergod" in n][0]
    assert os.path.normcase(os.path.abspath(root)) == os.path.normcase(ROOT), \
        "the cybergod entry must point at THIS repo, not a guess"


def _code_only(path):
    """The file's CODE, with every comment removed by the tokenizer rather than by a regex.

    A check that matches its own explanatory comment has failed a correct file five separate times
    in this repository. Tokenizing is exact: a `#` inside a string literal survives, a real comment
    does not."""
    import io
    import tokenize
    src = open(path, encoding="utf-8").read()
    out = []
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type != tokenize.COMMENT:
            out.append(tok.string)
    return "\n".join(out)


def test_a_fleet_inside_a_fleet_is_refused_which_is_the_real_recursion_guard(monkeypatch):
    """--rollout runs ship.py, so ship.py reaching --rollout again would be an infinite fleet deploy.
    Until 23 Dec 2026 this asserted ship.py never names --rollout, which forced a SECOND command on the
    operator. ship.py --fleet is now the one command, and the loop is closed on both of its edges: the
    rollout never passes --fleet on, and a fleet child refuses to start another."""
    import ship
    perseus = _perseus_script()
    assert not any("--fleet" in argv for _n, _r, argv in perseus.ROLLOUT)
    calls = []

    class R:
        returncode = 0
    monkeypatch.setattr(ship, "DRY", False)
    monkeypatch.setattr(ship, "GATES_OFFLINE", False)
    monkeypatch.setattr(ship.subprocess, "run", lambda cmd, **k: calls.append((cmd, k)) or R)
    monkeypatch.delenv(ship.FLEET_ENV, raising=False)
    assert ship.do_fleet() == 0 and calls[0][0][-1] == "--rollout"
    assert calls[0][1]["env"][ship.FLEET_ENV] == "1", "the children must know they are in a fleet"
    monkeypatch.setenv(ship.FLEET_ENV, "1")
    assert ship.do_fleet() == 2 and len(calls) == 1, "refused, and nothing started"
    src = _code_only(os.path.join(ROOT, "ship.py"))
    assert "--install-only" in src, "ship.py still has to install the hub"


def test_every_rollout_entry_calls_that_project_s_real_orchestrator():
    """A verb this repo invented is a rollout that dies on its own launcher."""
    perseus = _perseus_script()
    for name, root, argv in perseus.ROLLOUT:
        if not os.path.isdir(root):
            continue                       # not checked out on this machine; --rollout says so
        assert os.path.exists(os.path.join(root, argv[0])), \
            "%s: %s does not exist" % (name, argv[0])


def test_one_failing_project_does_not_abandon_the_rest(tmp_path, monkeypatch, capsys):
    """These are independent products. A broken build in one must not leave the others unguarded."""
    perseus = _perseus_script()
    for n in ("a", "b", "c"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "ship.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(perseus, "ROLLOUT", [
        ("a", str(tmp_path / "a"), ["ship.py"]),
        ("b", str(tmp_path / "b"), ["ship.py"]),          # this one fails
        ("c", str(tmp_path / "c"), ["ship.py"]),
    ])
    seen = []

    class _R:
        def __init__(self, rc): self.returncode = rc

    def fake_run(argv, cwd=None, **kw):
        seen.append(os.path.basename(cwd))
        return _R(1 if cwd.endswith("b") else 0)

    monkeypatch.setattr(perseus.subprocess, "run", fake_run)
    monkeypatch.setattr(perseus, "ssh_script", lambda *a, **k: ("END", "", 0))
    rc = perseus.cmd_rollout()
    assert seen == ["a", "b", "c"], "the loop stopped early: %r" % (seen,)
    assert rc == 1, "a failed project must be reflected in the exit code"
    out = capsys.readouterr().out
    # THE OUTCOME, NOT THE PADDING. The first version matched "FAILED   b" with the exact three
    # spaces the summary happened to use, so widening the column to fit a fourth outcome
    # ("NEEDS A LOOK") turned a correct change red. Defect class 4: assert the property.
    import re as _re
    for want, proj in (("FAILED", "b"), ("OK", "a"), ("OK", "c")):
        assert _re.search(r"^\s*%s\s+%s\s*$" % (want, proj), out, _re.M), \
            "the summary does not report %s as %s:\n%s" % (proj, want, out)


def test_a_project_that_is_not_on_this_machine_is_skipped_not_crashed(tmp_path, monkeypatch, capsys):
    perseus = _perseus_script()
    monkeypatch.setattr(perseus, "ROLLOUT", [("ghost", str(tmp_path / "nope"), ["ship.py"])])
    monkeypatch.setattr(perseus, "ssh_script", lambda *a, **k: ("END", "", 0))
    called = []
    monkeypatch.setattr(perseus.subprocess, "run", lambda *a, **k: called.append(1))
    assert perseus.cmd_rollout() == 0, "a missing checkout is not a failure"
    assert not called, "nothing may be executed for a project that is not here"
    import re as _re
    assert _re.search(r"^\s*SKIPPED\s+ghost\s*$", capsys.readouterr().out, _re.M), \
        "a project that is not on this machine must be reported as SKIPPED, by name"


def test_the_rollout_proves_itself_from_the_heartbeat(tmp_path, monkeypatch, capsys):
    """A deploy returning 0 says the build worked. Only a beat says the middleware is RUNNING."""
    perseus = _perseus_script()
    monkeypatch.setattr(perseus, "ROLLOUT", [])
    asked = {}

    def fake_ssh(script, **kw):
        asked["script"] = script
        return ("  jhw-web  09:12:00Z\n  jev-web  09:12:01Z\nEND", "", 0)

    monkeypatch.setattr(perseus, "ssh_script", fake_ssh)
    perseus.cmd_rollout()
    out = capsys.readouterr().out
    assert "perseus_beats" in asked["script"], "it must read the real heartbeat directory"
    assert "jhw-web" in out and "jev-web" in out
    # ...and it must not silently imply klima/s4biz are broken: they write elsewhere by design.
    low = out.lower()
    assert "own event volumes" in low and "fleet.py" in low


def test_no_retired_project_is_one_command_away_from_coming_back():
    """REWRITTEN 6 Dec 2026 (was test_jev_rebuilds_the_container_that_actually_holds_the_middleware).

    That test pinned jev.best's two rollout steps - `jev.py deploy` AND `jev.py api` - because
    deploy alone rebuilt the container without the sidecar and the Fleet page kept reading 'not
    installed' after a green run. The lesson stands: read the compose file, not the name.

    But jev.best was RETIRED on 19 Nov and still sat in ROLLOUT, so `perseus.py --rollout` would have
    rebuilt and restarted it - including a public, unmetered /api/chat on the shared inference key.
    The property now: nothing in estate.RETIRED is a rollout target. DERIVED from estate.py, so
    retiring a site there is enough to make this test demand it leaves the rollout too.
    """
    import estate
    perseus = _perseus_script()
    retired = {h for h in estate.RETIRED if not h.startswith("www.")}
    # klimaanlage-preise.de was a named exception here for one ship, until the operator decided
    # it goes too (6 Dec 2026). There are no exceptions now.
    in_rollout = {n.split(" (")[0] for n, _r, _a in perseus.ROLLOUT}
    resurrectable = retired & in_rollout
    assert not resurrectable, ("retired project(s) still in perseus.ROLLOUT: %s"
                               % sorted(resurrectable))
    assert not any(n.startswith(("jev.best", "klimaanlage")) for n in in_rollout)

def test_the_heartbeat_directory_is_created_writable_for_non_root_containers():
    """jobhuntwow and s4biz run as uid 10001; os.makedirs() in a root-owned 0755 directory on the
    shared volume raises PermissionError. The installer runs as root, so it creates it 1777."""
    perseus = _perseus_script()
    script = perseus.install_script("Zm9v")
    src = re.sub(r"#.*", "", script)          # our own comments must not satisfy this
    assert "perseus_beats" in src and "1777" in src,         "the beats directory must be created world-writable by the root installer"


def test_a_beat_that_cannot_be_written_says_so_instead_of_vanishing(tmp_path, monkeypatch, capsys):
    """A swallowed heartbeat failure is indistinguishable from 'never deployed' -- which is exactly
    what the Fleet page showed for jobhuntwow after a perfect deploy."""
    import importlib
    monkeypatch.setenv("PERSEUS_BEATS", str(tmp_path / "afile" / "beats"))
    (tmp_path / "afile").write_text("not a directory", encoding="utf-8")
    from perseus import client as pc
    importlib.reload(pc)
    pc._CACHE["beat"] = 0
    pc._beat(1)
    out = capsys.readouterr().out
    assert "perseus_beat_unwritable" in out, "the failure must be announced once"
    pc._CACHE["beat"] = 0
    pc._beat(1)
    assert out.count("perseus_beat_unwritable") == 1, "once, not once per request"


def test_the_rollout_installs_the_heartbeat_directory_before_it_deploys():
    """The rollout ENDS by reading the beats directory; the installer is what creates it 1777 so a
    container running as uid 10001 can write. Skipping the install made the rollout verify itself
    against a directory that did not exist -- a check measuring the absence of its own precondition.
    """
    perseus = _perseus_script()
    src = re.sub(r"#.*", "", inspect_source(perseus))
    branch = src[src.index("if a.rollout:"):src.index("return cmd_rollout()")]
    assert "install_script" in branch and "ssh_script" in branch, \
        "the rollout must install the hub (and the beats dir) before deploying"


def inspect_source(mod):
    import inspect as _i
    return _i.getsource(mod)


def test_no_retired_site_is_a_row_on_either_fleet_page():
    """6 Dec 2026: jev.best and klimaanlage-preise.de were retired on 19 Nov and still had rows on
    both fleet pages, where a dead project reads as an outage. DERIVED from estate.RETIRED, so a
    site retired there must leave both lists too."""
    import importlib.util
    import estate
    spec = importlib.util.spec_from_file_location("fleetcli_r", os.path.join(ROOT, "fleet.py"))
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    retired = set(estate.RETIRED)
    committed = [p for p in fleet.PROJECTS if p.get("key") != "ownlog-web"]   # the test stand-in
    assert not retired & {p["name"] for p in committed}, committed
    assert not retired & {name for _s, name in cli.PROJECTS}, cli.PROJECTS
