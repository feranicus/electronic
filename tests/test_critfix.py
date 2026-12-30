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

@pytest.fixture(autouse=True)
def _a_disk_with_room(monkeypatch):
    """These tests are about the repair, not about how full this machine is. A test about a full disk says so itself."""
    monkeypatch.setattr(agent.shutil, "disk_usage", lambda p: __import__("collections").namedtuple("U", "total used free")(10**11, 10**10, 9 * 10**10))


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
    # 25 Dec 2026: xmldom 0.8.13 got 0.9.11, and samlify no longer loaded. Below 1.0 the minor is the major.
    assert agent.pick_fixed("0.8.13", "0.9.11, 0.8.14") == "0.8.14" and agent.pick_fixed("0.8.10", "0.8.15, 0.9.12") == "0.8.15"
    assert agent.pick_fixed("0.2.2", "0.5.1") == "0.5.1", "the only fix there is; the build still proves that it loads"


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
    assert "FROM node:22-alpine AS npmfetch" in df and "--install-strategy=nested" in df and "cross-spawn@7.1.0" in df
    assert "FROM ghcr.io/usekaneo/kaneo:2.53.0" in df and "apk upgrade --no-cache nginx zlib" in df
    assert df.index("prove.mjs before") < df.index("rm -rf '/app/node_modules/.pnpm/cross-spawn") < df.index("prove.mjs after")
    assert df.rstrip().endswith("USER node"), "the original user comes back"


def test_debian_gets_an_only_upgrade():
    df = agent.dockerfile_for("postgres:16", "debian", ["perl-base", "libgnutls30t64"], [], "")
    assert "apt-get install -y --only-upgrade --no-install-recommends libgnutls30t64 perl-base" in df


def test_who_gets_which_remedy():
    def c(project, service, ref):
        return {"project": project, "service": service, "ref": ref}
    assert agent.classify(c("colt-stack", "web", "ghcr.io/x/colt-web:1")) == "pipeline"
    assert agent.classify(c("colt-stack", "promtail", "grafana/alloy:v1.23.0")) == "image", "nobody builds this one"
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
        if args[:2] == ["docker", "inspect"] and len(args) == 3:          # the whole container: no page to look at here
            return 0, "[{}]", ""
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
    monkeypatch.setattr(agent, "containers", lambda **k: [_ctr(project="colt-stack", service="web", name="colt-web")])
    monkeypatch.setattr(agent, "current_criticals", lambda c: seen.append(c) or ([], ""))
    monkeypatch.setattr(agent, "save_json", lambda p, d: None)
    monkeypatch.setattr(agent, "make_room", lambda: None)
    monkeypatch.setattr(agent, "host_remedies", lambda: [])       # a test never touches the machine it runs on
    monkeypatch.setattr(agent, "os", type("O", (), {"makedirs": staticmethod(lambda *a, **k: None), "path": os.path}))
    assert agent.fix() == [] and seen == []


def test_the_retired_service_is_kept_retired_by_the_timer(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path / "ovr"))
    agent.save_json(agent.STATE, {"retired": {"videodead-api-1": {"why": "w"}}})
    d = Docker()
    monkeypatch.setattr(agent, "sh", d)
    monkeypatch.setattr(agent, "containers", lambda **k: [_ctr(name="videodead-api-1", service="api")])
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
    monkeypatch.setattr(agent, "backup_first", lambda c, image="": (True, "proved"))
    monkeypatch.setattr(agent, "_exact_counts", lambda n, u: ("joplin public.items 3", ""))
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
    monkeypatch.setattr(agent, "containers", lambda **k: [_ctr()])
    assert agent.reassert() == 1
    # the stack moved to a newer release: left alone, and the stale patch is forgotten
    monkeypatch.setattr(agent, "containers", lambda **k: [_ctr(ref="grafana/loki:3.9.0")])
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
    monkeypatch.setattr(agent, "rehearse", lambda c, image: (True, "ok"))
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
    monkeypatch.setattr(agent, "containers", lambda **k: [_ctr(ref="critfix/running:1", image_id="sha256:r")])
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
        # what it is laid over: an image, or the exact version of a plugin or a program on the server
        assert agent.tag_of(s["image"]) not in ("latest", "") if s["match"] else s["tag"] == "v" + s["version"], n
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
    assert critfix.run(runner=runner, ssh_cmd=["ssh"], target="root@x") == critfix.CRITICAL_LEFT == 6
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
    care = s[s.index("def aftercare("):]
    assert care.index('"cvewatch.py"), "--send"]') < care.index("run_critfix()")
    run = s[s.index("def run_critfix("):s.index("def do_twin_os(")]
    assert '"critfix.py")], timeout=5700' in run and '"--send"' in run, "the repair, then the report again"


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


