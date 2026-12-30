"""The stored-only run for a company under attack. Invented hosts (documentation addresses), no network, no key."""
import datetime
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENG = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
sys.path.insert(0, ENG)
import entry_point as E  # noqa: E402
import kev  # noqa: E402

AT = datetime.datetime(2026, 12, 17, 8, tzinfo=datetime.timezone.utc)
NOW = datetime.datetime(2026, 12, 30, 9, tzinfo=datetime.timezone.utc)


@pytest.fixture(autouse=True)
def lists(monkeypatch, tmp_path):
    monkeypatch.setenv("RADAR_CACHE", str(tmp_path / "none.json"))
    monkeypatch.setattr(E.ipaddress.IPv4Network, "is_global", True)          # documentation addresses are not "global"
    rows = [("CVE-2026-145717", "F5", "BIG-IP APM", "2026-12-09"), ("CVE-2026-131524", "Cisco", "Secure Firewall Adaptive Security Appliance (ASA) Software", "2026-12-16"),
            ("CVE-2026-100001", "Ivanti", "Endpoint Manager Mobile (EPMM)", "2026-07-01")]
    monkeypatch.setattr(kev, "load", lambda *a, **k: {"date": "", "cves": {c: {"cveID": c, "vendorProject": v, "product": p, "dateAdded": d} for c, v, p, d in rows}})


def rec(day, port=443, **kw):
    return dict({"port": port, "transport": "tcp", "timestamp": day + "T07:38:00.123456"}, **kw)


def world(hosts, code=200):
    def get(path, q):
        assert q == {"history": "true"}
        ip = path.rsplit("/", 1)[1]
        if code != 200:
            return code, {}
        return (200, {"ip_str": ip, "data": hosts[ip]}) if ip in hosts else (404, {})
    return get


def days(first, n, step=3):
    d = datetime.date.fromisoformat(first)
    return [str(d + datetime.timedelta(days=i * step)) for i in range(n)]


F5 = {"http": {"title": "BIG-IP logout page"}}


def test_the_door_under_attack_comes_first_and_the_invisible_ones_are_always_there():
    d = E.run(AT.isoformat(), ["192.0.2.10", "192.0.2.11", "192.0.2.12"], world({
        "192.0.2.10": [rec(x, **F5) for x in days("2026-10-01", 30)], "192.0.2.11": [rec(x, port=3389) for x in days("2026-10-01", 30)],
        "192.0.2.12": [rec(x, product="nginx") for x in days("2026-10-01", 30)]}), NOW)
    assert [x["product"] for x in d["doors"]] == ["F5 BIG-IP", "Remote Desktop", "Stolen, valid accounts", "A supplier or subsidiary with access"]
    f5 = d["doors"][0]
    assert f5["tier"] == "check first" and f5["points"] == {"exposed": 3, "reach": 2, "attacked": 3, "condition": 0} and f5["flaw"] == "CVE-2026-145717"
    text = json.dumps(d).lower()
    assert "%" not in text and "was the entry point" not in text and "version not visible" in text
    assert d["coverage"]["ok"] == 3 and not d["notes"]


def test_a_door_without_a_counter_argument_is_refused():
    with pytest.raises(ValueError):
        E.rank([{"product": "x", "host": "h", "flaw": "", "owner": "o", "evidence": ["e"], "against": "", "proves": "p", "clears": "c", "sum": 1, "points": {}}])


def test_an_old_flaw_loses_a_point_and_says_why():
    d = E.run(AT.isoformat(), ["192.0.2.10"], world({"192.0.2.10": [rec(x, http={"title": "x", "html": "<a href=/mifs/>"}) for x in days("2026-10-01", 26)]}), NOW)
    assert d["doors"][0]["points"]["against"] == -1 and "may have been installed" in d["doors"][0]["against"] and d["doors"][0]["points"]["reach"] == 3


def test_what_came_after_the_incident_is_no_door():
    d = E.run(AT.isoformat(), ["192.0.2.10"], world({"192.0.2.10": [rec("2026-12-20", **F5)]}), NOW)
    assert [x["tier"] for x in d["doors"]] == ["always check"] * 2


