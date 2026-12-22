"""critfix: every CRITICAL in a running container, fixed - and the images we build, fixed at source.

No docker and no droplet: the agent's decisions are pure functions over trivy's own JSON shape, and
its docker calls go through `sh`, which the tests replace with a recorder that answers like docker.
"""
import ast
import importlib.util
import json
import os
import re
import sys

import pytest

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
    final = df[df.rindex("\nFROM "):]
    assert final.startswith("\nFROM ubuntu:24.04"), "Debian 13 had 65 HIGH with no fixed package"
    apt = [ln for ln in final.splitlines() if "apt-get install" in ln]
    assert apt and not any(w in apt[0].split() for w in ("nodejs", "npm")), apt
    assert "tzdata" in apt[0].split() and "/usr/local/bin/python" in final
    assert "COPY --from=deck /usr/local/bin/node" in final
    assert final.index("-r engine-requirements.txt") < final.index("pip uninstall -y") < final.index("purge -y python3-pip")
    assert "npm ci --omit=dev" in df and "package-lock.json" in df, "the lockfile is still the one home"


def test_ubuntu_images_install_the_pinned_pip_beside_debians():
    """Rollout 22 Dec 2026 HALTED on all three projects: the manifests pin pip==26.2.0, and on
    ubuntu:24.04 pip tried to REPLACE python3-pip's 24.0 ("Cannot uninstall pip 24.0, RECORD file
    not found ... installed by debian"). The MANIFEST install itself carries --ignore-installed, so
    nothing Ubuntu installed is ever uninstalled by pip, and no package is named on the line."""
    for parts in (("webapp", "Dockerfile"), ("cassandra-bot", "Dockerfile"),
                  ("jobhuntwow-app", "Dockerfile.web")):
        if not os.path.exists(os.path.join(ROOT, *parts)):
            continue   # jobhuntwow-app is gitignored here: absent from a fresh checkout
        final = _code(_read(*parts))
        final = final[final.rindex("FROM "):]
        if not final.startswith("FROM ubuntu"):
            continue
        inst = [ln for ln in final.splitlines() if "pip3 install" in ln and "-r " in ln]
        assert inst and all("--ignore-installed" in ln for ln in inst), (parts, inst)
        assert final.index("--ignore-installed") < final.index("pip uninstall -y"), parts


def test_cassandra_is_on_the_base_where_libxml2_is_fixed_and_drops_pip():
    df = _code(_read("cassandra-bot", "Dockerfile"))
    assert "FROM ubuntu:24.04" in df and "python:3.12-slim" not in df
    assert "pip uninstall -y" in df and "apt-get purge -y python3-pip" in df
    assert "playwright install --with-deps chromium" in df


def test_every_image_we_build_refreshes_its_os_packages_by_a_committed_date():
    """A cached `apt-get upgrade` upgrades nothing: the date in the file is what invalidates the layer."""
    for d in ("webapp", "assess-bot", "cassandra-bot"):
        df = _code(_read(d, "Dockerfile"))
        final = df[df.rindex("FROM "):]
        assert re.search(r"ARG OS_PATCH_LEVEL=\d{4}-\d\d-\d\d", final), d
        assert final.index("ARG OS_PATCH_LEVEL") < final.index("$OS_PATCH_LEVEL") < final.index("apt-get upgrade -y"), d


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
    assert body.index("after != before") < body.index("swap(dict(c, origin=upstream), patch")


def _f(pkg, installed, fixed, path="", typ="node-pkg", cls="lang-pkgs", cve="CVE-X"):
    return {"id": cve, "pkg": pkg, "installed": installed, "fixed": fixed, "status": "fixed" if fixed else "affected",
            "class": cls, "type": typ, "path": path}


def test_one_directory_gets_the_release_that_fixes_every_finding():
    """ever-jobs, 22 Dec: undici had CVEs fixed in 7.29.1 and in 7.30.1; the last one listed won."""
    p = "app/node_modules/undici/package.json"
    for order in (("7.30.1, 8.12.2", "7.29.1, 8.10.2"), ("7.29.1, 8.10.2", "7.30.1, 8.12.2")):
        _, _, npm, rest = agent.derive_plan([_f("undici", "7.29.0", x, p) for x in order])
        assert npm == [("undici", "7.30.1", "/app/node_modules/undici")] and rest == []