# ------------------------------------------------------------------ 23 Dec 2026: the server itself, and what lied

def test_the_gosu_removal_is_a_layer_of_its_own():
    """Reproduced with trivy 0.69.3 and 0.77.0 on a hand-made image: a file replaced by a symlink in ONE
    layer is still reported from the layer below; removed in one layer and linked in the next, it is not."""
    df = agent.dockerfile_for("postgres:16.16-alpine3.25", "", ["gosu"], [], "")
    runs = [ln for ln in df.splitlines() if ln.startswith("RUN ")]
    rm = [i for i, r in enumerate(runs) if "rm -f /usr/local/bin/gosu" in r]
    ln = [i for i, r in enumerate(runs) if "ln -s /sbin/su-exec /usr/local/bin/gosu" in r]
    assert len(rm) == len(ln) == 1 and rm[0] < ln[0]


def _plug(name, cve="CVE-2026-97044"):
    return _f("stdlib", "v1.27.4", "1.27.5", agent.GRAFANA_BUNDLED + name + "/gpx_x_linux_amd64", "gobinary", cve=cve)


def _grafana(tmp_path, types):
    import sqlite3
    con = sqlite3.connect(str(tmp_path / "grafana.db"))
    con.execute("CREATE TABLE data_source (type TEXT)")
    con.executemany("INSERT INTO data_source VALUES (?)", [(t,) for t in types])
    con.commit()
    con.close()
    return _ctr(name="videodead-grafana-1", ref="grafana/grafana:latest", service="grafana",
                mounts=[{"Source": str(tmp_path), "Destination": "/var/lib/grafana"}])


def test_only_grafana_plugins_no_data_source_uses_are_removed(tmp_path):
    c = _grafana(tmp_path, ["loki", "prometheus", "postgres"])
    found = [_plug(n) for n in ("loki", "prometheus", "mssql", "grafana-postgresql-datasource", "tempo", "mssql")]
    dirs = agent.unused_plugins(c, found)
    assert dirs == (agent.GRAFANA_BUNDLED + "mssql", agent.GRAFANA_BUNDLED + "tempo")
    fam, os_pkgs, npm, rest = agent.derive_plan(found, False, dirs)
    assert len(rest) == 3 and not npm, "the plugins in use stay, and stay reported"
    df = agent.dockerfile_for("grafana/grafana:latest", fam, os_pkgs, npm, "472")
    assert "RUN rm -rf '/%smssql' '/%stempo'" % (agent.GRAFANA_BUNDLED, agent.GRAFANA_BUNDLED) in df
    assert "apk" not in df and df.rstrip().endswith("USER 472")


def test_an_unreadable_grafana_loses_nothing(tmp_path):
    c = _ctr(ref="grafana/grafana:latest", mounts=[{"Source": str(tmp_path), "Destination": "/var/lib/grafana"}])
    assert agent.unused_plugins(c, [_plug("mssql")]) == (), "no database file"
    (tmp_path / "grafana.db").write_bytes(b"not a database, and longer than a header " * 40)
    assert agent.unused_plugins(c, [_plug("mssql")]) == ()
    (tmp_path / "grafana.db").unlink()
    assert agent.unused_plugins(_grafana(tmp_path, []), [_plug("mssql")]) == (), "no data source at all is no answer"
    pg = dict(_ctr(ref="grafana/grafana:latest"), env=["GF_DATABASE_TYPE=postgres"])
    assert agent.unused_plugins(pg, [_plug("mssql")]) == ()
    assert agent.unused_plugins(_ctr(), [_plug("mssql")]) == (), "another image"


KERNEL = ["linux-base", "linux-headers-6.8.0-151", "linux-headers-6.8.0-151-generic", "linux-headers-6.8.0-155",
          "linux-headers-6.8.0-155-generic", "linux-headers-generic", "linux-headers-virtual",
          "linux-image-6.8.0-151-generic", "linux-image-6.8.0-155-generic", "linux-image-virtual", "linux-libc-dev",
          "linux-modules-6.8.0-151-generic", "linux-modules-6.8.0-155-generic", "linux-tools-6.8.0-151-generic",
          "linux-tools-6.8.0-155", "linux-tools-common", "linux-virtual"]


