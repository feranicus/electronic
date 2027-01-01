"""The CMDB that renews itself (deploy/estate/cmdb.py on the server and in the release, webapp/backend/app/cmdb.py in the web app). Everything invented."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import importlib.util  # noqa: E402

_s = importlib.util.spec_from_file_location("estate_cmdb", os.path.join(ROOT, "deploy", "estate", "cmdb.py"))
E = importlib.util.module_from_spec(_s)
_s.loader.exec_module(E)
NOW = 1_800_000_000


@pytest.fixture
def W(tmp_path, monkeypatch):
    from app import cmdb
    monkeypatch.setattr(cmdb, "DATA_DIR", str(tmp_path))
    return cmdb


def inspect(name="colt-web", image="acme/web:1.2", ip="127.0.0.1", mem=512 << 20, project="colt-stack"):
    return {"Name": "/" + name, "Image": "sha256:0123456789abcdef", "Config": {"Image": image, "Env": ["API_KEY=never-shown", "HOME=/x"], "Labels": {"com.docker.compose.project": project, "org.opencontainers.image.version": "1.2"}},
            "HostConfig": {"Memory": mem, "PortBindings": {"8000/tcp": [{"HostIp": ip, "HostPort": "8090"}]}, "RestartPolicy": {"Name": "always"}}, "NetworkSettings": {"Networks": {"net_a": {}}}, "Mounts": [{"Type": "volume", "Name": "data_a", "Source": "/var/x"}]}


class Agent:
    """What the estate agent offers, without a server."""
    def __init__(self, boxes):
        self.boxes = boxes

    def sh(self, a, timeout=0):
        if a[:2] == ["docker", "ps"]:
            return 0, "a b", ""
        if a[:2] == ["docker", "inspect"]:
            return 0, json.dumps(self.boxes), ""
        if a[0] == "ss":
            return 0, 'tcp LISTEN 0 1 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=1,fd=3))\ntcp LISTEN 0 1 127.0.0.1:8090 0.0.0.0:*\n', ""
        if a[0] == "systemctl":
            return 1, "", ""
        return 0, "box", ""
    host = staticmethod(lambda: {"disk_free_gb": 10, "disk_total_gb": 80})
    backups = staticmethod(lambda: [{"what": "crm", "age_h": 90, "mb": 1}])
    droplets = staticmethod(lambda t: [{"droplet": "twin", "active": 1}])
    do_token = staticmethod(lambda: "")
    sites = staticmethod(lambda cfg: [{"site": "herkos.example", "up": 1, "tls_days": 60}])

    def containers(self):
        return [{"name": b["Name"][1:], "project": b["Config"]["Labels"]["com.docker.compose.project"], "up": 1} for b in self.boxes]


def live(*boxes):
    d = E.live_facts(Agent(list(boxes) or [inspect()]), {})
    return dict(d, ts=NOW, proxied={"herkos.example": "colt-web"})


CODE = {"ts": NOW, "commit": "abc", "timers": [{"name": "patchwatch", "when": "daily", "where": "x"}], "models": [{"name": "m-1"}], "workflows": [{"name": "ci.yml", "title": "CI", "cron": [], "secrets": ["DEPLOY_KEY"]}], "services": [{"name": "api.acme.example", "where": ["a.py"]}],
        "packages": [{"name": "requests", "version": "2.1", "kind": "pypi", "where": "a"}, {"name": "requests", "version": "2.2", "kind": "pypi", "where": "b"}, {"name": "@x/y", "version": "1.0", "kind": "npm", "where": "c"}]}


def test_the_server_half_holds_names_and_never_a_value():
    d = live()
    assert "never-shown" not in json.dumps(d) and d["containers"][0]["secrets"] == ["API_KEY"] and d["containers"][0]["ports"] == ["127.0.0.1:8090"]
    assert [x["port"] for x in d["listeners"]] == ["22"], "what listens only inside is not open"
    assert d["blind"] == ["timers: OSError"] and "timers" not in d, "a blind sensor is named and is not an empty list"


def test_the_proxy_says_which_container_serves_a_site():
    t = "a.example, www.a.example {\n  encode gzip\n  handle /x {\n    reverse_proxy app-one:8000\n  }\n  reverse_proxy other:1\n}\n# b.example {\nb.example {\n  reverse_proxy http://two:3000 {\n    header_up X 1\n  }\n}\n"
    assert E.proxied([t]) == {"a.example": "app-one", "www.a.example": "app-one", "b.example": "two"}


def test_things_hang_together(W):
    i = W.join(CODE, live())
    assert ["container:colt-web", "served by"] in i["site:herkos.example"]["to"] and i["site:herkos.example"]["owner"] == "Herkos"
    how = {h for _t, h in i["container:colt-web"]["to"]}
    assert how == {"made from", "runs on", "in", "stores in", "holds"}
    assert i["package:pypi requests"]["facts"]["versions"] == ["2.1", "2.2"] and "workflow:ci.yml" in i and ["key:DEPLOY_KEY", "uses"] in i["workflow:ci.yml"]["to"]


def test_gaps_are_proven_by_both_halves(W):
    bad = inspect("stray", "acme/stray", "0.0.0.0", 0, "unknown-stack")
    d = live(inspect(), bad)
    g = W.gaps(W.join(CODE, d), CODE, d, NOW)
    said = {(i.split(":", 1)[1], w.split(":")[0].split(" and has")[0]) for i, w in g}
    assert ("stray", "open to the internet") in said and ("stray", "no memory limit") in said and ("stray", "runs, but stands in no code") in said and ("acme/stray", "no fixed version") in said
    assert ("crm", "last backup is 3 days old") in said and ("pypi requests", "two versions at once") in said
    assert not [x for x in g if x[0].startswith("container:colt-web")] and not [x for x in g if x[0].startswith("timer:")], "timers were not measured: nothing is said about them"
    old = dict(d, ts=NOW - 9 * 86400)
    assert not [x for x in W.gaps(W.join(CODE, old), CODE, old, NOW) if x[0].startswith("container:")], "an old half proves nothing"


def test_the_file_is_valid_cyclonedx_and_every_reference_exists(W):
    b = W.cyclonedx(W.join(CODE, live()), NOW)
    refs = {c["bom-ref"] for c in b["components"] + b["services"]}
    assert b["bomFormat"] == "CycloneDX" and b["specVersion"] == "1.6" and len(refs) == len(b["components"]) + len(b["services"])
    assert all(d["ref"] in refs and set(d["dependsOn"]) <= refs for d in b["dependencies"])
    assert {c["type"] for c in b["components"]} <= {"device", "container", "library", "machine-learning-model", "application", "data"}
    assert next(c for c in b["components"] if c["name"] == "@x/y")["purl"] == "pkg:npm/%40x/y@1.0"
    import re
    assert re.fullmatch(r"urn:uuid:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-8[0-9a-f]{3}-[0-9a-f]{12}", b["serialNumber"])


def put(W, name, d):
    with open(os.path.join(W.folder(), name), "w", encoding="utf-8") as fh:
        json.dump(d, fh)


def test_the_graph_runs_compares_and_tells_important_news_once(W):
    mails, asked = [], []

    def ask(p):
        asked.append(p)
        return 'x {"container:colt-web": "The web app.", "container:invented": "No."} y'
    go = lambda d, t: (put(W, "code.json", CODE), put(W, "live.json", dict(d, ts=t, blind=[])), W.run(ask=ask, send=lambda *a: mails.append(a), now=t))[2]      # noqa: E731
    s = go(live(), NOW)
    assert s["diff"]["new"] == [] and mails == [], "the first list is the start, not news"
    page = open(os.path.join(W.folder(), "cmdb.html"), encoding="utf-8").read()
    assert "The web app." in page and "written by a model" in page and "invented" not in page and "<script" not in page
    d = live(inspect(), inspect("stray", "acme/stray:1", "0.0.0.0", 1 << 20, "unknown-stack"))
    s = go(d, NOW + 86400)
    assert "container:stray" in s["diff"]["new"] and len(mails) == 1 and "stray" in mails[0][1]
    s = go(d, NOW + 2 * 86400)
    assert s["diff"]["new"] == [] and len(mails) == 1 and "container:colt-web" not in asked[-1], "told once, described once"


def test_a_blind_day_is_not_everything_is_gone(W):
    put(W, "code.json", CODE)
    put(W, "live.json", dict(live(), blind=[]))
    W.run(ask=lambda p: "", send=lambda *a: None, now=NOW)
    put(W, "live.json", {"ts": NOW + 86400, "blind": ["containers: OSError"]})
    s = W.run(ask=lambda p: 1 / 0, send=lambda *a: pytest.fail("a mail about a blind day"), now=NOW + 86400)
    assert s["diff"]["gone"] == [] and "containers: OSError" in open(os.path.join(W.folder(), "cmdb.html"), encoding="utf-8").read()
    put(W, "live.json", dict(live(), ts=NOW + 2 * 86400, blind=[]))
    assert W.run(ask=lambda p: "", send=lambda *a: None, now=NOW + 2 * 86400)["diff"]["new"] == [], "yesterday means the last good day"


def test_due_once_a_day_and_after_a_release(W):
    assert W.due(NOW) is False, "nothing to read yet"
    put(W, "code.json", CODE)
    assert W.due() is True
    W.run(ask=lambda p: "", send=lambda *a: None)
    f = os.path.join(W.folder(), "code.json")
    os.utime(f, (1, 1))
    assert W.due() is False
    os.utime(f, (4e9, 4e9))
    assert W.due() is True


def test_our_own_code_is_read_and_the_road_is_wired():
    import import_dashboard as I
    c = I.code_half(now=NOW)
    assert len(c["packages"]) > 25 and {"pypi", "npm"} == {p["kind"] for p in c["packages"]} and all(p["version"] for p in c["packages"] if p["kind"] == "pypi")
    assert {"pipeline.yml", "ci.yml"} <= {w["name"] for w in c["workflows"]} and c["models"] and {"herkos.net"} <= {s["name"] for s in c["sites"]} and {"patchwatch", "estate"} <= {t["name"] for t in c["timers"]}
    s = I.script()
    assert "/opt/estate/cmdb.py" in s and "/opt/estate/code.json" in s
    read = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()                     # noqa: E731
    assert "take(\"cmdb\"" in read("deploy", "estate", "agent.py") and "cmdb.start()" in read("webapp", "backend", "app", "main.py") and "pull_cmdb(SSH" in read("deploy", "estate", "report.py")
    route = read("webapp", "backend", "app", "main.py").split("def admin_cmdb", 1)[1][:400]
    assert "_require_admin(request)" in route
