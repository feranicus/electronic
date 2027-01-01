"""A PRIVATE REPOSITORY WITH THREE DEVELOPERS (1 Jan 2027). GitHub drops "required reviewers" of an environment in a private repository below the
Enterprise plan, without a word. Then every merge would reach production without the owner's yes. Nothing here reaches GitHub or a server."""
import importlib.util
import json
import os
import re
import sys

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import ci_key  # noqa: E402
import critfix  # noqa: E402
import shipflow  # noqa: E402
from test_road import _rules  # noqa: E402

SHA = "c" * 40


def env(**k):
    return dict({"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_TRIGGERING_ACTOR": "Feranicus", "GITHUB_REF": "refs/heads/main", "GITHUB_SHA": SHA}, **k)


def ev(private=True, **inputs):
    return {"repository": {"private": private}, "inputs": inputs}


@pytest.fixture
def tested(monkeypatch):
    jobs = [{"name": "test platform + reboot", "conclusion": "success"}]
    monkeypatch.setattr(shipflow, "_json", lambda a: {"jobs": jobs} if a[1].split("?")[0].endswith("/jobs") else {"workflow_runs": [{"id": 5}]})
    return jobs


def test_only_an_owner_releases_exactly_the_tested_commit(tested):
    go = lambda e, v: shipflow.may_release(e, v)[0]                                     # noqa: E731
    assert go(ev(yes="c" * 12), env()) is True
    assert go(ev(), env(GITHUB_EVENT_NAME="push")) is False, "a merge alone never reaches production"
    assert go(ev(yes="c" * 12), env(GITHUB_TRIGGERING_ACTOR="somebody")) is False
    assert go(ev(yes="d" * 12), env()) is False, "an old yes deploys nothing"
    assert go(ev(yes="c" * 12), env(GITHUB_REF="refs/heads/mine")) is False, "the file of a branch can say anything"
    assert go(ev(tag="a" * 12), env()) is True and go(ev(tag="a" * 12), env(GITHUB_TRIGGERING_ACTOR="x")) is False
    tested[0]["conclusion"] = "failure"
    assert go(ev(yes="c" * 12), env()) is False, "not tested"
    assert go({}, env()) is False and go({"repository": {}}, env()) is False, "unknown is never a yes"
    assert go(ev(private=False), env(GITHUB_EVENT_NAME="push")) is True, "public: the environment asked already"


def test_the_pipeline_cannot_pass_by_the_question():
    with open(os.path.join(ROOT, ".github", "workflows", "pipeline.yml"), encoding="utf-8") as fh:
        j = yaml.safe_load(fh)["jobs"]
    ap = j["approve"]
    assert ap["outputs"]["go"] == "${{ steps.may.outputs.go }}" and any("--may-release" in str(s.get("run")) for s in ap["steps"])
    assert "needs.approve.outputs.go == 'true'" in j["production"]["if"]
    assert "!github.event.inputs.yes" in j["build"]["if"], "the yes uses the tested images and builds nothing"
    signed = [s for job in j.values() for s in job["steps"] if "attest-build-provenance" in str(s.get("uses")) or "attestation verify" in str(s.get("run"))]
    assert len(signed) == 4 and all("!github.event.repository.private" in s["if"] for s in signed)
    same = [s for s in j["scan"]["steps"] if "WANT" in (s.get("env") or {})]
    assert len(same) == 1 and "if" not in same[0] and set(j["build"]["outputs"]) == {"tag", "colt-web", "colttechbot", "cassandra"}