def test_the_running_kernel_and_its_updates_stay():
    drop, keep = agent.kernel_plan(KERNEL, "6.8.0-155-generic")
    assert keep == ["linux-base", "linux-image-6.8.0-155-generic", "linux-image-virtual", "linux-modules-6.8.0-155-generic"]
    assert "linux-image-6.8.0-151-generic" in drop and "linux-libc-dev" in drop
    # a newer kernel waits for its reboot
    drop, keep = agent.kernel_plan(KERNEL, "6.8.0-151-generic")
    assert {"linux-image-6.8.0-155-generic", "linux-modules-6.8.0-155-generic",
            "linux-image-6.8.0-151-generic", "linux-modules-6.8.0-151-generic"} <= set(keep)
    # 6.8.0-99 is OLDER than 6.8.0-155, as numbers and not as text
    assert "linux-image-6.8.0-99-generic" in agent.kernel_plan(KERNEL + ["linux-image-6.8.0-99-generic"], "6.8.0-155-generic")[0]
    assert agent.kernel_plan(KERNEL, "7.1.0-custom") == ([], []) and agent.kernel_plan(KERNEL, "") == ([], [])


def _apt(plan, monkeypatch, dkms=""):
    calls = []

    def sh(args, **k):
        calls.append(list(args))
        if args[0] == "uname":
            return 0, "6.8.0-155-generic\n", ""
        if args[0] == "dpkg-query":
            return 0, "".join("ii |%s\n" % p for p in KERNEL) + "rc |linux-image-6.8.0-90-generic\n", ""
        if args[0] == "dkms":
            return (0, dkms, "") if dkms else (127, "", "")
        if args[:2] == ["apt-get", "-s"]:
            return 0, "".join("Purg %s [1]\n" % p for p in args[3:]) + plan(args[3:]), ""
        return 0, "", ""
    monkeypatch.setattr(agent, "sh", sh)
    line = agent.host_kernels()
    return line, [c for c in calls if c[:2] == ["apt-get", "-y"]], calls


def test_a_purge_that_would_take_anything_else_is_not_run(monkeypatch):
    line, ran, calls = _apt(lambda names: "", monkeypatch)
    assert "removed" in line and len(ran) == 1 and "linux-image-6.8.0-155-generic" not in ran[0]
    assert calls.index(["apt-mark", "manual", "linux-image-virtual"]) < calls.index(ran[0]), "kernel updates keep coming"
    assert "linux-image-6.8.0-90-generic" not in ran[0], "'rc' is already removed"
    line, ran, _ = _apt(lambda names: "Purg docker-ce [1]\n", monkeypatch)
    assert "nothing removed" in line and "docker-ce" in line and not ran
    line, ran, _ = _apt(lambda names: "Purg linux-image-virtual [1]\n", monkeypatch)
    assert "nothing removed" in line and not ran
    # something needs the C headers: they stay, the rest still goes
    line, ran, _ = _apt(lambda names: "Purg python3-dev [1]\nPurg gcc-13 [1]\nPurg dkms [1]\n" if "linux-libc-dev" in names else "", monkeypatch)
    assert len(ran) == 1 and "linux-libc-dev" not in ran[0] and "linux-tools-common" in ran[0]
    line, ran, _ = _apt(lambda names: "", monkeypatch, dkms="wireguard/1, 6.8.0-155-generic: installed")
    assert not [p for p in ran[0] if p.startswith("linux-headers")], "a module is compiled against them"


def test_stale_directories_go_only_when_they_are_what_was_described_and_unused(tmp_path, monkeypatch):
    d = tmp_path / "opt" / "venv"
    (d / "Lib" / "site-packages").mkdir(parents=True)
    monkeypatch.setattr(agent, "STALE_DIRS", ((d.as_posix(), "Lib/site-packages", "why"),))
    assert "kept" in agent.host_dirs([_ctr(mounts=[{"Source": (tmp_path / "opt").as_posix()}])])[0] and d.exists()
    assert "kept" in agent.host_dirs([_ctr(mounts=[{"Source": (d / "Lib").as_posix()}])])[0] and d.exists()
    monkeypatch.setattr(agent, "STALE_DIRS", ((d.as_posix(), "lib/python3.12", "why"),))
    assert agent.host_dirs([]) == [] and d.exists(), "a Linux virtualenv is not the Windows one"
    monkeypatch.setattr(agent, "STALE_DIRS", ((d.as_posix(), "Lib/site-packages", "why"),))
    assert "removed" in agent.host_dirs([_ctr(mounts=[{"Source": "/"}, {"Type": "tmpfs"}])])[0] and not d.exists()


