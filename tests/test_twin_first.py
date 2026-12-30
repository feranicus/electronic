"""THE TEST PLATFORM FIRST, FOR THE OPERATING SYSTEM TOO (operator, 30 Dec 2026: "first testing everything on the digital
twin and only if it works then update it"), a release that keeps the collector's repair, and a report made after it.
Nothing here reaches a server: apt, docker and ssh are stand-ins, and every test checks that the stand-in was asked."""
import importlib.util
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import critfix  # noqa: E402
import deploy  # noqa: E402
import ship  # noqa: E402
import stagegate  # noqa: E402
import teamlock  # noqa: E402
from test_teamwork import shell_harness_allowed  # noqa: E402

K_OLD, K_NEW = "6.8.0-163-generic", "6.8.0-166-generic"
PLAN = ["Inst libc6 [2.39-1] (2.39-2 Ubuntu:24.04/noble-security [amd64])",
        "Inst linux-image-%s (6.8.0-166.166 Ubuntu:24.04/noble-updates [amd64])" % K_NEW,
        "Inst linux-image-virtual [6.8.0-163.163] (6.8.0-166.166 Ubuntu:24.04/noble-updates [amd64])"]
PROVEN = {"kernel": K_NEW, "ts": 1, "packages": {"libc6": "2.39-2", "linux-image-" + K_NEW: "6.8.0-166.166",
                                                 "linux-image-virtual": "6.8.0-166.166"}}


# --------------------------------------------------------------------------- production: patchwatch

