"""critfix: every CRITICAL in a running container, fixed - and the images we build, fixed at source.

No docker and no droplet: the agent's decisions are pure functions over trivy's own JSON shape, and
its docker calls go through `sh`, which the tests replace with a recorder that answers like docker.
"""
import ast
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location("critfix_agent", os.path.join(ROOT, "deploy", "critfix", "agent.py"))
agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent)

import critfix  # noqa: E402


def _read(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


def _code(src):
    """Source without comments, so a check never matches its own explanation (class 4)."""
    return "\n".join(ln.split("#", 1)[0] for ln in src.splitlines())


# ------------------------------------------------------------------ the images we build

def test_colt_web_has_no_debian_node_and_no_pip():
    """Pipeline run #81: Debian node-undici/node-postcss (no fix) and pip's vendored certifi."""
    df = _code(_read("webapp", "Dockerfile"))
    final = df[df.rindex("FROM python:3.12-slim"):]
    apt = [ln for ln in final.splitlines() if "apt-get install" in ln]
    assert apt and not any(w in apt[0].split() for w in ("nodejs", "npm")), apt
    assert "COPY --from=deck /usr/local/bin/node" in final
    assert "pip uninstall -y pip" in final and "ensurepip" in final
    assert "npm ci --omit=dev" in df and "package-lock.json" in df, "the lockfile is still the one home"


def test_cassandra_is_on_the_base_where_libxml2_is_fixed_and_drops_pip():
    df = _code(_read("cassandra-bot", "Dockerfile"))
    assert "FROM ubuntu:24.04" in df and "python:3.12-slim" not in df
    assert "pip uninstall -y" in df and "apt-get purge -y python3-pip" in df
    assert "playwright install --with-deps chromium" in df


def test_our_pinned_upstream_images_moved_to_the_fixed_releases():
    t, c = _read("deploy", "tasks", "compose.yml"), _read("deploy", "crm", "compose.yml")
    assert "ghcr.io/usekaneo/kaneo:2.53.0" in t and "kaneo:2.49.0" not in _code(t)
    assert "postgres:16.16-alpine3.25" in t and "postgres:16.16-alpine3.25" in c
    assert "image: postgres:16-alpine\n" not in t + c
    for a in ("tasks", "crm"):
        src = _read("deploy", a, "agent.py")
        assert 'RESTORE_IMAGE = "postgres:16.16-alpine3.25"' in src, "restore must use the same image"
        assert "CRITFIX_OVERRIDE" in src and "/opt/critfix/overrides/" in src


def test_the_tasks_upgrade_backs_up_before_kaneo_migrates():
    src = _read("deploy", "tasks", "agent.py")
    fn = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "cmd_install"][0]
    body = ast.unparse(fn)
    assert body.index("image_changing()") < body.index("cmd_backup()") < body.index("compose(*args")


def test_colt_promtail_is_alloy_with_the_same_job_and_labels():
    for f in ("docker-compose.ghcr.yml", "docker-compose.reuse.yml"):
        s = _code(_read(f))
        assert "grafana/promtail" not in s and "grafana/alloy:v1.23.0" in s and "container_name: colt-promtail" in s
    a = _read("obs", "alloy-reuse.alloy")
    for needle in ('"job"       = "coltbots"', '"container" = "assess-bot"', '"/logs/events.log"',
                   'sys.env("LOKI_URL")', "evt", "bot"):
        assert needle in a, needle


# ------------------------------------------------------------------ the agent's decisions

def test_names_are_parsed_like_docker_does():
    assert agent.repo_of("grafana/loki:3.0.0") == "grafana/loki"
    assert agent.repo_of("postgres:16-alpine") == "postgres"
    assert agent.repo_of("ghcr.io/usekaneo/kaneo:2.53.0") == "ghcr.io/usekaneo/kaneo"
    assert agent.repo_of("localhost:5000/x") == "localhost:5000/x"
    assert agent.tag_of("postgres:16") == "16" and agent.tag_of("caddy") == "latest"


def test_a_fixed_version_is_never_a_major_jump():
    assert agent.pick_fixed("7.0.6", "7.1.0, 6.0.7") == "7.1.0"
    assert agent.pick_fixed("6.0.5", "7.1.0, 6.0.7") == "6.0.7"
    assert agent.pick_fixed("7.5.22", "8.0.2") == "", "tar 7 -> 8 is a major: not patched in place"