def test_the_scanner_is_replaced_only_by_the_pinned_file_that_scans(tmp_path, monkeypatch):
    import hashlib
    import io
    import tarfile
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as tf:
        ti = tarfile.TarInfo("trivy")
        ti.size = 3
        tf.addfile(ti, io.BytesIO(b"new"))
    binary = tmp_path / "trivy"
    monkeypatch.setattr(agent, "TRIVY_BIN", str(binary))
    monkeypatch.setattr(agent, "WORK", str(tmp_path))

    def go(have, sha, scans):
        binary.write_bytes(b"old")
        monkeypatch.setattr(agent, "TRIVY", dict(agent.TRIVY, sha256=sha))

        def sh(args, **k):
            if args == ["trivy", "--version"]:
                return 0, "Version: %s\n" % have, ""
            if args[0] == "curl":
                with open(args[args.index("-o") + 1], "wb") as fh:
                    fh.write(b.getvalue())
                return 0, "", ""
            return (0, '{"SchemaVersion": 2}', "") if scans else (1, "", "bad flag")
        monkeypatch.setattr(agent, "sh", sh)
        return agent.host_trivy(), binary.read_bytes()
    good = hashlib.sha256(b.getvalue()).hexdigest()
    assert go("0.69.3", good, True) == ("trivy: 0.69.3 -> 0.77.0", b"new")
    assert go("0.69.3", "0" * 64, True)[1] == b"old" and go("0.69.3", good, False)[1] == b"old"
    assert go("0.78.0", good, True) == ("trivy: 0.78.0 already", b"old"), "never a downgrade"


def test_the_pinned_scanner_has_one_version_and_is_not_the_malicious_one():
    assert agent.TRIVY["version"] in agent.TRIVY["url"] and "v" + agent.TRIVY["version"] in agent.TRIVY["url"]
    assert re.fullmatch(r"[0-9a-f]{64}", agent.TRIVY["sha256"])
    assert agent.TRIVY["version"] not in ("0.69.4", "0.69.5", "0.69.6")
    assert "TRIVY_VERSION=%s" % agent.TRIVY["version"] in _code(_read("deploy_web_direct.py"))


@pytest.fixture(autouse=True)
def _copies_go_to_a_scratch_directory(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(agent, "BACKUPS", str(tmp_path_factory.mktemp("backups")))


def _pg(tmp_path, content, log):
    (tmp_path / "postmaster.pid").write_bytes(content)
    (tmp_path / "PG_VERSION").write_bytes(b"16\n")
    c = dict(_ctr(name="crm-postgres", project="crm", service="postgres", ref="critfix/postgres:1",
                  mounts=[{"Source": str(tmp_path), "Destination": "/var/lib/postgresql/data"}]),
             origin="postgres:16.16-alpine3.25", status="restarting", health="")
    calls = []

    def sh(args, **k):
        calls.append(args[1])
        return 0, "", (log if args[1] == "logs" else "")
    return c, calls, sh


EMPTY_PID = 'FATAL:  lock file "postmaster.pid" is empty\n'


def test_a_lock_file_a_full_disk_left_empty_is_removed_while_postgres_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "healthy", lambda *a, **k: (True, "running, healthy"))
    c, calls, sh = _pg(tmp_path, b"", EMPTY_PID)
    monkeypatch.setattr(agent, "sh", sh)
    assert agent.revive(c)[0] and not (tmp_path / "postmaster.pid").exists()
    assert calls == ["logs", "stop", "start"]
    # a file that names a process is somebody's lock
    c, calls, sh = _pg(tmp_path, b"1\n/var/lib/postgresql/data\n", EMPTY_PID)
    monkeypatch.setattr(agent, "sh", sh)
    agent.revive(c)
    assert (tmp_path / "postmaster.pid").exists()


def test_any_other_database_fault_is_printed_and_nothing_is_touched(tmp_path, monkeypatch):
    c, calls, sh = _pg(tmp_path, b"", "PANIC:  could not locate a valid checkpoint record\n")
    monkeypatch.setattr(agent, "sh", sh)
    ok, detail = agent.revive(c)
    assert not ok and "checkpoint record" in detail and calls == ["logs"] and (tmp_path / "postmaster.pid").exists()
    app = dict(_ctr(name="crm-app", project="crm", service="app", ref="crm:1"), origin="crm:1", status="running")
    monkeypatch.setattr(agent, "containers", lambda **k: [c, app, dict(c, name="ok", project="tasks", status="running")])
    assert list(agent.databases()) == ["crm"]
    monkeypatch.setattr(agent, "containers", lambda **k: [dict(c, status="running", health="unhealthy")])
    assert list(agent.databases()) == ["crm"], "a loop is caught between two restarts as well"


FULL_DISK = ('PANIC:  could not write to file "pg_logical/replorigin_checkpoint.tmp": No space left on device\n'
             'LOG:  database system is shut down\n')