NPM_TAR = _f("tar", "7.5.22", "8.0.2", "usr/local/lib/node_modules/npm/node_modules/tar/package.json")
NPM_NOFIX = _f("promzard", "3.0.1", "", "usr/local/lib/node_modules/npm/node_modules/promzard/package.json")


def test_the_bundled_npm_is_removed_only_where_nothing_calls_it():
    fam, os_pkgs, npm, rest = agent.derive_plan([NPM_TAR, NPM_NOFIX], npm_unused=True)
    assert os_pkgs == [agent.NO_NPM] and not npm and not rest
    df = agent.dockerfile_for("crm-warpdrive:v2.31.1", fam, os_pkgs, npm, "node")
    assert "rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx" in df
    assert "apk" not in df and "apt-get" not in df, "it is not an OS package"
    _, os_pkgs, _, rest = agent.derive_plan([NPM_TAR, NPM_NOFIX], npm_unused=False)
    assert os_pkgs == [] and len(rest) == 2, "kept, and reported"
    # an application's own copy is never touched by this
    _, os_pkgs, _, _ = agent.derive_plan([_f("tar", "7.5.22", "8.0.2", "app/node_modules/tar/package.json")], True)
    assert os_pkgs == []


def test_a_start_command_or_script_that_calls_npm_keeps_it(monkeypatch):
    def script(text, rc=0):
        return lambda args, **k: (rc, text + "\nCRITFIX_READ\n", "")
    monkeypatch.setattr(agent, "sh", script("#!/bin/sh\n# run npm start\nexec node dist/main.js"))
    assert agent.npm_unused("x", ["docker-entrypoint.sh", "node", "dist/main.js"])
    assert not agent.npm_unused("x", ["npm", "start"])
    assert not agent.npm_unused("x", ["sh", "-c", "npx prisma migrate deploy && node a.js"])
    monkeypatch.setattr(agent, "sh", script("#!/bin/sh\npnpm run migrate\nexec node a.js"))
    assert not agent.npm_unused("x", ["./start.sh"])
    monkeypatch.setattr(agent, "sh", lambda args, **k: (125, "", "no sh in image"))
    assert not agent.npm_unused("x", ["node", "a.js"]), "unreadable is not unused"


def test_gosu_is_recognised_in_a_real_trivy_report():
    """trivy leaves PkgPath empty for Go binaries: the file is the result's Target."""
    rep = {"Results": [{"Class": "lang-pkgs", "Type": "gobinary", "Target": "usr/local/bin/gosu", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-2025-68121", "PkgName": "stdlib", "InstalledVersion": "v1.24.6",
         "FixedVersion": "1.24.13", "Severity": "CRITICAL", "Status": "fixed"}]}]}
    _, os_pkgs, _, rest = agent.derive_plan(agent.criticals(rep))
    assert os_pkgs == ["gosu"] and rest == []
    rep["Results"][0]["Target"] = "usr/bin/caddy"
    _, os_pkgs, _, rest = agent.derive_plan(agent.criticals(rep))
    assert os_pkgs == [] and len(rest) == 1


def test_a_second_swap_keeps_what_the_first_one_set(tmp_path, monkeypatch):
    """joplin-db runs on the volume its migration restored into. An image-only override in its place
    would start it on the OLD volume, with the old data."""
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "time", type("T", (), {"time": staticmethod(lambda: 0), "sleep": staticmethod(lambda s: None)}))
    first = {"services": {"db": {"image": "postgres:16.16-alpine3.25", "volumes": ["critfix_pgdata:/var/lib/postgresql/data"],
                                 "labels": {"critfix.for": "postgres:16"}}},
             "volumes": {"critfix_pgdata": {"external": True, "name": "critfix_joplin_pg16_alpine"}}}
    c = _ctr(name="joplin-db", project="joplin", service="db", ref="postgres:16.16-alpine3.25")
    for healthy_, image in ((True, "critfix/postgres:new"), (False, "critfix/rollback:joplin-db")):
        agent.write_ovr("joplin", json.loads(json.dumps(first)))
        monkeypatch.setattr(agent, "sh", Docker(healthy=healthy_, tag_moved=not healthy_))
        ok, _ = agent.swap(c, {"image": "critfix/postgres:new"}, reason="r")
        ov = json.load(open(tmp_path / "joplin.yml"))
        assert ok is healthy_ and ov["services"]["db"]["image"] == image
        assert ov["services"]["db"]["volumes"] == ["critfix_pgdata:/var/lib/postgresql/data"]
        assert ov["services"]["db"]["labels"]["critfix.for"] == "postgres:16"
        assert ov["volumes"]["critfix_pgdata"]["name"] == "critfix_joplin_pg16_alpine"