@pytest.fixture()
def pw(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("patchwatch_t", os.path.join(ROOT, "patchwatch", "patchwatch.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.ran, m.lines, m.said = [], list(PLAN), []
    monkeypatch.setattr(m.os, "geteuid", lambda: 0, raising=False)
    m.pulls_in = []                               # what a partial install would drag along

    def sh(cmd, timeout=0, check=False):
        m.ran.append(cmd)
        if cmd[:2] == ["apt-get", "-s"]:
            if "full-upgrade" in cmd:
                return 0, "\n".join(m.lines), ""
            want = [a.split("=")[0] for a in cmd if "=" in a and not a.startswith("Debug")]
            return 0, "\n".join([ln for ln in m.lines if ln.split()[1] in want] + m.pulls_in), ""
        return 0, "", ""
    monkeypatch.setattr(m, "sh", sh)
    monkeypatch.setattr(m, "TWIN_PROOF", str(tmp_path / "twin.json"))
    monkeypatch.setattr(m, "EVENTS_LOG", str(tmp_path / "events.log"))
    monkeypatch.setattr(m, "notify_telegram", m.said.append)
    monkeypatch.setattr(m, "inventory", lambda: {"upgradable": ["libc6"], "kernel_updates": ["linux-image-" + K_NEW],
                                                 "kernel_running": K_OLD, "docker": "", "reboot_required_before": False, "disk_root": ""})
    m.installs = lambda: [c for c in m.ran if c[:1] == ["env"]]
    return m


def test_without_proof_production_installs_nothing_and_makes_no_backup(pw, monkeypatch):
    monkeypatch.setattr(pw, "backup_to_spaces", lambda: pytest.fail("a backup for a run that may install nothing"))
    monkeypatch.setattr(pw, "snapshot_droplet", lambda: pytest.fail("a snapshot for a run that may install nothing"))
    pw.main()
    assert pw.installs() == [] and any("apt-get" in c for c in pw.ran), "apt was not even asked"
    assert len(pw.said) == 1 and "libc6" in pw.said[0] and "Nothing was changed" in pw.said[0]


@pytest.mark.parametrize("junk", ["", "{", "[]", '{"packages": []}', '{"packages": {}}', "null"])
def test_an_unreadable_proof_is_no_proof(pw, junk):
    with open(pw.TWIN_PROOF, "w") as fh:
        fh.write(junk)
    assert pw.choose()[0] == []


def test_everything_proven_is_installed_after_the_backup(pw, monkeypatch):
    with open(pw.TWIN_PROOF, "w") as fh:
        json.dump(PROVEN, fh)
    order = []
    monkeypatch.setattr(pw, "backup_to_spaces", lambda: (order.append(len(pw.installs())), ("k", 1))[1])
    monkeypatch.setattr(pw, "snapshot_droplet", lambda: None)
    monkeypatch.setattr(pw, "llm_digest", lambda *a: "")
    monkeypatch.setattr(pw, "REBOOT_MODE", "notify")
    pw.main()
    assert order == [0], "the backup comes before the first install"
    assert pw.installs()[0][-1] == "full-upgrade"


def test_only_the_tested_versions_go_in_and_the_rest_is_named(pw):
    proof = dict(PROVEN, packages=dict(PROVEN["packages"], libc6="2.39-1"))
    args, wait = pw.choose(proof)
    assert args[:2] == ["install", "--only-upgrade"] and wait == ["libc6"]
    assert not any(a.startswith("libc6") for a in args) and "linux-image-virtual=6.8.0-166.166" in args


def test_a_kernel_the_twin_installed_but_never_ran_waits(pw):
    args, wait = pw.choose(dict(PROVEN, kernel=K_OLD))
    assert "linux-image-" + K_NEW in wait and "full-upgrade" not in args
    pw.pulls_in = [PLAN[1]]                       # linux-image-virtual depends on that kernel
    args, wait = pw.choose(dict(PROVEN, kernel=K_OLD))
    assert args == [], "the untested kernel would have come in as a dependency"


def test_a_partial_install_that_removes_something_is_refused(pw):
    pw.pulls_in = ["Remv docker.io [27.0]"]
    assert pw.choose(dict(PROVEN, packages={"libc6": "2.39-2"}))[0] == []


def test_patchwatch_leaves_the_containers_alone(pw):
    pw.upgrade({"apt_args": ["full-upgrade"], "waiting": []})
    assert not any("compose" in str(c) for c in pw.ran)


# --------------------------------------------------------------------------- the twin: stagegate

class Twin:
    def __init__(self, monkeypatch, pending=3, back=True, checks="CHECK|api_auth|yes|ok\n#### HEALTH_END\n", store=True, lock=True):
        self.did = []
        self.proof = "#### PROOF\nkernel %s\n%s\n#### PROOF_END\n" % (K_NEW, "\n".join("pkg p%d 1" % i for i in range(60)))

        def ssh(script, host=stagegate.STAGING, timeout=0, retries=2):
            where = "prod" if host == stagegate.PROD else "twin"
            if script == stagegate.OS_UPDATE:
                self.did.append("update")
                assert retries == 0, "an install is never repeated"
                return "#### OSUPDATE\n%s#### OSUPDATE_END\n" % ("UPGRADED 3 rc 0\nPKG libc6\nUNPROVEN\n" if pending else ""), "", 0
            if script == stagegate.REBOOT:
                self.did.append("reboot")
            elif script == stagegate.OS_PROOF:
                return self.proof, "", 0
            elif "twin.json" in script:
                self.did.append("proof on " + where)
                return "PROOF_STORED" if store else "", "", 0
            elif script == "HEALTH":
                self.did.append("checks")
                return checks, "", 0
            return "", "", 0
        monkeypatch.setattr(stagegate, "ssh_script", ssh)
        monkeypatch.setattr(stagegate, "health_script", lambda wait_for_app=False: "HEALTH")
        monkeypatch.setattr(stagegate, "boot_id", lambda *a, **k: ["a", K_OLD, "9"])
        monkeypatch.setattr(stagegate, "wait_for_reboot", lambda *a, **k: (40, ["b", K_NEW, "3"]) if back else (None, None))
        monkeypatch.setattr(teamlock, "wait_acquire", lambda *a, **k: (lock, {"RESULT": "acquired", "HOLDER": "jobhw.org"}))
        monkeypatch.setattr(teamlock, "release", lambda *a, **k: (self.did.append("unlock"), {"RESULT": "released"})[1])


def test_the_daily_run_updates_restarts_checks_and_only_then_tells_production(monkeypatch):
    t = Twin(monkeypatch)
    assert stagegate.os_only(lambda *a: None)[0] == "proven"
    assert t.did == ["update", "reboot", "checks", "proof on prod", "unlock"]


@pytest.mark.parametrize("kw,state", [
    ({"back": False}, "broken"), ({"checks": "CHECK|api_auth|no|dead\n#### HEALTH_END\n"}, "broken"),
    ({"checks": "CHECK|api_auth|yes|ok\n"}, "unknown"), ({"store": False}, "unknown"), ({"pending": 0}, "nothing")])
def test_production_hears_nothing_when_the_twin_did_not_pass(monkeypatch, kw, state):
    t = Twin(monkeypatch, **kw)
    assert stagegate.os_only(lambda *a: None)[0] == state and t.did[-1] == "unlock"
    assert "store" in kw or "proof on prod" not in t.did
    assert state != "nothing" or "reboot" not in t.did, "no update, no restart"


def test_a_twin_in_use_is_not_touched(monkeypatch):
    t = Twin(monkeypatch, lock=False)
    assert stagegate.os_only(lambda *a: None)[0] == "unknown" and t.did == []


def test_a_short_package_list_proves_nothing(monkeypatch):
    t = Twin(monkeypatch)
    t.proof = "#### PROOF\nkernel %s\npkg libc6 1\n#### PROOF_END\n" % K_NEW
    assert stagegate.prove_os(lambda *a: None) is False and t.did == []


@pytest.mark.parametrize("gate,back,want", [("GO", True, True), ("NO-GO", True, False), ("GO", False, False)])
def test_a_release_proves_the_updates_only_with_a_go_and_a_restart(monkeypatch, gate, back, want):
    t = Twin(monkeypatch, back=back)
    monkeypatch.setattr(stagegate, "deploy_to_staging", lambda say: (t.did.append("deploy"), True)[1])
    monkeypatch.setattr(stagegate, "engine_manifest", lambda: "")
    monkeypatch.setattr(stagegate, "_decide_from_verdict", lambda v: (gate, "words"))
    assert stagegate._run(quiet=True) == (gate, "words"), "the proof never changes the verdict"
    assert t.did.index("update") < t.did.index("deploy") < t.did.index("reboot")
    assert ("proof on prod" in t.did) is want


@pytest.mark.skipif(not shell_harness_allowed()[0], reason="needs a POSIX shell")
def test_the_update_script_runs_and_a_dead_mirror_installs_nothing(tmp_path):
    (tmp_path / "bin").mkdir()
    apt = tmp_path / "bin" / "apt-get"
    log = tmp_path / "log"

    def go(update_rc):
        apt.write_bytes(("#!/bin/bash\necho \"$*\" >> %s\ncase \"$*\" in *' update') echo gone; exit %d;; -s*) echo 'Inst libc6 [1] (2 x)';; esac\n"
                         % (log, update_rc)).encode())
        apt.chmod(0o755)
        log.write_bytes(b"")
        s = stagegate.OS_UPDATE.replace("/opt/stagegate", str(tmp_path / "sg")).replace("/tmp/osup", str(tmp_path / "osup")).replace(
            "/run/reboot-required", str(tmp_path / "rr"))
        r = subprocess.run(["bash"], input=s.encode(), capture_output=True, env=dict(os.environ, PATH="%s:%s" % (tmp_path / "bin", os.environ["PATH"])))
        return r.stdout.decode().splitlines(), log.read_text()
    out, asked = go(100)
    assert any(ln.startswith("INDEX") for ln in out) and "full-upgrade" not in asked and "UNPROVEN" not in out
    out, asked = go(0)
    assert "UPGRADED 1 rc 0" in out and "PKG libc6" in out and "UNPROVEN" in out and "\n-y" in "\n" + asked
    assert out[-1] == "#### OSUPDATE_END"


# --------------------------------------------------------------------------- a release keeps the collector's repair

@pytest.mark.skipif(not shell_harness_allowed()[0], reason="needs a POSIX shell")
@pytest.mark.parametrize("case,kept", [("good", True), ("other image", False), ("image gone", False), ("volumes", False), ("no file", False), ("junk", False)])
def test_a_release_keeps_the_patched_collector_only_when_it_fits(tmp_path, monkeypatch, case, kept):
    stack = tmp_path / "stack"
    (stack / "obs").mkdir(parents=True)
    (stack / "obs" / "alloy-reuse.alloy").write_bytes(b"new config\n")
    with open(os.path.join(ROOT, "docker-compose.ghcr.yml"), "rb") as fh:
        (stack / "docker-compose.ghcr.yml").write_bytes(fh.read().replace(b"\r\n", b"\n"))
    ovr, log = tmp_path / "ovr.yml", tmp_path / "log"
    svc = {"image": "critfix/a:1", "labels": {"critfix.for": "grafana/alloy:v1.23.0" if case != "other image" else "grafana/alloy:v1.22.0"}}
    if case == "volumes":
        svc["volumes"] = ["x:/y"]
    if case != "no file":
        ovr.write_bytes(b"{" if case == "junk" else json.dumps({"services": {"promtail": svc}}).encode())
    (tmp_path / "bin").mkdir()
    d = tmp_path / "bin" / "docker"
    d.write_bytes(("#!/bin/bash\necho \"$*\" >> %s\ncase \"$1\" in image) exit %d;; exec) echo 'new config';; esac\n"
                   % (log, 1 if case == "image gone" else 0)).encode())
    d.chmod(0o755)
    monkeypatch.setattr(deploy, "REMOTE", str(stack))
    r = subprocess.run(["bash", "-c", deploy.start_ghcr()], capture_output=True,
                       env=dict(os.environ, CRITFIX_OVR=str(ovr), PATH="%s:%s" % (tmp_path / "bin", os.environ["PATH"])))
    assert r.returncode == 0, r.stderr.decode()
    ups = [ln for ln in log.read_text().splitlines() if " up -d" in ln]
    assert len(ups) == 1 and (("-f %s" % ovr) in ups[0]) is kept, ups
    assert not any(str(ovr) in ln for ln in log.read_text().splitlines() if ln.endswith("pull")), "no registry has the patched image"
    d.write_bytes(d.read_bytes().replace(b"echo 'new config'", b"echo 'old config'"))
    log.write_bytes(b"")
    subprocess.run(["bash", "-c", deploy.start_ghcr()], capture_output=True,
                   env=dict(os.environ, CRITFIX_OVR=str(ovr), PATH="%s:%s" % (tmp_path / "bin", os.environ["PATH"])))
    assert "--force-recreate promtail" in log.read_text(), "a changed config would never be read"


# --------------------------------------------------------------------------- the report after the repair

@pytest.mark.parametrize("to,again", [("critfix/a:1", True), ("", False)])
def test_the_report_is_made_again_only_after_a_change(monkeypatch, tmp_path, to, again, capsys):
    res = {"results": [{"name": "colt-promtail", "ref": "a", "ok": True, "to": to, "left": [], "before": 3}], "unresolved": 0}
    ran = []

    def run(cmd, **k):
        ran.append(os.path.basename(cmd[1]))
        if ran[-1] == "critfix.py":
            monkeypatch.setenv("CRITFIX_CHANGED", k["env"]["CRITFIX_CHANGED"])
            rc = critfix.run(runner=lambda *a, **kw: subprocess.CompletedProcess([], 0, ("CRITFIX_JSON " + json.dumps(res)).encode(), b""),
                             ssh_cmd=["x"], target="y")
            return subprocess.CompletedProcess(cmd, rc)
        assert "--send" in cmd
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(ship.subprocess, "run", run)
    assert ship.run_critfix() == 0
    assert ran == ["critfix.py"] + (["cvewatch.py"] if again else [])


def test_the_morning_run_is_red_when_the_twin_does_not_work_with_the_updates(monkeypatch):
    monkeypatch.setattr(ship, "do_databases", lambda: 0)
    monkeypatch.setattr(ship, "run_critfix", lambda: 0)
    monkeypatch.setattr(ship, "do_twin_os", lambda: False)
    assert ship.do_remediate() == 1
    monkeypatch.setattr(ship, "do_twin_os", lambda: True)
    assert ship.do_remediate() == 0


def test_an_offline_gate_never_asks_the_twin(monkeypatch):
    monkeypatch.setattr(stagegate, "os_only", lambda *a: pytest.fail("a test reached for the server"))
    monkeypatch.setattr(ship, "GATES_OFFLINE", True)
    assert ship.do_twin_os() is True
    monkeypatch.setattr(ship, "GATES_OFFLINE", False)
    monkeypatch.setattr(ship, "DRY", False)
    for state, ok in (("proven", True), ("nothing", True), ("unknown", True), ("broken", False)):
        monkeypatch.setattr(stagegate, "os_only", lambda s=state: (s, ""))
        assert ship.do_twin_os() is ok


def test_an_installed_patchwatch_is_refreshed_by_content():
    import hashlib

    import caddyguard
    with open(os.path.join(ROOT, "patchwatch", "patchwatch.py"), "rb") as fh:
        sha = hashlib.sha256(fh.read().replace(b"\r\n", b"\n")).hexdigest()
    assert '= "%s" ]' % sha in caddyguard.build(False, False)