TRIVY = {"Results": [
    {"Class": "os-pkgs", "Type": "alpine", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-1", "PkgName": "nginx", "InstalledVersion": "1.30.6-r0",
         "FixedVersion": "1.30.7-r0", "Severity": "CRITICAL", "Status": "fixed"},
        {"VulnerabilityID": "CVE-9", "PkgName": "zlib", "InstalledVersion": "1", "FixedVersion": "2",
         "Severity": "HIGH", "Status": "fixed"}]},
    {"Class": "lang-pkgs", "Type": "node-pkg", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-2", "PkgName": "cross-spawn", "InstalledVersion": "7.0.6",
         "FixedVersion": "7.1.0, 6.0.7", "Severity": "CRITICAL", "Status": "fixed",
         "PkgPath": "app/node_modules/.pnpm/cross-spawn@7.0.6/node_modules/cross-spawn/package.json"}]},
    {"Class": "lang-pkgs", "Type": "gobinary", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-3", "PkgName": "stdlib", "InstalledVersion": "v1.24.6",
         "FixedVersion": "1.24.13", "Severity": "CRITICAL", "Status": "fixed"}]}]}


def test_critical_and_high_count_medium_does_not_and_every_status_counts(monkeypatch):
    found = agent.criticals(TRIVY)
    assert [f["id"] for f in found] == ["CVE-1", "CVE-9", "CVE-2", "CVE-3"]
    monkeypatch.setattr(agent, "SEVERITIES", ("CRITICAL",))
    assert [f["id"] for f in agent.criticals(TRIVY)] == ["CVE-1", "CVE-2", "CVE-3"]
    t = json.loads(json.dumps(TRIVY))
    t["Results"][0]["Vulnerabilities"][1]["Severity"] = "MEDIUM"
    monkeypatch.setattr(agent, "SEVERITIES", ("CRITICAL", "HIGH"))
    assert "CVE-9" not in [f["id"] for f in agent.criticals(t)]


def test_the_derived_image_patches_exactly_what_trivy_named():
    fam, os_pkgs, npm, rest = agent.derive_plan(agent.criticals(TRIVY))
    assert fam == "alpine" and os_pkgs == ["nginx", "zlib"]
    assert npm == [("cross-spawn", "7.1.0", "/app/node_modules/.pnpm/cross-spawn@7.0.6/node_modules/cross-spawn")]
    assert [f["id"] for f in rest] == ["CVE-3"], "a Go binary cannot be patched in place - it is reported"
    df = agent.dockerfile_for("ghcr.io/usekaneo/kaneo:2.53.0", fam, os_pkgs, npm, "node")
    assert "FROM node:22-alpine AS npmfetch" in df and "npm pack --silent cross-spawn@7.1.0" in df
    assert "FROM ghcr.io/usekaneo/kaneo:2.53.0" in df and "apk upgrade --no-cache nginx zlib" in df
    assert "cross-spawn-7.1.0.tgz" in df and df.rstrip().endswith("USER node"), "the original user comes back"


def test_debian_gets_an_only_upgrade():
    df = agent.dockerfile_for("postgres:16", "debian", ["perl-base", "libgnutls30t64"], [], "")
    assert "apt-get install -y --only-upgrade --no-install-recommends libgnutls30t64 perl-base" in df


def test_who_gets_which_remedy():
    def c(project, service, ref):
        return {"project": project, "service": service, "ref": ref}
    assert agent.classify(c("colt-stack", "web", "ghcr.io/x/colt-web:1")) == "pipeline"
    assert agent.classify(c("videodead", "api", "videodead-api")) == "retire"
    assert agent.classify(c("joplin", "db", "postgres:16")) == "pgmigrate"
    assert agent.classify(c("tasks", "postgres", "postgres:16.16-alpine3.25")) == "image"
    assert agent.classify(c("s4biz", "promtail", "grafana/promtail:3.0.0")) == "alloy"
    assert agent.classify(c("tasks", "kaneo", "ghcr.io/usekaneo/kaneo:2.53.0")) == "image"


# ------------------------------------------------------------------ swaps roll back

class Docker:
    """Answers the handful of docker calls swap() makes; records every one."""

    def __init__(self, healthy=True, tag_moved=False):
        self.calls, self.healthy, self.tag_moved = [], healthy, tag_moved

    def __call__(self, args, timeout=0, input=None, env=None):
        self.calls.append(list(args))
        if args[:2] == ["docker", "compose"]:
            return 0, "", ""
        if args[:2] == ["docker", "inspect"] and "{{.State.Status}}" in args[3]:
            return (0, "running|0|healthy\n", "") if self.healthy else (0, "exited|1|\n", "")
        if args[:3] == ["docker", "image", "inspect"]:
            ref = args[-1]
            if ref.startswith("critfix/rollback"):
                return 0, "sha256:old\n", ""
            return 0, ("sha256:new\n" if self.tag_moved else "sha256:old\n"), ""
        return 0, "", ""