def test_a_database_the_full_disk_killed_is_copied_and_started_again(tmp_path, monkeypatch):
    """The outage of 22 Dec 2026, from crm-postgres' own log. It was exited, there was room again, and the
    first repair printed "still down status exited" and left it there."""
    import tarfile
    monkeypatch.setattr(agent, "healthy", lambda *a, **k: (True, "running, healthy"))
    for log in (FULL_DISK, "LOG:  checkpoint starting: time\n"):      # crm-postgres; tasks-postgres, cut mid-line
        c, calls, sh = _pg(tmp_path, b"", log)
        (tmp_path / "postmaster.pid").unlink()
        c["status"] = "exited"
        monkeypatch.setattr(agent, "sh", sh)
        ok, detail = agent.revive(c)
        assert ok and "started again" in detail and calls == ["logs", "stop", "start"]
        copy = [f for f in os.listdir(agent.BACKUPS) if f.startswith("crm-postgres-as-found-")]
        with tarfile.open(os.path.join(agent.BACKUPS, copy[0])) as tf:
            assert "data/PG_VERSION" in tf.getnames(), "its files were copied before recovery rewrites them"


def test_a_database_is_not_started_without_the_copy_or_without_room(tmp_path, monkeypatch):
    c, calls, sh = _pg(tmp_path, b"", FULL_DISK)
    c["status"] = "exited"
    monkeypatch.setattr(agent, "sh", sh)
    monkeypatch.setattr(agent, "copy_as_is", lambda c, src: (False, "no room for the copy"))
    ok, why = agent.revive(c)
    assert not ok and "could not be copied" in why and "start" not in calls
    monkeypatch.setattr(agent, "disk_stop", lambda: "disk: 0.1 GB free")
    calls.clear()
    assert "not started, disk" in agent.revive(c)[1] and calls == ["logs"]


def test_a_retired_project_is_not_brought_back_to_life(monkeypatch):
    pg = dict(_ctr(name="old-postgres", project="old", service="db", ref="postgres:16"), origin="postgres:16", status="exited")
    app = dict(_ctr(name="old-app", project="old", service="app", ref="x:1"), origin="x:1", status="exited")
    monkeypatch.setattr(agent, "containers", lambda **k: [pg, app])
    assert agent.wanted_databases() == []
    monkeypatch.setattr(agent, "containers", lambda **k: [pg, dict(app, status="running")])
    assert [c["name"] for c in agent.wanted_databases()] == ["old-postgres"]