def test_a_database_that_lost_its_migrated_volume_is_migrated_again(tmp_path, monkeypatch):
    """Measured 22 Dec 09:44: joplin-db was patched with an override that no longer named its volume."""
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    c = _ctr(name="joplin-db", project="joplin", service="db", ref="critfix/postgres:d7edc0b9ad05",
             origin="postgres:16.16-alpine3.25")
    vols = {"critfix_pgdata": {"external": True, "name": "critfix_joplin_pg16_alpine"}}
    agent.write_ovr("joplin", {"services": {"db": {"image": c["ref"]}}, "volumes": vols})
    assert agent.classify(c) == "pgmigrate"
    agent.write_ovr("joplin", {"services": {"db": {"image": c["ref"], "volumes": ["critfix_pgdata:/d"]}}, "volumes": vols})
    assert agent.classify(c) == "image", "mounted: nothing to repair"
    other = _ctr(name="crm-postgres", project="crm", service="postgres", ref="critfix/postgres:1", origin="postgres:16")
    agent.write_ovr("crm", {"services": {"postgres": {"image": "critfix/postgres:1"}}})
    assert agent.classify(other) == "image", "never migrated: nothing to repair"
    fn = [n for n in ast.walk(ast.parse(_read("deploy", "critfix", "agent.py")))
          if isinstance(n, ast.FunctionDef) and n.name == "remedy_pgmigrate"][0]
    body = ast.unparse(fn)
    assert body.index("'inspect', vol") < body.index("'create', vol"), "an existing volume is never restored over"


def test_the_origin_of_a_patched_container_is_read_from_its_own_stack(tmp_path, monkeypatch):
    """The second critfix run overwrote the only record; the stack's compose file still knows."""
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "_COMPOSE", {})
    raw = [{"Name": "/videodead-caddy-1", "Image": "sha256:1", "Mounts": [], "Config": {"Image": "critfix/caddy:e5", "Labels": {
        "com.docker.compose.project": "videodead", "com.docker.compose.service": "caddy",
        "com.docker.compose.project.config_files": "/opt/v/docker-compose.yml,%s/videodead.yml" % agent.OVR_DIR}}}]
    asked = []

    def sh(args, **k):
        if "config" in args:
            asked.append(args)
            return 0, json.dumps({"services": {"caddy": {"image": "caddy:2-alpine"}}}), ""
        return 0, ("id\n" if args[1] == "ps" else json.dumps(raw)), ""
    monkeypatch.setattr(agent, "sh", sh)
    assert agent.containers()[0]["origin"] == "caddy:2-alpine"
    assert not any("overrides" in a for a in asked[0]), "our own override would only name our image"
    assert agent.repo_of("caddy:2-alpine") in agent.REBUILDS["caddy"]["match"]


def test_our_own_override_is_never_repeated_as_a_project_file(monkeypatch):
    """After a rollback the override file is gone; a `-f` for it would make every later compose fail."""
    files = "/opt/x/docker-compose.yml,%s/x.yml" % agent.OVR_DIR
    raw = [{"Name": "/a", "Image": "sha256:1", "Mounts": [], "Config": {"Image": "redis:7", "Labels": {
        "com.docker.compose.project": "x", "com.docker.compose.service": "a",
        "com.docker.compose.project.config_files": files}}}]
    monkeypatch.setattr(agent, "sh", lambda args, **k: (0, "id\n" if args[1] == "ps" else json.dumps(raw), ""))
    assert agent.containers()[0]["files"] == ["/opt/x/docker-compose.yml"]


def test_one_restart_while_starting_is_not_a_crash_loop(monkeypatch):
    def run(states):
        it = iter(states)
        last = [states[-1]]

        def sh(args, **k):
            last[0] = next(it, last[0])
            return 0, last[0] + "\n", ""
        clock = [0]
        monkeypatch.setattr(agent, "sh", sh)
        monkeypatch.setattr(agent, "time", type("T", (), {
            "time": staticmethod(lambda: clock[0]), "sleep": staticmethod(lambda s: clock.__setitem__(0, clock[0] + s))}))
        return agent.healthy("x", False)[0]
    assert run(["running|0|", "restarting|1|", "running|1|", "running|1|", "running|1|"])
    assert not run(["running|%d|" % i for i in range(40)]), "a loop keeps counting"
    assert not run(["exited|0|"])