def _ctr(**kw):
    c = {"name": "videodead-loki-1", "ref": "grafana/loki:3.0.0", "image_id": "sha256:old",
         "project": "videodead", "service": "loki", "workdir": "/opt/videodead",
         "files": ["/opt/videodead/docker-compose.yml"], "has_health": False, "env": [], "cmd": [],
         "mounts": [], "user": ""}
    c.update(kw)
    return c


def test_a_good_swap_leaves_the_override_and_names_the_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "time", type("T", (), {"time": staticmethod(lambda: 0), "sleep": staticmethod(lambda s: None)}))
    d = Docker()
    monkeypatch.setattr(agent, "sh", d)
    ok, detail = agent.swap(_ctr(), {"image": "grafana/loki:3.6.24"}, reason="r")
    assert ok, detail
    ov = json.load(open(tmp_path / "videodead.yml"))
    assert ov["services"]["loki"]["image"] == "grafana/loki:3.6.24"
    up = [c for c in d.calls if c[:2] == ["docker", "compose"]][0]
    assert up[-7:] == ["up", "-d", "--no-deps", "--no-build", "--pull", "never", "loki"]
    assert up.count("-f") == 2 and str(tmp_path / "videodead.yml") in up, "the project's own files + the override"


def test_a_swap_that_does_not_come_up_is_rolled_back_to_the_image_that_ran(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "time", type("T", (), {"time": staticmethod(lambda: 0), "sleep": staticmethod(lambda s: None)}))
    d = Docker(healthy=False, tag_moved=True)
    monkeypatch.setattr(agent, "sh", d)
    ok, detail = agent.swap(_ctr(ref="caddy:2-alpine", service="cache", name="x"),
                            {"image": "caddy:2-alpine"}, reason="r")
    assert not ok and detail.startswith("rolled back")
    ov = json.load(open(tmp_path / "videodead.yml"))
    assert ov["services"]["cache"]["image"] == "critfix/rollback:x", \
        "the tag was pulled over - only the kept image is the way back"


def test_a_failed_swap_of_a_new_tag_removes_the_override(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "time", type("T", (), {"time": staticmethod(lambda: 0), "sleep": staticmethod(lambda s: None)}))
    monkeypatch.setattr(agent, "sh", Docker(healthy=False))
    ok, _ = agent.swap(_ctr(), {"image": "grafana/loki:3.6.24"}, reason="r")
    assert not ok and not (tmp_path / "videodead.yml").exists()


def test_a_non_compose_container_is_never_swapped(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    ok, detail = agent.swap(_ctr(project="", service=""), {"image": "x"})
    assert not ok and "not a compose container" in detail


def test_the_pipeline_images_are_left_to_the_pipeline(monkeypatch):
    seen = []
    monkeypatch.setattr(agent, "containers", lambda: [_ctr(project="colt-stack", service="web", name="colt-web")])
    monkeypatch.setattr(agent, "current_criticals", lambda c: seen.append(c) or ([], ""))
    monkeypatch.setattr(agent, "save_json", lambda p, d: None)
    monkeypatch.setattr(agent, "make_room", lambda: None)
    monkeypatch.setattr(agent, "os", type("O", (), {"makedirs": staticmethod(lambda *a, **k: None), "path": os.path}))
    assert agent.fix() == [] and seen == []


def test_the_retired_service_is_kept_retired_by_the_timer(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path / "ovr"))
    agent.save_json(agent.STATE, {"retired": {"videodead-api-1": {"why": "w"}}})
    d = Docker()
    monkeypatch.setattr(agent, "sh", d)
    monkeypatch.setattr(agent, "containers", lambda: [_ctr(name="videodead-api-1", service="api")])
    assert agent.reassert() == 1
    assert ["docker", "rm", "videodead-api-1"] in d.calls


def test_the_database_move_never_writes_the_old_volume_and_compares_every_table():
    src = _read("deploy", "critfix", "agent.py")
    fn = [n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "remedy_pgmigrate"][0]
    body = ast.unparse(fn)
    assert "docker volume create" in body.replace("'", '"').replace('", "', " ")
    assert body.index("_exact_counts(c['name']") < body.index("pg_dumpall")
    assert "after != before" in body and "--network" in body
    assert body.index("after != before") < body.index("swap(c, patch")


# ------------------------------------------------------------------ the PC side and the wiring