def test_only_images_nothing_uses_leave_and_unknown_means_none(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    (tmp_path / "crm.yml").write_bytes(b'{"services": {"app": {"image": "critfix/crm:next"}}}')
    imgs = {"web:old": "sha256:1", "web:live": "sha256:2", "critfix/rollback:web": "sha256:3", "critfix/crm:next": "sha256:4",
            "web:same-as-live": "sha256:2", "web:today": "sha256:5"}
    now = agent.time.strftime("%Y-%m-%dT%H:%M:%SZ", agent.time.gmtime())
    state = {"ps": 0}

    def sh(a, **k):
        if a[:2] == ["docker", "ps"]:
            return state["ps"], "c1\n", ""
        if a[:2] == ["docker", "inspect"]:
            return 0, "sha256:2 web:live\n", ""
        if a[:2] == ["docker", "images"]:
            return 0, "\n".join("%s %s" % kv for kv in imgs.items()), ""
        return 0, "1000 " + (now if a[-1] == "web:today" else "2026-01-01T00:00:00Z"), ""
    monkeypatch.setattr(agent, "sh", sh)
    assert [r for _, r in agent.unused_images()] == ["web:old"]
    state["ps"] = 1
    assert agent.unused_images() == [], "docker did not answer: nothing is known to be unused"


def test_a_stopped_database_is_visible_to_the_check_that_exists_for_it(monkeypatch):
    """23 Dec 2026: `docker ps -q` lists running containers only, so an exited crm-postgres never
    reached databases(), the one place built to look at it."""
    seen = []
    monkeypatch.setattr(agent, "sh", lambda args, **k: (seen.append(args) or (0, "", "")))
    agent.containers(include_stopped=True)
    agent.containers()
    assert seen[0] == ["docker", "ps", "-aq"] and seen[1] == ["docker", "ps", "-q"]
    calls = []
    monkeypatch.setattr(agent, "containers", lambda **k: calls.append(k) or [])
    agent.databases()
    agent.heal_databases()
    assert calls == [{"include_stopped": True}] * 2, "both ask for stopped containers too"


def test_the_outage_path_prints_the_log_revives_and_restarts_the_project(tmp_path, monkeypatch):
    c, calls, sh = _pg(tmp_path, b"", EMPTY_PID)
    c["status"] = "exited"
    app = dict(_ctr(name="crm-app", project="crm", service="app", ref="crm:1"), origin="crm:1", status="running")
    other = dict(_ctr(name="colt-web", project="colt-stack", service="web", ref="w:1"), origin="w:1", status="running")
    run_c = dict(c, name="tasks-postgres", project="tasks", status="running", health="healthy")
    said = []
    monkeypatch.setattr(agent, "log", said.append)
    monkeypatch.setattr(agent, "sh", lambda args, **k: (calls.append(args[1:3]), sh(args))[1])
    monkeypatch.setattr(agent, "healthy", lambda *a, **k: (True, "running, healthy"))
    monkeypatch.setattr(agent, "containers", lambda include_stopped=False: [c, run_c, app, other] if include_stopped else [app, other])
    res = agent.heal_databases()
    assert res["crm-postgres"]["ok"] and res["crm-postgres"]["restarted"] == ["crm-app"]
    assert res["tasks-postgres"] == {"state": "healthy", "ok": True}
    assert any("lock file" in s for s in said), "the database's own log is printed"
    assert ["restart", "-t"] in calls and not (tmp_path / "postmaster.pid").exists()


def _swap_world(tmp_path, monkeypatch, proof, tables_after="crm public.lead 2"):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    done, counts = [], iter(["crm public.lead 2", tables_after])
    monkeypatch.setattr(agent, "backup_first", lambda c, image="": done.append("backup") or proof)
    monkeypatch.setattr(agent, "compose_up", lambda c, service=None: done.append("up") or (0, "", ""))
    monkeypatch.setattr(agent, "healthy", lambda *a, **k: (True, "running, healthy"))
    monkeypatch.setattr(agent, "image_id", lambda ref: "")
    monkeypatch.setattr(agent, "last_words", lambda *a, **k: "")
    monkeypatch.setattr(agent, "_exact_counts", lambda n, u: (next(counts), ""))
    return _ctr(name="crm-postgres", project="crm", service="postgres", ref="postgres:16-alpine"), done


def test_no_database_is_swapped_without_a_proven_backup(tmp_path, monkeypatch):
    c, done = _swap_world(tmp_path, monkeypatch, (False, "the dump is not complete"))
    ok, detail = agent.swap(c, {"image": "critfix/postgres:new"})
    assert not ok and "no proven backup" in detail and done == ["backup"], "nothing was touched"
    assert not (tmp_path / "crm.yml").exists()
    c, done = _swap_world(tmp_path, monkeypatch, (True, "proved"))
    assert agent.swap(c, {"image": "critfix/postgres:new"})[0] and done == ["backup", "up"]


def test_a_swap_after_which_a_table_is_gone_is_rolled_back(tmp_path, monkeypatch):
    c, done = _swap_world(tmp_path, monkeypatch, (True, "proved"), tables_after="crm public.other 1")
    ok, detail = agent.swap(c, {"image": "critfix/postgres:new"})
    assert not ok and "cannot be read" in detail and done == ["backup", "up", "up"]


def test_an_application_swap_needs_no_database_dump(tmp_path, monkeypatch):
    _c, done = _swap_world(tmp_path, monkeypatch, (False, "x"))
    app = _ctr(name="crm-app", project="crm", service="app", ref="crm:1")
    assert agent.swap(app, {"image": "critfix/crm:new"})[0] and done == ["up"]


def _dump_world(tmp_path, monkeypatch, restored, trailer="-- PostgreSQL database cluster dump complete\n"):
    monkeypatch.setattr(agent, "BACKUPS", str(tmp_path))
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    calls, live = [], iter(["crm public.lead 2\ncrm public.log 5", "crm public.lead 2\ncrm public.log 7"])

    def sh(args, **k):
        calls.append(args)
        if args[0] == "sh":
            with open(args[2].split("> ")[1], "w") as fh:
                fh.write("CREATE ...\n" + trailer)
        return 0, "", ""
    monkeypatch.setattr(agent, "sh", sh)
    monkeypatch.setattr(agent, "_exact_counts",
                        lambda n, u: (restored if n.startswith("critfix-proof") else next(live), ""))
    return dict(_ctr(name="crm-postgres", project="crm", service="postgres", ref="postgres:16-alpine")), calls


@pytest.mark.parametrize("restored,good", [
    ("crm public.lead 2\ncrm public.log 6", True),       # written to while it was dumped
    ("crm public.lead 1\ncrm public.log 6", False),      # a row is missing
    ("crm public.lead 2", False),                        # a table is missing
    ("", False)])
def test_a_backup_counts_only_once_it_was_restored_and_counted(tmp_path, monkeypatch, restored, good):
    c, calls = _dump_world(tmp_path, monkeypatch, restored)
    assert agent.backup_first(c)[0] is good
    run = next(a for a in calls if a[:2] == ["docker", "run"])
    assert run[run.index("--network") + 1] == "none", "the proof never meets the live project"
    assert ["docker", "rm", "-f", "-v"] == calls[-1][:4], "and always leaves"


def test_a_truncated_dump_is_not_a_backup(tmp_path, monkeypatch):
    c, calls = _dump_world(tmp_path, monkeypatch, "x", trailer="")
    ok, why = agent.backup_first(c)
    assert not ok and "not complete" in why and not any(a[:2] == ["docker", "run"] for a in calls)


def test_critfix_stops_when_the_disk_stays_low(tmp_path, monkeypatch):
    for k in ("OVR_DIR", "WORK"):
        monkeypatch.setattr(agent, k, str(tmp_path / k))
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "containers", lambda **k: [_ctr(name="a"), _ctr(name="b")])
    monkeypatch.setattr(agent, "host_remedies", lambda: [])
    monkeypatch.setattr(agent, "databases", lambda: {})
    cleaned = []
    monkeypatch.setattr(agent, "make_room", lambda: cleaned.append(1))
    monkeypatch.setattr(agent, "disk_free_gb", lambda path="/": agent.DISK_STOP_GB - 1.0)
    monkeypatch.setattr(agent, "current_criticals", lambda c: pytest.fail("a scan needs disk"))
    res = agent.fix()
    assert [r["name"] for r in res] == ["a", "b"] and all("not measured, disk" in r["detail"] for r in res)
    assert len(cleaned) == 2, "cleaning is tried before stopping"