def test_silence_needs_ten_records_and_its_own_gap():
    t = [datetime.datetime(2026, 11, 1, tzinfo=E.UTC) + datetime.timedelta(days=2 * i) for i in range(10)]
    assert E.silence(t[:9], NOW)["label"] == "too few records"
    assert E.silence(t, t[-1] + datetime.timedelta(days=3))["label"] == "hint" and E.silence(t, t[-1] + datetime.timedelta(days=4))["label"] == "clear"


def test_a_server_that_went_silent_and_a_pause_of_the_source():
    quiet = [rec(x, **F5) for x in days("2026-10-01", 27)][:27]                 # last seen 2026-12-18
    d = E.run(AT.isoformat(), ["192.0.2.10"], world({"192.0.2.10": quiet}), NOW)
    assert d["doors"][0]["points"]["change"] == 1 and "stopped answering Shodan" in " ".join(d["doors"][0]["evidence"])
    ips = ["192.0.2.%d" % i for i in range(10, 15)]
    d = E.run(AT.isoformat(), ips, world({i: quiet for i in ips}), NOW)
    assert "pause of Shodan" in d["notes"][0] and "change" not in d["doors"][0]["points"] and len(d["doors"][0]["hosts"]) == 5


def test_refused_is_not_checked_never_empty():
    d = E.run(AT.isoformat(), ["192.0.2.0/28"], world({}, code=403), NOW)
    assert d["coverage"]["refused"] == 3 and d["coverage"]["empty"] == 0 and any("NOT CHECKED" in n for n in d["notes"])


def test_allowed_is_not_loaded():
    a = rec("2026-12-10", data="HTTP/1.1 200 OK\r\nContent-Security-Policy: script-src 'self' cdn.polyfill.io\r\n", http={"title": "x", "html": "<p>"}, ip_str="192.0.2.1")
    b = rec("2026-12-10", http={"title": "x", "html": "<script src='https://cdn.bootcss.com/a.js'>"}, ip_str="192.0.2.2")
    s = E.scripts([a, b])
    assert "allows scripts from polyfill.io" in s[0] and "loads scripts from bootcss.com" in s[1] and all("no way into the server" in x for x in s)


@pytest.mark.parametrize("bad", [[], ["2001:db8::/64"], ["10.0.0.0/8"], ["nonsense"]])
def test_the_scope_is_typed_by_a_person(bad):
    with pytest.raises(ValueError):
        E.run(AT.isoformat(), bad, world({}), NOW)


CODE = r"""
import sys, socket, json
sys.path.insert(0, %r)
import egress
egress.arm(hosts={"api.shodan.io"}, resolve=lambda h: [(2, 1, 6, "", ("192.0.2.200", 443))])
tries = {
  "lookup": lambda: socket.getaddrinfo("www.acme.example", 443), "lookup2": lambda: socket.gethostbyname("www.acme.example"),
  "connect": lambda: socket.create_connection(("192.0.2.7", 443), 1), "icon": lambda: __import__("urllib.request").request.urlopen("https://www.acme.example/favicon.ico", timeout=1),
  "child": lambda: __import__("subprocess").run(["true"]), "system": lambda: __import__("os").system("true")}
out = {}
for k, f in tries.items():
    try: f(); out[k] = "went out"
    except egress.EgressBlocked: out[k] = "refused"
    except Exception as e: out[k] = "refused" if "stored-only" in str(e) else type(e).__name__
out["provider"] = socket.getaddrinfo("api.shodan.io", 443)[0][4][0]
print(json.dumps([out, egress.receipt()]))
"""


def test_nothing_leaves_but_to_the_provider():
    r = subprocess.run([sys.executable, "-c", CODE % ENG], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    out, receipt = json.loads(r.stdout.strip().splitlines()[-1])
    assert out.pop("provider") == "192.0.2.200" and set(out.values()) == {"refused"}, out
    assert receipt["contacted"] == ["api.shodan.io"] and len(receipt["blocked"]) >= 6


def test_the_run_closes_the_door_before_it_reads_anything():
    import ast
    src = open(os.path.join(ENG, "entry_point.py"), encoding="utf-8").read()
    main = next(ast.get_source_segment(src, n) for n in ast.parse(src).body if getattr(n, "name", "") == "main")
    assert main.index("egress.arm()") < main.index("run(opt[") and "shodan/scan" not in src
    for f in ("run_assessment.py", "shodan_recon.py"):
        assert "import egress" not in open(os.path.join(ENG, f), encoding="utf-8").read(), "a normal run is not armed"