def test_one_ssh_session_agent_on_stdin_and_the_verdict_is_parsed():
    out = ('== x\nCRITFIX_JSON {"results":[{"name":"tasks-kaneo","ref":"k:2.53.0","ok":false,"to":"critfix/k:1",'
           '"detail":"d","before":2,"left":[["CVE-3","stdlib","fixed","CRITICAL"],["CVE-4","zlib","affected","HIGH"]],"tried":[]}],"unresolved":2}\n')
    seen = {}

    class R:
        returncode, stdout, stderr = 3, out.encode(), b""

    def runner(cmd, **kw):
        seen.update(cmd=cmd, input=kw.get("input"))
        return R()
    assert critfix.run(runner=runner, ssh_cmd=["ssh"], target="root@x") == 3
    assert seen["input"].startswith(b'"""deploy/critfix/agent.py')
    assert "python3 /opt/critfix/agent.py --fix" in seen["cmd"][-1] and "critfix.timer" in seen["cmd"][-1]
    lines = critfix.render(critfix.parse(out))
    assert "[!!] tasks-kaneo" in lines[0] and "CRITICAL   1  HIGH    1" in lines[0]
    assert "CRITICAL left: CVE-3 stdlib" in lines[1]
    assert lines[-1].strip() == ("LEFT  CRITICAL 1 (fixable 1, no fix published 0)   "
                                 "HIGH 1 (fixable 0, no fix published 1)")


def test_no_answer_is_never_read_as_clean():
    class R:
        returncode, stdout, stderr = 255, b"", b"ssh: connect to host"
    assert critfix.run(runner=lambda *a, **k: R(), ssh_cmd=["ssh"], target="x") == 2


def test_ship_runs_critfix_after_the_cve_watch():
    s = _read("ship.py")
    assert s.index('"cvewatch.py"), "--send"]') < s.index('"critfix.py")]')


def test_promtail_env_is_expanded_the_way_promtail_did_it():
    """22 Dec run: Alloy's converter refused --extra-args, so two promtails stayed on 3.0.0."""
    text = "url: ${LOKI_URL}\nother: ${MISSING:-fallback}\nempty: ${NOPE}\nkeep: $PLAIN\n"
    out = agent.expand_env(text, ["LOKI_URL=http://loki:3100/loki/api/v1/push", "X=1"])
    assert out == "url: http://loki:3100/loki/api/v1/push\nother: fallback\nempty: \nkeep: $PLAIN\n"
    src = _read("deploy", "critfix", "agent.py")
    assert "--extra-args" not in _code(src), "the converter rejects it"


def test_room_is_made_before_any_pull_and_tagged_images_are_kept(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "disk_free_gb", lambda path="/": 2.0)
    monkeypatch.setattr(agent, "sh", lambda a, **k: calls.append(a) or (0, "", ""))
    agent.make_room()
    assert ["docker", "image", "prune", "-f"] in calls, "dangling images only"
    assert not any("-a" in c for c in calls if c[:3] == ["docker", "image", "prune"]), "never prune tagged images"
    fn = [n for n in ast.walk(ast.parse(_read("deploy", "critfix", "agent.py")))
          if isinstance(n, ast.FunctionDef) and n.name == "fix"][0]
    body = ast.unparse(fn)
    assert body.index("make_room()") < body.index("enumerate(todo)")


def test_progress_line_has_bar_percent_count_and_time(capsys):
    agent.progress(3, 12, agent.time.time() - 125, "measuring x")
    out = capsys.readouterr().out
    assert out.startswith("[#####...............]  25%  3/12  02:05  measuring x")


def test_gosu_leaves_with_its_go_stdlib():
    crits = [{"id": "CVE-G", "pkg": "stdlib", "installed": "v1.24.6", "fixed": "1.26.12", "status": "fixed",
              "class": "lang-pkgs", "type": "gobinary", "path": "usr/local/bin/gosu", "severity": "CRITICAL"},
             {"id": "CVE-O", "pkg": "busybox", "installed": "1", "fixed": "2", "status": "fixed",
              "class": "os-pkgs", "type": "alpine", "path": "", "severity": "HIGH"}]
    fam, os_pkgs, npm, rest = agent.derive_plan(crits)
    assert rest == [] and "gosu" in os_pkgs
    df = agent.dockerfile_for("postgres:16.16-alpine3.25", fam, os_pkgs, npm, "")
    assert "apk add --no-cache su-exec" in df and "ln -s /sbin/su-exec /usr/local/bin/gosu" in df
    assert "apk upgrade --no-cache busybox" in df and "upgrade --no-cache busybox gosu" not in df
