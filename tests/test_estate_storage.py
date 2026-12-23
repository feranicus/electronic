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
    monkeypatch.setattr(rp, "ask", lambda host, user, ssh: (res, "") if host == HOST else (None, "TimeoutExpired"))
    assert rp.main() == 1, "a droplet nobody measured is not a success"
    out = capsys.readouterr().out
    assert "not measured: TimeoutExpired" in out and "7.2 GB free before, 30.0 GB free now" in out
    text = open(tmp_path / os.listdir(tmp_path)[0], encoding="utf-8").read()
    assert "old&lt;data&gt;" in text and "Test platform" in text and "Not measured" in text
    with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as fh:
        assert "storage-reports/" in fh.read()


def test_both_droplets_are_cleaned_every_night_but_not_during_a_deploy():
    s = rp.script()
    assert "estate-storage.timer" in s and "--nightly" in rp.SERVICE and "OnCalendar=" in rp.TIMER
    src = open(os.path.join(ROOT, "deploy", "estate", "storage.py"), encoding="utf-8").read()
    assert '"--nightly" in sys.argv and os.path.exists("/opt/colt-stack/.deploy.lock")' in src
