"""Storage: what may leave a droplet, what may not, and that both droplets are cleaned and reported."""
import importlib.util
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load(name):
    spec = importlib.util.spec_from_file_location("estate_" + name, os.path.join(ROOT, "deploy", "estate", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


st, rp = _load("storage"), _load("report")
NOW = 1_800_000_000
DAY = 86400


def _img(ref, days, used=False):
    return {"ref": ref, "repo": ref.split(":")[0], "id": "sha256:" + ref, "created": NOW - days * DAY if days is not None else None,
            "bytes": 1e9, "full": 2e9, "used": used}


def test_every_version_but_the_running_and_the_previous_one_is_junk():
    """Docker keeps every tagged image. GitHub tags each with its commit, so every version ever shipped stayed."""
    rows = st.judge([_img("web:c5", 2, used=True), _img("web:c4", 3), _img("web:c3", 4), _img("web:c2", 9), _img("bot:b1", 30),
                     _img("critfix/rollback:web", 40), _img("web:new", 0.2), _img("web:when", None), _img("<none>:<none>", 5)], NOW)
    v = {r["ref"]: r["verdict"] for r in rows}
    assert v == {"web:c5": "needed", "web:c4": "way back", "web:c3": "junk", "web:c2": "junk", "bot:b1": "way back",
                 "critfix/rollback:web": "way back", "web:new": "way back", "web:when": "way back", "<none>:<none>": "junk"}


def test_images_of_programs_that_no_longer_run_here():
    """chromium (3.3 GB) and stratos-app (2.5 GB) were "the version before the running one" of nothing."""
    def old(ref, **kw):
        return dict(_img(ref, 90), came=NOW - 40 * DAY, pullable=True, **kw)
    rows = st.judge([_img("ghcr.io/x/web:2", 2, used=True), old("web:1"), old("chromium:latest"), old("critfix/rollback:z"),
                     dict(old("stratos-app:latest"), pullable=False), dict(old("node:22"), came=NOW - DAY), old("kaneo:2", behind=True)], NOW)
    assert {r["ref"]: r["verdict"] for r in rows} == {
        "ghcr.io/x/web:2": "needed", "web:1": "way back", "chromium:latest": "junk", "critfix/rollback:z": "way back",
        "stratos-app:latest": "you decide", "node:22": "way back", "kaneo:2": "way back"}


def test_the_build_cache_has_a_size_limit_and_the_line_says_what_was_measured(monkeypatch):
    for after, flag_ok, want in ((4.9, "--keep-storage", "27.1 GB -> 4.9 GB"), (4.9, "--max-used-space", "27.1 GB -> 4.9 GB"),
                                 (27.1, "none", "still above it")):
        size, calls = [27.1], []

        def sh(args, timeout=300):
            calls.append(args)
            if args[1] == "system":
                return 0, "Images|1GB\nBuild Cache|%.1fGB\n" % size[0], ""
            if flag_ok in args:
                size[0] = after
                return 0, "", ""
            return 125, "", "unknown flag"
        monkeypatch.setattr(st, "sh", sh)
        line = st.trim_cache()
        assert want in line and "removed" not in line
        assert all("until" not in " ".join(c) for c in calls)


def test_docker_limits_are_merged_checked_and_never_restart_docker(tmp_path, monkeypatch):
    f = tmp_path / "docker" / "daemon.json"
    monkeypatch.setattr(st, "DAEMON", str(f))
    said = {"rc": 0}
    calls = []
    monkeypatch.setattr(st, "sh", lambda a, timeout=300: (calls.append(a), (said["rc"], "0", "bad option"))[1])
    assert st.docker_limits(False)[0] == "not yet" and not f.exists(), "production waits for the test platform"
    f.parent.mkdir()
    f.write_text('{"dns": ["1.1.1.1"], "log-opts": {"max-size": "5m"}}')
    said["rc"] = 1
    assert st.docker_limits(True)[0] == "refused" and "builder" not in f.read_text()
    said["rc"] = 0
    assert st.docker_limits(True)[0] == "waiting"
    d = json.loads(f.read_text())
    assert d["dns"] == ["1.1.1.1"] and d["log-opts"] == {"max-size": "5m", "max-file": "3"}
    assert d["builder"]["gc"]["defaultKeepStorage"] == "5GB"
    assert st.daemon_config({"log-driver": "journald"}).get("log-opts") is None
    assert not any("restart" in c or "reload" in c for c in calls)


def test_production_gets_docker_limits_only_after_the_test_platform_runs_with_them(tmp_path, monkeypatch):
    from recover import HOST
    for state, want in (("waiting", False), ("active", True)):
        asked = {}
        res = {"total_gb": 82.1, "free_gb": 30.0, "before_gb": 7.2, "used_pct": 63, "images_measured": True, "done": [], "rows": [],
               "docker_limits": state, "tools": []}
        monkeypatch.setattr(rp, "OUT", str(tmp_path))
        monkeypatch.setattr(rp, "ask", lambda host, user, ssh, docker_limits=False: (asked.update({host: docker_limits}), (dict(res), ""))[1])
        assert rp.main() == 0 and asked[HOST] is want


def test_the_report_has_a_history_and_says_what_grew(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "OUT", str(tmp_path / "o"))
    pc = tmp_path / "pc"
    pc.mkdir()
    monkeypatch.setenv("SBOM_PC_DIR", str(pc))
    gb = [1.0]
    monkeypatch.setattr(rp, "ask", lambda host, user, ssh, docker_limits=False: ({
        "total_gb": 82.1, "free_gb": 30.0 - gb[0], "before_gb": 7.2, "used_pct": 63, "images_measured": True, "done": ["d"], "tools": ["journald on"],
        "rows": [{"kind": "volume", "what": "colt_events", "gb": gb[0], "verdict": "needed", "why": "w"}]}, ""))
    sent = []

    class P:
        returncode, stdout, stderr = 0, b"ship_log: ok | telegram=True | email=True", b""
    monkeypatch.setattr(rp.subprocess, "run", lambda cmd, **kw: (sent.append((cmd[-1], kw["input"])), P())[1])
    monkeypatch.setenv("SHIP_OPEN_REPORT", "0")
    assert rp.main() == 0 and not sent
    gb[0] = 3.5
    assert rp.main(["--deliver"]) == 0
    text = sent[0][1].decode()
    assert "Free space at the last ships" in text and "volume colt_events +2.5 GB" in text and "journald on" in text
    assert "--note" in sent[0][0] and "26.5 GB free" in sent[0][0]
    assert len(list(pc.iterdir())) == 1 and len(open(tmp_path / "o" / "history.jsonl").readlines()) == 4


def test_every_ship_ends_with_the_storage_report():
    with open(os.path.join(ROOT, "ship.py"), encoding="utf-8") as fh:
        src = fh.read()
    assert src.index("do_storage(deliver=True)") > src.index('os.path.join(HERE, "critfix.py")], timeout=5700')
    assert src.index("do_storage(deliver=True)") < src.index("ok = ok and not VERIFY_FAILURES")


def _docker(monkeypatch, fail=""):
    calls = []
    table = {("docker", "ps"): "c1\n", ("docker", "inspect"): "sha256:aaaaaaaaaaaa web:live\n",
             ("docker", "system"): json.dumps([
                 {"ID": i * 12, "Repository": "web", "Tag": t, "Size": "2GB", "UniqueSize": "1.5GB", "Containers": c}
                 for i, t, c in (("a", "live", "1"), ("b", "prev", "0"), ("c", "old", "0"))]),
             ("docker", "images"): "\n".join("sha256:%s 2026-01-0%d 10:00:00 +0000 UTC" % (i * 12, d) for i, d in (("a", 3), ("b", 2), ("c", 1)))}

    def sh(args, timeout=300):
        calls.append(args)
        if fail and args[1] == fail:
            return 1, "", "no"
        return 0, table.get(tuple(args[:2]), ""), ""
    monkeypatch.setattr(st, "sh", sh)
    monkeypatch.setattr(st.glob, "glob", lambda p: [])
    return calls


def test_cleaning_removes_only_junk_and_never_by_force(monkeypatch):
    calls = _docker(monkeypatch)
    done = st.clean()
    assert [c for c in calls if c[1] == "rmi"] == [["docker", "rmi", "web:old"]]
    flat = " ".join(" ".join(c) for c in calls)
    assert "volume" not in flat and "container prune" not in flat and "system prune" not in flat and " -f web" not in flat
    assert done[0] == "old image versions removed: 1"


@pytest.mark.parametrize("fail", ["ps", "inspect", "system"])
def test_when_docker_does_not_answer_nothing_is_junk(monkeypatch, fail):
    calls = _docker(monkeypatch, fail)
    assert "no image was removed" in st.clean()[0] and not any(c[1] == "rmi" for c in calls)


@pytest.mark.parametrize("text,want", [("1.5GB", 1.5e9), ("20MB", 2e7), ("512kB", 512000), ("0B", 0), ("1GiB", 1073741824), ("", 0)])
def test_docker_sizes(text, want):
    assert st.size(text) == want


def test_the_report_names_both_droplets_and_says_when_one_was_not_measured(tmp_path, monkeypatch, capsys):
    res = {"host": "h", "total_gb": 82.1, "free_gb": 30.0, "before_gb": 7.2, "used_pct": 63, "images_measured": True, "done": ["freed: 22.8 GB"],
           "rows": [{"kind": "volume", "what": "old<data>", "gb": 3.0, "verdict": "you decide", "why": "w"},
                    {"kind": "image", "what": "web:1", "gb": 1.0, "verdict": "needed", "why": "w"}]}
    monkeypatch.setattr(rp, "OUT", str(tmp_path))
    from recover import HOST
    monkeypatch.setattr(rp, "ask", lambda host, user, ssh, docker_limits=False: (res, "") if host == HOST else (None, "TimeoutExpired"))
    assert rp.main() == 1, "a droplet nobody measured is not a success"
    out = capsys.readouterr().out
    assert "not measured: TimeoutExpired" in out and "7.2 GB free before, 30.0 GB free now" in out
    text = open(tmp_path / [f for f in os.listdir(tmp_path) if f.endswith(".html")][0], encoding="utf-8").read()
    assert "old&lt;data&gt;" in text and "Test platform" in text and "Not measured" in text
    with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as fh:
        assert "storage-reports/" in fh.read()


def test_both_droplets_are_cleaned_every_night_but_not_during_a_deploy():
    s = rp.script()
    assert "estate-storage.timer" in s and "--nightly" in rp.SERVICE and "OnCalendar=" in rp.TIMER
    src = open(os.path.join(ROOT, "deploy", "estate", "storage.py"), encoding="utf-8").read()
    assert '"--nightly" in sys.argv and os.path.exists("/opt/colt-stack/.deploy.lock")' in src