def test_the_hourly_timer_never_undoes_an_upgrade(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path / "ovr"))
    ov = {"services": {"loki": {"image": "critfix/loki:p", "labels": {"critfix.for": "grafana/loki:3.0.0"}}}}
    monkeypatch.setattr(agent, "sh", Docker(tag_moved=True))
    # reverted to the image the patch was made for: put back
    agent.write_ovr("videodead", json.loads(json.dumps(ov)))
    monkeypatch.setattr(agent, "containers", lambda: [_ctr()])
    assert agent.reassert() == 1
    # the stack moved to a newer release: left alone, and the stale patch is forgotten
    monkeypatch.setattr(agent, "containers", lambda: [_ctr(ref="grafana/loki:3.9.0")])
    assert agent.reassert() == 0 and not os.path.exists(agent.ovr_path("videodead"))


def test_a_patched_container_still_finds_newer_upstream_releases(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    agent.save_json(agent.STATE, {"last_fix": {"results": [{"name": "k", "ref": "ghcr.io/usekaneo/kaneo:2.53.0"}]}})
    assert agent._first_origin("k", "critfix/kaneo:1") == "ghcr.io/usekaneo/kaneo:2.53.0"
    assert agent._first_origin("k", "redis:7") == "redis:7"
    # and a later run, whose results name the critfix image, does not forget it
    st = agent.load_json(agent.STATE, {})
    st["origins"] = agent.origins(st)
    st["last_fix"] = {"results": [{"name": "k", "ref": "critfix/kaneo:1"}]}
    assert agent.origins(st)["k"] == "ghcr.io/usekaneo/kaneo:2.53.0"


def test_the_fewest_findings_win_and_a_failed_swap_tries_the_next(monkeypatch):
    A, B = _f("a", "1", "2", cve="CVE-A"), _f("b", "1", "2", cve="CVE-B")
    found = {"grafana/loki:3.7.11": [A], "grafana/loki:3.6.24": [A, B], "go": []}
    ids = {"grafana/loki:3.0.0": "sha256:old", "grafana/loki:3.7.11": "1", "grafana/loki:3.6.24": "2", "go": "3"}
    monkeypatch.setattr(agent, "keep_rollback", lambda c: "")
    monkeypatch.setattr(agent, "pull", lambda ref: (True, ""))
    monkeypatch.setattr(agent, "image_id", lambda ref: ids.get(ref, ""))
    monkeypatch.setattr(agent, "scan", lambda ref: (found[ref], ""))
    monkeypatch.setattr(agent, "derive", lambda *a: ("", "nothing"))
    monkeypatch.setattr(agent, "rebuilt_image", lambda name: ("go", "") if name == "loki" else ("", "?"))
    tried = []

    def swap(c, patch, reason=""):
        tried.append(patch["image"])
        return (patch["image"] != "go"), "x"
    monkeypatch.setattr(agent, "swap", swap)
    r = agent.remedy_image(_ctr(), [A, B, A])
    assert tried == ["go", "grafana/loki:3.7.11"] and r["to"] == "grafana/loki:3.7.11" and not r["ok"]


def test_promtail_goes_to_alloy_even_when_alloy_is_not_spotless():
    fn = [n for n in ast.walk(ast.parse(_read("deploy", "critfix", "agent.py")))
          if isinstance(n, ast.FunctionDef) and n.name == "remedy_alloy"][0]
    body = ast.unparse(fn)
    assert "len(found) >= len(cur)" in body and "--extra-args" not in body, "the converter refuses extra args"


def test_tidy_removes_only_what_the_agent_made_and_nothing_uses(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    agent.write_ovr("p", {"services": {"s": {"image": "critfix/kept:1"}}})
    monkeypatch.setattr(agent, "containers", lambda: [_ctr(ref="critfix/running:1", image_id="sha256:r")])
    calls = []

    def sh(args, **k):
        calls.append(args)
        if args[:2] == ["docker", "images"]:
            return 0, "critfix/kept:1\ncritfix/running:1\ncritfix/rollback:x\ncritfix/old:1\n", ""
        return 0, "sha256:other\n", ""
    monkeypatch.setattr(agent, "sh", sh)
    monkeypatch.setattr(agent, "_PULLED", {"grafana/loki:3.7.11"})
    agent.tidy()
    assert [c[2] for c in calls if c[:2] == ["docker", "rmi"]] == ["critfix/old:1", "grafana/loki:3.7.11"]
    assert not [c for c in calls if "--force" in c or "volume" in c or "-a" in c]


# ------------------------------------------------------------------ Go releases rebuilt

def _rebuild():
    spec = importlib.util.spec_from_file_location("critfix_rebuild", os.path.join(ROOT, "deploy", "critfix", "rebuild.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_runner_publishes_what_the_droplet_downloads():
    names = {x["name"]: x["release"] for x in _rebuild().matrix()["include"]}
    assert set(names) == set(agent.REBUILDS)
    for n, rel in names.items():
        assert agent.rebuild_urls(n)[0] == "%s/%s/%s.tar.gz" % (agent.RELEASES, rel, n)
    if not os.path.exists(critfix.GO_WORKFLOW):
        pytest.skip("go-rebuild.yml is not in this checkout: nothing publishes, so critfix does not wait")
    wf = _read(".github", "workflows", "go-rebuild.yml")
    assert "rebuild.py --matrix" in wf and wf.rindex('"$F.sha256" --clobber') > wf.rindex('"$F" --clobber')


def test_critfix_waits_for_builds_only_when_something_builds_them(tmp_path, monkeypatch):
    monkeypatch.setattr(critfix, "GO_WORKFLOW", str(tmp_path / "go-rebuild.yml"))
    assert "CRITFIX_REBUILD_WAIT_S=0 python3 /opt/critfix/agent.py --fix" in critfix.remote_script()
    (tmp_path / "go-rebuild.yml").write_bytes(b"x")
    assert "CRITFIX_REBUILD_WAIT_S=900 python3 /opt/critfix/agent.py --fix" in critfix.remote_script()


def test_every_rebuild_is_pinned_to_a_commit_and_an_image():
    for n, s in agent.REBUILDS.items():
        assert re.fullmatch(r"[0-9a-f]{40}", s["commit"]) and s["tag"].startswith("v"), n
        assert agent.tag_of(s["image"]) not in ("latest", ""), n
        assert all("@v" in g for g in s["get"] + s["try"]), n
    src = _read("deploy", "critfix", "rebuild.py")
    assert "refusing to build" in src and '"GOTOOLCHAIN": "local"' in src


def test_changing_an_entry_changes_the_release(monkeypatch):
    before = agent.rebuild_key("caddy")
    monkeypatch.setitem(agent.REBUILDS, "caddy", dict(agent.REBUILDS["caddy"], get=[]))
    assert agent.rebuild_key("caddy") != before


GOINFO = """/x/caddy: go1.27.5
\tpath\tgithub.com/caddyserver/caddy/v2/cmd/caddy
\tdep\tgolang.org/x/net\tv0.64.0\th1:a=
\tdep\tgithub.com/klauspost/compress\tv1.20.5\th1:b=
"""


def test_a_binary_must_prove_how_it_was_built():
    p = _rebuild().proves
    assert p(GOINFO, "1.27.5", ["golang.org/x/net@v0.64.0", "example.com/not-linked@v9.0.0"]) == []
    assert p(GOINFO, "1.27.50", []) and p(GOINFO.replace("go1.27.5", "go1.27.4"), "1.27.5", [])
    assert p(GOINFO, "1.27.5", ["golang.org/x/net@v0.65.0"]) == ["golang.org/x/net is v0.64.0, wanted v0.65.0"]
    assert p("", "1.27.5", [])


def test_a_download_with_the_wrong_checksum_or_extra_files_is_not_used(tmp_path, monkeypatch):
    import hashlib
    import io
    import tarfile

    def tgz(names):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz") as tf:
            for n in names:
                ti = tarfile.TarInfo(n)
                ti.size = 3
                tf.addfile(ti, io.BytesIO(b"bin"))
        return b.getvalue()
    monkeypatch.setattr(agent, "WORK", str(tmp_path))
    monkeypatch.setattr(agent, "pull", lambda ref: (True, ""))
    monkeypatch.setattr(agent, "image_id", lambda ref: "")
    built = []

    def go(data, sha=None):
        def sh(args, **k):
            if args[0] == "curl":
                with open(args[args.index("-o") + 1], "wb") as fh:
                    fh.write((sha or hashlib.sha256(data).hexdigest()).encode() if args[-1].endswith(".sha256") else data)
            elif "build" in args:
                built.append(open(os.path.join(args[-1], "Dockerfile")).read())
            return 0, "", ""
        monkeypatch.setattr(agent, "sh", sh)
        return agent.rebuilt_image("loki")
    ref, why = go(tgz(["usr/bin/loki"]))
    assert ref == "critfix/go-loki:" + agent.rebuild_key("loki") and why == ""
    assert built == ["FROM grafana/loki:3.6.24\nCOPY root/usr/bin/loki /usr/bin/loki\n"]
    assert go(tgz(["usr/bin/loki"]), sha="0" * 64)[1].startswith("checksum mismatch")
    assert "unexpected files" in go(tgz(["usr/bin/loki", "../../etc/cron.d/x"]))[1]
    assert len(built) == 1


# ------------------------------------------------------------------ a version bump beats an old patch

def test_tasks_and_crm_drop_an_override_made_for_another_version(tmp_path, monkeypatch):
    for name, image, env in (("tasks", "ghcr.io/usekaneo/kaneo:2.53.0", ""), ("crm", "crm-warpdrive:v2.31.1", "CRM_TAG=v2.31.1\n")):
        sp = importlib.util.spec_from_file_location(name + "_agent_cf", os.path.join(ROOT, "deploy", name, "agent.py"))
        m = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(m)
        ovr, envf = tmp_path / (name + ".yml"), tmp_path / (name + ".env")
        envf.write_bytes(env.encode())
        monkeypatch.setattr(m, "CRITFIX_OVERRIDE", str(ovr))
        monkeypatch.setattr(m, "COMPOSE", os.path.join(ROOT, "deploy", name, "compose.yml"))
        monkeypatch.setattr(m, "ENV", str(envf))
        assert m.critfix_override() == []

        def put(base):
            ovr.write_bytes(json.dumps({"services": {"s": {"image": "critfix/x:1", "labels": {"critfix.base": base}}}}).encode())
        put(image)
        assert m.critfix_override() == ["-f", str(ovr)], name
        put(image[:-1] + "9")
        assert m.critfix_override() == [], name
        ovr.write_bytes(b"{not json")
        assert m.critfix_override() == [], name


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


def test_a_dockerfile_change_reaches_the_bots(tmp_path):
    """22 Dec: the cassandra fix was committed, shipped twice, and never built."""
    import shutil

    import deploy
    for item in deploy.BOTS_INCLUDE:
        src = os.path.join(ROOT, item)
        if item == "hermes-skills":
            continue
        if os.path.isdir(src):
            shutil.copytree(src, tmp_path / item)
        else:
            shutil.copy(src, tmp_path / item)
    base = deploy.bots_inputs_hash(str(tmp_path))
    assert base == deploy.bots_inputs_hash()
    df = tmp_path / "cassandra-bot" / "Dockerfile"
    data = df.read_bytes().replace(b"\r\n", b"\n")
    df.write_bytes(data.replace(b"\n", b"\r\n"))
    assert deploy.bots_inputs_hash(str(tmp_path)) == base, "a Windows checkout is the same input"
    df.write_bytes(data + b"# x\n")
    assert deploy.bots_inputs_hash(str(tmp_path)) != base
    y = _read("docker-compose.reuse.yml")
    assert y.count("colt.inputs=${BOTS_INPUTS:-}") == 3 and "BOTS_INPUTS={h}" in _read("deploy.py")


def test_ship_asks_the_running_bots_what_they_were_built_from():
    fns = {n.name: ast.unparse(n) for n in ast.walk(ast.parse(_read("ship.py"))) if isinstance(n, ast.FunctionDef)}
    ask, do = fns["bots_not_built_from_this_repo"], fns["do_bots"]
    assert "colt.inputs" in ask and "bots_inputs_hash()" in ask
    assert do.index("bots_not_built_from_this_repo()") < do.index("not stale") < do.index("deploy.py")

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