def test_the_autopsy_finds_the_first_trouble_not_the_last_repetition(monkeypatch):
    log = ["2026-12-22T09:00:00Z LOG:  database system is ready to accept connections",
           "2026-12-22T18:06:10Z PANIC:  could not write to file \"pg_wal/xlogtemp.7\": No space left on device"]
    log += ["2026-12-22T19:%02d:00Z FATAL:  lock file \"postmaster.pid\" is empty" % m for m in range(40)]
    monkeypatch.setattr(agent, "sh", lambda a, **k: (0, "", "\n".join(log)) if a[1] == "logs" else (0, "status=x", ""))
    ev = agent.autopsy({"name": "crm-postgres"})
    assert "pg_wal" in ev["first_trouble"][0] and "09:00" in ev["last_ready"] and len(ev["last_lines"]) == 15


def test_a_crash_loop_is_down_even_between_two_restarts():
    up = {"status": "running", "health": "healthy", "restarts": 9}
    assert not agent.db_down(up) and not agent.db_down(dict(up, health="starting", restarts=0))
    assert agent.db_down(dict(up, health="starting")) and agent.db_down(dict(up, status="restarting", health=""))


def test_the_hourly_watch_alerts_on_the_change_only(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "DEPLOY_LOCK", str(tmp_path / "lock"))
    monkeypatch.setattr(agent, "make_room", lambda: None)
    monkeypatch.setattr(agent, "disk_free_gb", lambda path="/": 20.0)
    down = {"crm-postgres": {"ok": False, "detail": "d", "evidence": {"first_trouble": ["PANIC"]}}}
    state, said = {"r": down}, []
    monkeypatch.setattr(agent, "heal_databases", lambda: state["r"])
    monkeypatch.setattr(agent, "containers", lambda **k: [])
    monkeypatch.setattr(agent, "tell", said.append)
    agent.watch(); agent.watch()
    assert len(said) == 1 and "crm-postgres" in said[0] and "ship.py --databases" in said[0]
    state["r"] = {"crm-postgres": {"ok": True}}
    agent.watch()
    state["r"] = down
    agent.watch()
    assert len(said) == 2, "a second outage is a new alert"
    (tmp_path / "lock").mkdir()
    state["r"] = {"x": down["crm-postgres"]}
    agent.watch()
    assert len(said) == 2, "a deploy recreating a database is not an outage"
    src = _code(_read("deploy", "critfix", "agent.py"))
    assert src.index("n = reassert()") < src.index("        watch()"), "wired to the hourly timer"