def test_ship_says_yes_once_and_follows_the_release(monkeypatch, capsys):
    done, wrote, private = [], [], [True]

    def js(a):
        p = a[1].split("?")[0]
        if p == "user":
            return {"login": "feranicus"}
        if p.endswith("/runs"):
            return {"workflow_runs": [{"id": 8 if wrote else 7, "status": "completed", "conclusion": "success", "html_url": "u"}]}
        if p.endswith("/jobs"):
            return {"jobs": [{"name": "test platform + reboot", "conclusion": "success"}] + ([{"name": "production", "conclusion": "success"}] if "/8/" in p else [{"name": "production", "conclusion": "skipped"}])}
        return {"private": private[0]}
    monkeypatch.setattr(shipflow, "_json", js)
    monkeypatch.setattr(shipflow, "_write", lambda p, m, b=None: (wrote.append(b), (True, ""))[1])
    t = [0.0]
    follow = lambda: shipflow.follow(SHA, sleep=lambda s: t.__setitem__(0, t[0] + s), now=lambda: t[0])      # noqa: E731
    assert follow() == 0 and wrote == [{"ref": "main", "inputs": {"yes": "c" * 12}}] and "LIVE." in capsys.readouterr().out
    wrote.clear()
    monkeypatch.setattr(shipflow, "owners", lambda: ["another"])
    assert follow() == 0 and wrote == [] and "READY, not live" in capsys.readouterr().out
    private[0] = False
    assert follow() == 0 and wrote == [], "a public repository asks in its environment"
    assert done == []


def test_the_rules_do_not_ask_github_for_what_the_plan_does_not_have(monkeypatch):
    _, wrote = _rules(monkeypatch, people=3, private=True)
    body = {p.rsplit("/", 1)[-1]: b for p, b in wrote}
    assert body["production"]["reviewers"] is None and body["production"]["deployment_branch_policy"]["protected_branches"] is True
    assert body["protection"]["required_pull_request_reviews"]["require_code_owner_reviews"] is True


def test_going_private_looks_first_and_asks(monkeypatch, capsys):
    st = {"private": False, "plan": "free", "runs": []}
    wrote = []

    def js(a):
        p = a[1].split("?")[0]
        if p == "user":
            return {"plan": {"name": st["plan"]}}
        if p.endswith("/forks"):
            return []
        if p.endswith("/runs"):
            return {"workflow_runs": st["runs"]}
        return {"private": st["private"], "permissions": {"admin": True}, "owner": {"login": "me", "type": "User"}}
    monkeypatch.setattr(shipflow, "_json", js)
    monkeypatch.setattr(shipflow, "_write", lambda p, m, b=None: (wrote.append(b), st.update(private=True), (True, ""))[2])
    monkeypatch.setattr(shipflow, "governance", lambda: [])
    assert shipflow.go_private(ask=lambda q: "PRIVATE") == 2 and wrote == [] and "Buy the plan first" in capsys.readouterr().out
    st["plan"], st["runs"] = "pro", [{"status": "in_progress"}]
    assert shipflow.go_private(ask=lambda q: "PRIVATE") == 2 and wrote == [], "not while a release runs"
    st["runs"] = []
    assert shipflow.go_private(ask=lambda q: "yes") == 1 and wrote == []
    assert shipflow.go_private(ask=lambda q: "PRIVATE") == 0 and wrote == [{"private": True}] and "ONE THING BY HAND" in capsys.readouterr().out


