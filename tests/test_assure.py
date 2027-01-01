"""The shoemaker's own shoes: good practice in our repositories, and the road to ISO 27001. Invented data, no network."""
import csv
import io
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "deploy", "estate")):
    if p not in sys.path:
        sys.path.insert(0, p)
import practices as P  # noqa: E402

NOW = 1798800000.0
GOOD = {
    ".github/workflows/a.yml": "name: a\npermissions:\n  contents: read\njobs:\n  x:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@%s # v4\n        with: { persist-credentials: false }\n      - env:\n          T: ${{ github.event.inputs.t }}\n        run: |\n          echo \"$T\"\n          zizmor .\n" % ("a" * 40),
    ".github/dependabot.yml": 'updates:\n  - package-ecosystem: "pip"\n    cooldown: { default-days: 7 }\n  - package-ecosystem: "github-actions"\n  - package-ecosystem: "docker"\n',
    "requirements.txt": "requests==2.0 --hash=sha256:aa\n", "Dockerfile": "FROM python:3.12@sha256:%s AS b\nFROM b\nUSER app\n" % ("b" * 64),
    "docker-compose.yml": "services:\n  web:\n    mem_limit: 1g\n    cap_drop: [ALL]\n    security_opt: [no-new-privileges:true]\nvolumes:\n  x: {}\n"}


def of(files):
    return {r["id"]: r["ok"] for r in P.measure(files)}


def test_a_good_repository_passes():
    r = of(GOOD)
    for i in ("actions_pinned", "token_small", "token_not_left", "no_injection", "zizmor", "cooldown", "updates", "pins", "hashes", "not_root", "base_fixed", "memory_wall", "few_rights", "no_new_rights"):
        assert r[i] is True, i


@pytest.mark.parametrize("i,path,old,new", [
    ("actions_pinned", ".github/workflows/a.yml", "@" + "a" * 40, "@v4"), ("token_small", ".github/workflows/a.yml", "permissions:\n  contents: read\n", ""), ("token_not_left", ".github/workflows/a.yml", "persist-credentials: false", "fetch-depth: 0"),
    ("no_injection", ".github/workflows/a.yml", 'echo "$T"', 'echo "${{ github.event.inputs.t }}"'), ("zizmor", ".github/workflows/a.yml", "zizmor .", "# zizmor ."), ("cooldown", ".github/dependabot.yml", "cooldown", "# cooldown"), ("updates", ".github/dependabot.yml", '"docker"', '"gomod"'),
    ("pins", "requirements.txt", "==", ">="), ("hashes", "requirements.txt", "--hash=sha256:aa", ""), ("not_root", "Dockerfile", "USER app", "USER root"), ("base_fixed", "Dockerfile", "@sha256:" + "b" * 64, ""), ("memory_wall", "docker-compose.yml", "mem_limit: 1g", "image: x"),
    ("few_rights", "docker-compose.yml", "cap_drop", "cap_add"), ("no_new_rights", "docker-compose.yml", "no-new-privileges", "seccomp")])
def test_each_question_sees_its_own_gap(i, path, old, new):
    assert old in GOOD[path]
    assert of(dict(GOOD, **{path: GOOD[path].replace(old, new)}))[i] is False


def test_what_the_files_cannot_say_is_never_yes():
    r = of({})
    assert not any(v is True for v in r.values()) and of(GOOD)["second_factor"] is None and of(GOOD)["branch_protected"] is None


def test_our_own_road_holds_what_was_won_on_1_january():
    """A step back in our own repository stops the merge."""
    r = of(P.read(ROOT))
    for i in ("actions_pinned", "token_small", "token_not_left", "no_injection", "zizmor", "scorecard", "secrets_scan", "sast", "deps_scan", "sbom", "provenance", "signature_checked", "person_says_yes", "updates", "cooldown", "pins", "no_moving_installer", "owners", "report_a_flaw"):
        assert r[i] is True, i


@pytest.fixture()
def A(tmp_path, monkeypatch):
    from app import assure, cmdb
    monkeypatch.setattr(assure, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cmdb, "DATA_DIR", tmp_path)
    live = {"ts": NOW, "containers": [{"name": "web", "memory_mb": 900, "user": "app", "critical": 0, "ports": ["127.0.0.1:80"]}, {"name": "loki-1", "memory_mb": 500, "user": "10001", "critical": 0, "ports": []}], "backups": [{"what": "crm", "age_h": 5}],
            "sites": [{"site": "a.example", "up": True, "tls_days": 60}], "droplets": [{"droplet": "a"}, {"droplet": "b"}]}
    cmdb._write("live.json", json.dumps(live))
    cmdb._write("code.json", json.dumps({"ts": NOW, "practices": P.measure(GOOD)}))
    assure.live = live
    return assure


TEXT = "We protect the data of our customers. " * 15