def test_every_break_leaves_its_evidence_for_the_report(tmp_path, monkeypatch, capsys):
    import critfix
    monkeypatch.setattr(critfix, "RCA_DIR", str(tmp_path / "rca"))
    assert critfix.save_evidence({"a": {"ok": True}}) == "" and not (tmp_path / "rca").exists()
    p = critfix.save_evidence({"a": {"ok": True}, "crm-postgres": {"ok": True, "evidence": {"state": "s"}}})
    assert json.load(open(p))["databases"] == {"crm-postgres": {"ok": True, "evidence": {"state": "s"}}}
    assert "rca-reports/" in _read(".gitignore"), "a database log never reaches a public repo"

    def answer(**k):
        body = ("CRITFIX_JSON " + json.dumps(k)).encode()
        return critfix.run(runner=lambda *a, **kw: type("R", (), {"returncode": 0, "stdout": body, "stderr": b""}),
                           ssh_cmd=["ssh"], target="t", mode="--databases")
    up = {"crm-postgres": {"ok": True}}
    assert answer(databases=up, disk="") == 0 and answer(databases=up, disk="disk: 1 GB") == critfix.DISK_FULL
    assert answer(databases={}, disk="") == 3, "none found is unknown, never a pass"


def test_critfix_has_a_database_only_mode():
    import critfix
    assert "--databases" in critfix.remote_script("--databases")
    src = open(os.path.join(ROOT, "deploy", "critfix", "agent.py"), encoding="utf-8").read()
    assert '"--databases" in argv' in src


def test_an_application_whose_database_is_down_is_not_swapped_and_databases_go_first(tmp_path, monkeypatch):
    app = dict(_ctr(name="crm-app", project="crm", service="app", ref="crm:1"), origin="crm:1")
    db = dict(_ctr(name="crm-postgres", project="crm", service="postgres", ref="postgres:16-alpine", image_id="sha256:db"),
              origin="postgres:16-alpine")
    monkeypatch.setattr(agent, "BASE", str(tmp_path))
    for k in ("OVR_DIR", "WORK"):
        monkeypatch.setattr(agent, k, str(tmp_path / k))
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "containers", lambda **k: [app, db])
    monkeypatch.setattr(agent, "host_remedies", lambda: ["did host"])
    for k in ("make_room", "tidy"):
        monkeypatch.setattr(agent, k, lambda: None)
    monkeypatch.setattr(agent, "current_criticals", lambda c: ([_f("a", "1", "2")], ""))
    seen = []

    def remedy(swapped):
        def f(c, cur):
            seen.append(c["name"])
            return {"ok": swapped, "swapped": swapped, "detail": "", "left": [] if swapped else cur}
        return f
    monkeypatch.setattr(agent, "databases", lambda: {"crm": "its database is down"})
    monkeypatch.setattr(agent, "remedy_image", remedy(False))
    res = {r["name"]: r for r in agent.fix()}
    assert seen == ["crm-postgres"] and "its database is down" in res["crm-app"]["detail"] and res["crm-app"]["left"]
    assert agent.HOST == ["did host"]
    seen.clear()
    monkeypatch.setattr(agent, "remedy_image", remedy(True))
    agent.fix()
    assert seen == ["crm-postgres", "crm-app"], "the new image brought the database up"


def test_a_failed_swap_says_what_the_container_said(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path))
    monkeypatch.setattr(agent, "time", type("T", (), {"time": staticmethod(lambda: 0), "sleep": staticmethod(lambda s: None)}))
    d = Docker(healthy=False)
    monkeypatch.setattr(agent, "sh", lambda a, **k: (0, "", "Error: connect ECONNREFUSED\n") if a[1] == "logs" else d(a, **k))
    ok, detail = agent.swap(_ctr(), {"image": "grafana/loki:3.6.24"}, reason="r")
    assert not ok and "ECONNREFUSED" in detail


def test_tasks_installs_when_critfix_patched_every_image(monkeypatch):
    """22 Dec 2026, twice: nothing left to pull read as "could not read the image list"."""
    sp = importlib.util.spec_from_file_location("tasks_agent_imgs", os.path.join(ROOT, "deploy", "tasks", "agent.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    pulled = []
    monkeypatch.setattr(m, "sh", lambda a, **k: pulled.append(a[-1]) or (0, "", ""))
    monkeypatch.setattr(m, "compose", lambda *a, **k: (0, "critfix/postgres:1\ncritfix/kaneo:1\n", ""))
    assert m.pull_images() == 0 and pulled == []
    monkeypatch.setattr(m, "compose", lambda *a, **k: (0, "critfix/postgres:1\nghcr.io/usekaneo/kaneo:2.53.0\n", ""))
    assert m.pull_images() == 0 and pulled == ["ghcr.io/usekaneo/kaneo:2.53.0"]
    for answer in ((1, "", "boom"), (0, "", "")):
        monkeypatch.setattr(m, "compose", lambda *a, _r=answer, **k: _r)
        assert m.pull_images() == 1, "no answer is still a failure"