@pytest.mark.parametrize("url,want", [("https://github.com/acme/thing.git", "acme/thing"), ("git@github.com:acme/thing.git", "acme/thing"), ("https://github.com/acme/thing", "acme/thing"), ("", "feranicus/electronic")])
def test_the_address_of_the_repository_comes_from_git(monkeypatch, url, want):
    monkeypatch.setattr(ci_key.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": url + "\n"}))
    assert ci_key._repo() == want


def test_the_key_for_our_own_releases_travels_on_stdin_only(monkeypatch):
    seen = {}

    def run(cmd, input=None, **k):
        seen.update(cmd=cmd, input=input)
        return type("R", (), {"returncode": 0, "stdout": b"CRITFIX_JSON {}", "stderr": b""})
    monkeypatch.setenv("GH_TOKEN", "k-e-y")
    critfix.run(runner=run, ssh_cmd=["ssh"], target="t")
    assert seen["input"].startswith(b"k-e-y\n") and "k-e-y" not in " ".join(seen["cmd"]) and seen["cmd"][-1].startswith("IFS= read -r HERKOS_GH_TOKEN")
    monkeypatch.delenv("GH_TOKEN")
    critfix.run(runner=run, ssh_cmd=["ssh"], target="t")
    assert not seen["cmd"][-1].startswith("IFS=") and b"deploy/critfix/agent.py" in seen["input"][:80]


def test_a_release_of_a_private_repository_is_fetched_through_the_api(monkeypatch):
    s = importlib.util.spec_from_file_location("cfa_private", os.path.join(ROOT, "deploy", "critfix", "agent.py"))
    ag = importlib.util.module_from_spec(s)
    s.loader.exec_module(ag)
    calls = []

    def sh(a, timeout=0, input=None, env=None):
        calls.append((a, input))
        return 0, json.dumps({"assets": [{"name": "x.tar.gz", "url": "https://api.github.com/a/1"}]}), ""
    monkeypatch.setattr(ag, "sh", sh)
    url = "https://github.com/acme/thing/releases/download/v1/x.tar.gz"
    monkeypatch.delenv("HERKOS_GH_TOKEN", raising=False)
    ag._curl(url, "d")
    assert calls[-1][0][-1] == url and calls[-1][1] is None
    monkeypatch.setenv("HERKOS_GH_TOKEN", "k-e-y")
    ag._curl(url, "d")
    assert calls[-1][0][-1] == "https://api.github.com/a/1" and b"k-e-y" in calls[-1][1] and not any("k-e-y" in str(a) for a, _i in calls)
    assert ag._curl(url.replace("x.tar", "y.tar"), "d")[0] == 22, "not there yet is not a success"


# ---------------------------------------------------------------- the kernel of the next LTS
K7 = "7.0.0-60-generic"
PROOF = {"ts": 1000, "kernel": K7, "packages": {"linux-image-virtual-hwe-24.04": "7.0.0-60.60", "linux-image-" + K7: "7.0.0-60.60", "linux-modules-" + K7: "7.0.0-60.60"}}


@pytest.fixture
def pw(monkeypatch, tmp_path):
    s = importlib.util.spec_from_file_location("pw_line", os.path.join(ROOT, "patchwatch", "patchwatch.py"))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    m.lines = ["Inst %s (%s Ubuntu:24.04/noble-updates [amd64])" % (p, v) for p, v in PROOF["packages"].items()]
    monkeypatch.setattr(m, "sh", lambda *a, **k: (0, "\n".join(m.lines), ""))
    monkeypatch.setattr(m, "KERNEL_SEEN", str(tmp_path / "k.json"))
    return m


def test_production_follows_the_new_kernel_after_two_good_days(pw):
    old, day = "6.8.0-163-generic", 86400
    assert pw.new_kernel_line(old, PROOF, 1000 + day)[0] == []
    args, words = pw.new_kernel_line(old, PROOF, 1000 + 2 * day + 1)
    assert args == ["install", "linux-image-virtual-hwe-24.04=7.0.0-60.60"] and "7.0" in words
    later = 1000 + 9 * day
    assert pw.new_kernel_line(K7, PROOF, later)[0] == [], "it runs already"
    assert pw.new_kernel_line(old, dict(PROOF, kernel=old), later)[0] == [], "the test platform installed it but never ran it"
    pw.lines.append("Inst surprise (1 x)")
    assert pw.new_kernel_line(old, PROOF, later)[0] == []
    pw.lines[-1] = "Remv docker-ce [1]"
    assert pw.new_kernel_line(old, PROOF, later)[0] == []
    pw.lines.pop()
    assert pw.new_kernel_line(old, PROOF, later)[0]
    pw.KERNEL_LINE = "stay"
    assert pw.new_kernel_line(old, PROOF, later)[0] == []


def test_the_old_kernel_is_the_way_back_for_two_days():
    from test_critfix import KERNEL, agent
    have = KERNEL + ["linux-image-virtual-hwe-24.04", "linux-image-" + K7, "linux-modules-" + K7]
    drop, keep = agent.kernel_plan(have, K7, uptime=3600)
    assert "linux-image-6.8.0-155-generic" in keep and "linux-image-virtual" in keep
    drop, keep = agent.kernel_plan(have, K7, uptime=3 * 86400)
    assert "linux-image-6.8.0-155-generic" in drop and "linux-image-virtual" in drop and "linux-image-virtual-hwe-24.04" in keep and "linux-image-" + K7 in keep


def test_the_test_platform_takes_it_first():
    import stagegate
    s = stagegate.OS_UPDATE
    assert s.index("full-upgrade") < s.index("KL=linux-image-virtual-hwe-24.04") and "keep_kernel" in s and re.search(r"touch /opt/stagegate/os_unproven\n\s+apt-get \$A install \$KL", s)