def test_the_graph_makes_the_page_the_table_and_one_draft(A):
    asked, told = [], []
    s = A.run(ask=lambda p: asked.append(p) or TEXT, send=lambda a, b: told.append(a), now=NOW)
    assert s["did"] == list(A.STEP_NAMES) and len(asked) == 1 and not told
    assert s["controls"]["8.13"]["state"] == "proven" and s["controls"]["8.6"]["state"] == "proven" and s["controls"]["7.5"]["state"] == "person" and s["controls"]["8.25"]["state"] == "gap"
    assert set(s["papers"]) == {"scope"} and not s["papers"]["scope"].get("by")
    html_, t = open(os.path.join(A.folder(), "index.html"), encoding="utf-8").read(), list(csv.reader(io.StringIO(open(os.path.join(A.folder(), "soa.csv"), encoding="utf-8").read())))
    assert len(t) == 94 and "Our own house" in html_ and "<th>Value / effort<tr>" in html_


def test_a_draft_is_no_rule_until_a_name_stands_under_it(A):
    from app.iso27001 import PAPERS
    papers = {k: {"text": TEXT} for k, *_ in PAPERS}
    assert A.measure([], papers, {})["5.24"]["state"] == "draft" and A.measure([], {}, {})["5.24"]["state"] == "paper"
    papers["incidents"]["by"] = "Ana Example"
    assert A.measure([], papers, {})["5.24"]["state"] == "proven"


def test_a_word_of_a_person_never_hides_a_gap(A):
    gap = [{"id": "x", "title": "t", "ok": False, "iso": ["8.13"], "value": 5, "effort": 1, "proof": "", "std": "", "fix": ""}]
    yes = {"8.13": {"state": "yes", "why": "believe me", "by": "a"}, "7.5": {"state": "yes", "why": "office has it", "by": "a"}, "7.1": {"state": "out", "why": "no office", "by": "a"}}
    c = A.measure(gap, {}, yes)
    assert (c["8.13"]["state"], c["7.5"]["state"], c["7.1"]["state"]) == ("gap", "said", "out")


def test_something_lost_is_told_once(A):
    from app import cmdb
    told = []
    A.run(ask=lambda p: "", send=lambda a, b: told.append(b), now=NOW)
    cmdb._write("live.json", json.dumps(dict(A.live, backups=[{"what": "crm", "age_h": 90}])))
    for i in (1, 2):
        A.run(ask=lambda p: "", send=lambda a, b: told.append(b), now=NOW + i)
    assert len(told) == 1 and "backup from the last two days" in told[0]


def test_an_old_server_half_proves_nothing(A):
    assert A.live_signals(A.live, NOW + 3 * 86400) == [] and A.live_signals({}, NOW) == []


def test_the_plan_takes_the_best_value_for_effort(A):
    r = lambda i, v, e: {"id": i, "title": i, "ok": False, "proof": "", "std": "", "iso": [], "value": v, "effort": e, "fix": i}                      # noqa: E731
    p = A.plan([r("slow", 5, 5), r("quick", 4, 1), r("mid", 4, 2)], {"scope": {"text": "x"}}, {})
    assert [x["what"] for x in p] == ["quick", "mid", "slow", "Read and sign: Scope"]


def test_signing_needs_a_name_and_no_open_question(A):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.include_router(A.build_router(lambda: "boss@s4biz.io"))
    c = TestClient(app, follow_redirects=False)
    assert c.get("/api/admin/assure").status_code == 404
    A.run(ask=lambda p: TEXT + "OPEN: who decides?", send=lambda a, b: None, now=NOW)
    post = lambda **d: c.post("/api/admin/assure/paper", data=d).status_code                                      # noqa: E731
    assert post(key="scope", text=TEXT + "OPEN: who decides?", by="Ana Example") == 400 and post(key="scope", text=TEXT, by="Ana") == 400
    assert post(key="scope", text=TEXT, by="Ana Example") == 303 and "signed by Ana Example" in c.get("/api/admin/assure").text
    assert c.post("/api/admin/assure/word", data={"no": "7.1", "state": "out", "why": "<script>x</script> no office"}).status_code == 303
    assert "<script>x" not in c.get("/api/admin/assure").text and c.post("/api/admin/assure/word", data={"no": "9.9", "state": "out", "why": "no office"}).status_code == 400
    assert c.get("/api/admin/assure?form=csv").text.count("\n") == 94


def test_what_we_say_runs_is_there(A):
    for nos, _t, f in A.BUILT:
        assert os.path.exists(os.path.join(ROOT, "webapp", "backend", "app", f)), f
        assert all(re.fullmatch(r"\d\.\d+", n) for n in nos.split())


def test_the_release_writes_the_answers():
    src = open(os.path.join(ROOT, "deploy", "estate", "cmdb.py"), encoding="utf-8").read()
    assert 'out["practices"] = practices.measure(' in src and "assure.start()" in open(os.path.join(ROOT, "webapp", "backend", "app", "main.py"), encoding="utf-8").read()
