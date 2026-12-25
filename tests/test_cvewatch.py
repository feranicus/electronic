"""cvewatch.py: every CRITICAL/HIGH/MEDIUM in the estate, and the version that fixes it.

No network: OSV and the droplet are stubbed with the SHAPES they really return (OSV querybatch +
/vulns, trivy JSON), and the droplet half's own summarizer is the code under test, not a copy.
"""
import ast
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import importlib.util  # noqa: E402

import cvewatch as cw  # noqa: E402

_spec = importlib.util.spec_from_file_location("cvewatch_remote",
                                               os.path.join(ROOT, "deploy", "cvewatch", "remote.py"))
remote = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(remote)

# ------------------------------------------------------------------ fixtures in the real shapes

GHSA_RR = {  # the 20 Dec react-router finding
    "id": "GHSA-x8j4-g9rr-8j87", "aliases": ["CVE-2026-139998"],
    "database_specific": {"severity": "HIGH"},
    "affected": [{"package": {"ecosystem": "npm", "name": "react-router"},
                  "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": "7.18.3"}]}]}]}
GHSA_IS = {
    "id": "GHSA-aaaa-bbbb-cccc", "aliases": ["CVE-2025-71329"],
    "database_specific": {"severity": "MODERATE"},
    "affected": [{"package": {"ecosystem": "npm", "name": "image-size"},
                  "ranges": [{"type": "SEMVER", "events": [{"introduced": "1.0.0"}, {"fixed": "1.2.2"},
                                                           {"introduced": "2.0.0"}, {"fixed": "2.0.3"}]}]}]}
PYSEC = {  # PyPA entries carry NO severity; the GHSA alias does
    "id": "PYSEC-2026-1", "aliases": ["CVE-2024-22195", "GHSA-h5c8-rqwp-cp95"],
    "affected": [{"package": {"ecosystem": "PyPI", "name": "jinja2"},
                  "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "3.1.3"}]}]}]}
GHSA_J = {"id": "GHSA-h5c8-rqwp-cp95", "database_specific": {"severity": "MODERATE"}}
NOFIX = {"id": "GHSA-nofx-nofx-nofx", "aliases": ["CVE-2026-1"], "database_specific": {"severity": "CRITICAL"},
         "affected": [{"package": {"ecosystem": "npm", "name": "left-pad"},
                       "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}]}]}]}
VULNS = {v["id"]: v for v in (GHSA_RR, GHSA_IS, PYSEC, GHSA_J, NOFIX)}
HITS = {("npm", "react-router", "6.30.6"): ["GHSA-x8j4-g9rr-8j87"],
        ("npm", "image-size", "1.2.1"): ["GHSA-aaaa-bbbb-cccc"],
        ("PyPI", "jinja2", "3.1.2"): ["PYSEC-2026-1"],
        ("npm", "left-pad", "1.0.0"): ["GHSA-nofx-nofx-nofx"]}


def fake_osv(url, body=None):
    if url.endswith("/querybatch"):
        return {"results": [{"vulns": [{"id": i} for i in HITS.get(
            (q["package"]["ecosystem"], q["package"]["name"], q["version"]), [])]}
            for q in body["queries"]]}
    return VULNS[url.rsplit("/", 1)[-1]]


ROWS = [
    {"project": "herkos.net", "file": "webapp/frontend/package-lock.json", "eco": "npm",
     "name": "react-router", "version": "6.30.6", "dev": False},
    {"project": "herkos.net", "file": "hermes-skills/shodan-assessment/package-lock.json", "eco": "npm",
     "name": "image-size", "version": "1.2.1", "dev": False},
    {"project": "jobhw.org", "file": "backend/requirements.txt", "eco": "PyPI",
     "name": "jinja2", "version": "3.1.2", "dev": False},
    {"project": "herkos.net", "file": "webapp/frontend/package-lock.json", "eco": "npm",
     "name": "left-pad", "version": "1.0.0", "dev": True},
    {"project": "herkos.net", "file": "webapp/frontend/package-lock.json", "eco": "npm",
     "name": "react", "version": "18.3.1", "dev": False},
]


# ------------------------------------------------------------------ parsing what we commit

def test_pip_pins_read_exact_pins_only():
    text = "fastapi==0.141.2  # web\nstarlette==1.7.0 ; python_version>'3'\nuvicorn[standard]==0.30.6\n" \
           "requests>=2\n-r other.txt\n# x==1\nPyYAML==6.0.3\n"
    assert cw.pip_pins(text) == [("fastapi", "0.141.2"), ("starlette", "1.7.0"),
                                 ("uvicorn", "0.30.6"), ("pyyaml", "6.0.3")]


def test_a_wildcard_is_a_range_not_a_version():
    """20 Dec: `fastapi==0.141.*` was read as version "0.141.", which sorts below every release,
    so 2021 advisories were reported against it. A range is named as unpinned instead."""
    text = "fastapi==0.141.*\nrequests==2.*\nstarlette>=1.3.1\nstarlette==1.7.0\n"
    assert cw.pip_pins(text) == [("starlette", "1.7.0")]
    assert cw.pip_unpinned(text) == ["fastapi==0.141.*", "requests==2.*", "starlette>=1.3.1"]


def test_a_git_commit_is_never_proposed_as_a_version():
    v = {"affected": [{"package": {"ecosystem": "PyPI", "name": "fastapi"}, "ranges": [
        {"type": "GIT", "events": [{"introduced": "0"}, {"fixed": "9d34ad0ee8a0dfbbcce06f76c2d5d851085024fc"}]},
        {"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "0.109.1"}]}]}]}
    assert cw.fixed_for(v, "PyPI", "fastapi", "0.100.0") == "0.109.1"
    assert cw.fixed_for(v, "PyPI", "fastapi", "0.141.1") == "", "fixed long ago is not a finding"


def test_the_bot_rebuild_is_triggered_by_a_dependency_change():
    """20 Dec: the image-size fix changed only package(-lock).json, every script hash matched,
    and colt-assessbot kept image-size 1.2.1 ('already runs the current engine')."""
    import ship
    for f in ("package.json", "package-lock.json", "requirements.txt"):
        assert f in ship.ENGINE_FILES, f


def test_every_engine_file_survives_the_hash_parser():
    """16:23 ship: the parser kept only paths containing '/', so the three root files read as
    MISSING and a current colt-web failed the deploy. DERIVED from ENGINE_FILES (class 35), and the
    old parser shape is gone from every call site."""
    import ship
    for f in ship.ENGINE_FILES:
        assert ship._engine_line("%s %s" % (f, "a" * 64)) == (f, "a" * 64), f
        assert ship._engine_line("%s MISSING" % f) == (f, "MISSING"), f
    assert ship._engine_line("Warning: something else") is None
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    assert '"/" in parts[0]' not in src and '"/" in bits[0]' not in src


def test_npm_lock_reads_nested_and_dev_packages():
    lock = {"packages": {"": {"name": "app"},
                         "node_modules/a": {"version": "1.0.0"},
                         "node_modules/a/node_modules/b": {"version": "2.0.0", "dev": True},
                         "node_modules/linked": {"link": True, "resolved": "../x"}}}
    assert cw.npm_packages(lock) == [("a", "1.0.0", False), ("b", "2.0.0", True)]


def test_every_project_repo_is_derived_from_the_rollout_list():
    roots = cw.project_roots()
    assert ("herkos.net", ROOT) in roots or any(r == ROOT for _, r in roots)
    src = open(os.path.join(ROOT, "cvewatch.py"), encoding="utf-8").read()
    assert "perseus.ROLLOUT" in src and "spec_from_file_location" in src


def test_the_real_lockfiles_are_inventoried():
    rows = cw.inventory([("herkos.net", ROOT)])
    names = {(r["eco"], r["name"]) for r in rows}
    assert ("npm", "react-router") in names and ("npm", "pptxgenjs") in names
    assert any(e == "PyPI" for e, _ in names)


# ------------------------------------------------------------------ OSV -> findings

def test_osv_findings_carry_severity_cve_and_the_fixed_version():
    found, blind = cw.scan_code(ROWS, http=fake_osv)
    assert blind == ""
    by = {f["name"]: f for f in found}
    assert by["react-router"]["sev"] == "HIGH" and by["react-router"]["id"] == "CVE-2026-139998"
    assert by["react-router"]["fixed"] == "7.18.3"
    assert by["image-size"]["sev"] == "MEDIUM", "MODERATE must map to MEDIUM"
    assert by["image-size"]["fixed"] == "1.2.2", "the SMALLEST fix above the installed version"
    assert by["jinja2"]["sev"] == "MEDIUM", "a PYSEC entry takes its severity from the GHSA alias"
    assert by["left-pad"]["fixed"] == "" and by["left-pad"]["sev"] == "CRITICAL"
    assert "react" not in by


def test_osv_unreachable_is_blind_never_clean():
    def down(url, body=None):
        raise OSError("no route")
    found, blind = cw.scan_code(ROWS, http=down)
    assert found == [] and "NOT checked" in blind
    assert cw.verdict([], [], [blind]) == "UNKNOWN"


def test_version_order_is_numeric_not_lexical():
    assert cw.vkey("7.18.3") > cw.vkey("7.9.0")
    assert cw.vkey("2.0.10") > cw.vkey("2.0.9")
    assert cw.vkey("3.1.3") > cw.vkey("3.1.2")


# ------------------------------------------------------------------ the droplet half

TRIVY = {"Metadata": {"OS": {"Family": "debian", "Name": "12.8"}},
         "Results": [
             {"Target": "colt-web (debian 12.8)", "Class": "os-pkgs", "Type": "debian",
              "Vulnerabilities": [
                  {"VulnerabilityID": "CVE-2026-0001", "PkgName": "openssl", "InstalledVersion": "3.0.15-1",
                   "FixedVersion": "3.0.16-1", "Severity": "HIGH"},
                  {"VulnerabilityID": "CVE-2026-0001", "PkgName": "openssl", "InstalledVersion": "3.0.15-1",
                   "FixedVersion": "3.0.16-1", "Severity": "HIGH"},
                  {"VulnerabilityID": "CVE-2026-0002", "PkgName": "zlib1g", "InstalledVersion": "1.2",
                   "FixedVersion": "", "Severity": "MEDIUM"}]},
             {"Target": "Python", "Class": "lang-pkgs", "Type": "python-pkg",
              "Vulnerabilities": [{"VulnerabilityID": "CVE-2026-0003", "PkgName": "starlette",
                                   "InstalledVersion": "1.7.0", "FixedVersion": "1.7.1",
                                   "Severity": "CRITICAL"}]}]}


def test_the_droplet_summarizer_dedupes_and_keeps_the_fix():
    rows, os_name = remote.summarize(TRIVY)
    assert os_name == "debian 12.8"
    assert len(rows) == 3, "the duplicated openssl row must collapse"
    assert ["HIGH", "CVE-2026-0001", "openssl", "3.0.15-1", "3.0.16-1", "debian", ""] in rows


def test_the_droplet_half_is_gentle_with_the_shared_box():
    src = open(os.path.join(ROOT, "deploy", "cvewatch", "remote.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    docs = set()
    for n in ast.walk(tree):            # docstrings explain; they must not satisfy a check (class 4)
        if isinstance(n, (ast.Module, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr):
            docs.add(id(n.body[0].value))
    lists = [[c.value for c in n.elts if isinstance(c, ast.Constant)]
             for n in ast.walk(tree) if isinstance(n, ast.List)]
    trivy = [l for l in lists if l and l[0] == "trivy" and l != ["trivy", "--version"]]
    assert len(trivy) >= 2, "SBOM generation AND the SBOM scan both run trivy"
    # every trivy call goes through _nice(), and _nice really is nice + ionice
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    wrapped = [c for c in calls if getattr(c.func, "id", "") == "_nice"]
    def first(arg):                    # `_nice([...] + skips + ["/"])`: the list is the BinOp's left
        while isinstance(arg, ast.BinOp):
            arg = arg.left
        return arg
    niced_trivy = [c for c in wrapped if isinstance(first(c.args[0]), ast.List) and first(c.args[0]).elts
                   and getattr(first(c.args[0]).elts[0], "value", None) == "trivy"]
    assert len(niced_trivy) == len(trivy), "a trivy call bypasses _nice()"
    assert remote._nice(["x"])[:5] == ["nice", "-n", "19", "ionice", "-c3"]
    gen = [l for l in trivy if "cyclonedx" in l][0]
    assert gen[gen.index("--parallel") + 1] == "1"
    apt = [l for l in lists if "apt-get" in l]
    assert apt and "-s" in apt[0], "the host check must be a SIMULATION"
    words = {w for l in lists for w in l if isinstance(w, str)}
    for never in ("rm", "stop", "pull", "install", "build", "restart", "up", "kill"):
        assert never not in words, "the droplet half must not run `%s`" % never
    assert "MEM_FLOOR_MB" in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def test_the_vendor_status_rides_through_to_the_report():
    rows, _ = remote.summarize({"Results": [{"Type": "debian", "Vulnerabilities": [
        {"VulnerabilityID": "CVE-1", "PkgName": "curl", "InstalledVersion": "1", "FixedVersion": "",
         "Severity": "HIGH", "Status": "will_not_fix"}]}]})
    d = {"trivy": "x", "host": {}, "images": {"app:1": {"rows": rows, "containers": ["a"], "local_build": True}}}
    img_f, _ = cw.image_findings(d)
    md = cw.render("s", "WATCH", [], img_f, d, [], [("p", ROOT)])
    assert "HIGH curl (will_not_fix)" in md


def test_the_sbom_store_is_content_addressed_and_scanned_from_the_sbom():
    assert remote.sbom_path("sha256:" + "ab" * 32).endswith("abababababababababababababababab.cdx.json")
    src = open(os.path.join(ROOT, "deploy", "cvewatch", "remote.py"), encoding="utf-8").read()
    assert '"sbom", "--quiet"' in src.replace("'", '"') or '["trivy", "sbom"' in src


def test_component_index_reads_cyclonedx(tmp_path):
    p = tmp_path / "x.cdx.json"
    p.write_bytes(json.dumps({"components": [
        {"name": "react-router", "version": "6.30.6", "type": "library", "purl": "pkg:npm/react-router@6.30.6",
         "licenses": [{"license": {"id": "MIT"}}]}], "dependencies": [{"ref": "a"}, {"ref": "b"}]}).encode())
    comps, edges = remote.components(str(p))
    assert comps == [["react-router", "6.30.6", "library", "pkg:npm/react-router@6.30.6", "MIT"]] and edges == 2


def test_repo_sbom_has_identity_graph_hashes_and_licenses():
    d = cw.repo_cyclonedx("herkos.net", ROOT)
    assert d["bomFormat"] == "CycloneDX" and d["specVersion"] == "1.6"
    rr = [c for c in d["components"] if c["name"] == "react-router"][0]
    assert rr["purl"].startswith("pkg:npm/react-router@") and rr["hashes"][0]["alg"] == "SHA-512"
    assert len(rr["hashes"][0]["content"]) == 128
    rrd = [x for x in d["dependencies"] if x["ref"].endswith("node_modules/react-router-dom")][0]
    assert any(r.endswith("node_modules/react-router") for r in rrd["dependsOn"]), \
        "the transitive edge react-router-dom -> react-router must be in the graph"
    assert any(c["purl"].startswith("pkg:pypi/") for c in d["components"] if "purl" in c)
    assert cw.repo_cyclonedx("herkos.net", ROOT)["serialNumber"] == d["serialNumber"], "deterministic"


def test_npm_resolution_walks_up_like_npm():
    pk = {"node_modules/a": {}, "node_modules/a/node_modules/b": {}, "node_modules/b": {}, "node_modules/c": {}}
    assert cw._resolve(pk, "node_modules/a", "b") == "node_modules/a/node_modules/b"
    assert cw._resolve(pk, "node_modules/c", "b") == "node_modules/b"
    assert cw._resolve(pk, "node_modules/c", "zz") is None
    # one level up, not straight to the root: a/x needs the b that a sees
    pk["node_modules/a/node_modules/x"] = {}
    assert cw._resolve(pk, "node_modules/a/node_modules/x", "b") == "node_modules/a/node_modules/b"


def test_who_has_finds_repo_and_running_places_and_says_which_are_vulnerable(tmp_path, monkeypatch):
    monkeypatch.setattr(cw, "REPORT_DIR", str(tmp_path))
    monkeypatch.setattr(cw, "SBOM_LOCAL", str(tmp_path / "sbom"))
    os.makedirs(tmp_path / "sbom")
    (tmp_path / "sbom" / "images_latest.json").write_bytes(json.dumps({"colt-web:old": {
        "containers": ["colt-web"], "components": [["react-router", "6.30.6", "library", "", ""]]}}).encode())
    (tmp_path / "2026-12-20_0000_ACTION.json").write_bytes(json.dumps({"code": [], "images": [
        {"name": "react-router", "version": "6.30.6", "id": "CVE-2026-139998"}]}).encode())
    rows, have = cw.who_has("react-router", [("herkos.net", ROOT)])
    assert have
    assert ("running colt-web:old (colt-web)", "6.30.6", ["CVE-2026-139998"]) in rows
    assert any(w.startswith("repo herkos.net") and v == "7.18.8" and not ids for w, v, ids in rows)


def test_an_unparsed_lockfile_format_is_blind(tmp_path, monkeypatch):
    monkeypatch.setattr(cw, "UNPARSED", [])
    monkeypatch.setattr(cw, "_tracked", lambda root: ["web/yarn.lock", "web/package-lock.json",
                                                      "node_modules/x/yarn.lock"])
    cw.manifests("x")
    assert cw.UNPARSED == ["web/yarn.lock"]


def test_the_edge_check_is_reported():
    d = {"trivy": "x", "images": {}, "host": {}, "edge": {"herkos.net": {"2048": "200", "8192": "200", "65536": "414"}}}
    md = cw.render("s", "CLEAN", [], [], d, [], [("p", ROOT)])
    assert "| herkos.net | 200 | 200 | 414 |" in md
    assert cw.public_hosts() and all("." in h for h in cw.public_hosts())


def _droplet():
    return {"trivy": "Version: 0.69.3", "host": {"packages": ["openssh-server"]}, "images": {
        "ghcr.io/feranicus/colt-web:latest": {"rows": remote.summarize(TRIVY)[0], "containers": ["colt-web"],
                                              "projects": ["colt-stack"], "local_build": True},
        "postgres:16-alpine": {"rows": [["HIGH", "CVE-2026-9", "libpq", "16.1", "16.2", "alpine"]],
                               "containers": ["crm-postgres"], "projects": ["crm"], "local_build": False},
        "grafana/grafana:latest": {"rows": [["CRITICAL", "CVE-2026-8", "grafana", "11", "12", "gobinary"]],
                                   "containers": ["videodead-grafana-1"], "projects": ["videodead"]},
        "lscr.io/linuxserver/chromium:latest": {"blind": "skipped: only 400 MB available",
                                                "containers": ["videodead-browser-1"], "projects": []}}}


def test_image_ownership_is_measured_not_guessed_from_the_name():
    d = _droplet()["images"]
    assert cw.owner_of("ghcr.io/feranicus/colt-web:latest", d["ghcr.io/feranicus/colt-web:latest"]) == "ours-build"
    assert cw.owner_of("postgres:16-alpine", d["postgres:16-alpine"]) == "ours-upstream", \
        "postgres has no slash either; only the missing registry digest marks a local build"
    assert cw.owner_of("grafana/grafana:latest", d["grafana/grafana:latest"]) == "other"
    assert cw.owner_of("jhw-web:local", {"containers": ["jhw-web"], "local_build": True}) == "ours-build"


def test_a_skipped_image_is_blind_and_other_stacks_never_drive_action():
    img_f, blind = cw.image_findings(_droplet())
    assert any("chromium" in b for b in blind)
    others = [f for f in img_f if f["owner"] == "other"]
    assert others and all(f["sev"] == "CRITICAL" for f in others)
    assert cw.verdict([], others, []) == "WATCH", "a fixable CRITICAL in VideoDead is not our ACTION"


def test_an_empty_droplet_answer_is_blind_not_clean():
    _, blind = cw.image_findings({"trivy": "", "images": {}, "host": {"packages": []}})
    assert len(blind) == 2 and cw.verdict([], [], blind) == "UNKNOWN"


@pytest.mark.parametrize("code,img,blind,want", [
    ([], [], [], "CLEAN"),
    ([{"sev": "MEDIUM", "fixed": "1.2"}], [], [], "WATCH"),
    ([{"sev": "HIGH", "fixed": ""}], [], [], "WATCH"),
    ([{"sev": "HIGH", "fixed": "7.18.3"}], [], [], "ACTION"),
    ([], [{"sev": "CRITICAL", "fixed": "1", "owner": "ours-upstream"}], [], "ACTION"),
    ([], [], ["droplet scan timed out"], "UNKNOWN"),
    ([{"sev": "HIGH", "fixed": "2"}], [], ["droplet down"], "ACTION"),
])
def test_verdicts(code, img, blind, want):
    assert cw.verdict(code, img, blind) == want
    assert cw.EXIT[want] == {"CLEAN": 0, "WATCH": 0, "ACTION": 3, "UNKNOWN": 2}[want]


# ------------------------------------------------------------------ the plan and the report

def test_the_plan_bumps_each_package_once_to_the_version_that_fixes_every_advisory():
    extra = dict(ROWS[0], sev="CRITICAL", id="CVE-2026-2", fixed="7.18.8")
    found, _ = cw.scan_code(ROWS, http=fake_osv)
    plan = cw.plan_code(found + [extra])
    rr = plan[("herkos.net", "webapp/frontend/package-lock.json")]["react-router"]
    assert rr["fixed"] == "7.18.8" and rr["worst"] == "CRITICAL"
    assert set(rr["ids"]) == {"CVE-2026-139998", "CVE-2026-2"}
    assert "MAJOR VERSION" in cw.action_code("npm", "react-router", rr, "webapp/frontend/package-lock.json")
    j = plan[("jobhw.org", "backend/requirements.txt")]["jinja2"]
    assert cw.action_code("PyPI", "jinja2", j, "backend/requirements.txt") == \
        "pin jinja2==3.1.3 in backend/requirements.txt"


def test_the_report_flags_what_needs_doing_and_names_what_it_could_not_see():
    found, _ = cw.scan_code(ROWS, http=fake_osv)
    img_f, blind = cw.image_findings(_droplet())
    v = cw.verdict(found, img_f, blind)
    md = cw.render("2026-12-20_0540", v, found, img_f, _droplet(), blind, [("herkos.net", ROOT)])
    assert v == "ACTION" and md.startswith("# CVE watch 2026-12-20_0540 - ACTION")
    assert "- [!] HIGH react-router 6.30.6 -> 7.18.3" in md
    assert "- [!] CRITICAL starlette 1.7.0 -> 1.7.1" in md
    assert "- [!] HIGH openssl 3.0.15-1 -> 3.0.16-1" in md
    assert "NO FIXED VERSION YET" in md and "left-pad" in md
    assert "- [!] CRITICAL grafana" not in md, "other stacks are reported, never flagged as ours"
    assert "openssh-server" in md and "chromium" in md
    # the ship-log summary on the droplet reads exactly these marks
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import ship_log
    att = ship_log.attention_lines(md)
    assert any("react-router" in a for a in att) and not any("grafana" in a for a in att)


def test_reports_are_gitignored_because_the_repo_is_public():
    gi = [ln.strip() for ln in open(os.path.join(ROOT, ".gitignore"), encoding="utf-8")]
    assert "security-reports/" in gi


def test_public_mode_prints_counts_not_package_names(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cw, "REPORT_DIR", str(tmp_path))
    monkeypatch.setattr(cw, "project_roots", lambda: [("herkos.net", ROOT)])
    monkeypatch.setattr(cw, "inventory", lambda roots: ROWS)
    monkeypatch.setattr(cw, "_http", fake_osv)
    monkeypatch.setattr(cw, "scan_droplet", lambda *a, **k: (_droplet(), ""))
    rc = cw.run(ssh_cmd=["x"], target="y", public=True)
    out = capsys.readouterr().out
    assert rc == 3
    assert "react-router" not in out and "starlette" not in out and "CVE-" not in out
    assert "CRITICAL" in out and "ACTION" in out
    assert os.path.exists(tmp_path / "latest.md")


# ------------------------------------------------------------------ wiring

def test_ship_runs_it_after_every_release_and_the_daily_workflow_runs_it_off_box():
    ship = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    tree = ast.parse(ship)
    calls = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call)
             and "cvewatch.py" in ast.unparse(n)]
    assert any("--send" in c for c in calls), "ship.py must run cvewatch.py --send"
    wf = open(os.path.join(ROOT, ".github", "workflows", "cve-daily.yml"), encoding="utf-8").read()
    assert "schedule:" in wf and "python cvewatch.py --public --send" in wf
    assert "upload-artifact" not in wf, "a public repo must not publish the CVE map"
    assert "set -o pipefail" in wf
    # 24 Dec 2026: the same run repairs. A scan that could not see is still red, a repairable HIGH is not.
    assert wf.index("cvewatch.py --public --send") < wf.index("ship.py --remediate") and '[ "$rc" = 3 ]' in wf


def test_the_edge_check_asks_as_a_browser():
    """20 Dec 18:09: herkos.net / s4biz.io read 404 at 2k and 8k - the bot gate answering curl's
    own user agent, not a URI cap. The UA has one home, check_bot_gate.BROWSER."""
    import check_bot_gate
    seen = {}

    class R:
        returncode, stdout, stderr = 0, b'CVEWATCH_JSON {"images": {}}', b""

    def runner(cmd, **kw):
        seen["cmd"] = cmd[-1]
        return R()
    cw.scan_droplet(["ssh"], "root@x", runner=runner)
    assert "--ua" in seen["cmd"] and "Chrome/120" in seen["cmd"]
    assert seen["cmd"].startswith("python3 - --ua '")
    tree = ast.parse(open(os.path.join(ROOT, "deploy", "cvewatch", "remote.py"), encoding="utf-8").read())
    curls = [[c.value if isinstance(c, ast.Constant) else "<var>" for c in n.elts]
             for n in ast.walk(tree) if isinstance(n, ast.List) and n.elts
             and isinstance(n.elts[0], ast.Constant) and n.elts[0].value == "curl"]
    edge = [c for c in curls if "%{http_code}" in c]     # the probes of OUR proxy, not downloads
    assert edge and all("-A" in c for c in edge)


def test_the_server_itself_is_scanned_not_only_its_containers():
    """22 Dec 2026: 'does it take care only on containers? or also Ubuntu itself'. It did only
    count pending apt upgrades; now trivy reads the whole host filesystem outside Docker."""
    d = {"trivy": "x", "images": {}, "host": {},
         "host_scan": {"os": "ubuntu 24.04", "rows": [
             ["HIGH", "CVE-H1", "openssl", "3.0.13-0ubuntu3.4", "3.0.13-0ubuntu3.6", "ubuntu", "fixed"],
             ["CRITICAL", "CVE-H2", "urllib3", "1.26.5", "2.5.0", "python-pkg", "fixed"]]}}
    img_f, blind = cw.image_findings(d)
    host = [f for f in img_f if f["owner"] == "host"]
    assert [f["id"] for f in host] == ["CVE-H1", "CVE-H2"] and not [b for b in blind if "host packages" in b]
    c = cw.counts([], img_f)
    assert c[("host", "CRITICAL", True)] == 1 and c[("host", "HIGH", True)] == 1
    assert ("images", "HIGH", True) not in c, "the host is its own row, not an image"
    assert cw.verdict([], img_f, []) == "ACTION", "a fixable CRITICAL on the server is ours to fix"
    md = cw.render("s", "ACTION", [], img_f, d, [], [("p", ROOT)])
    assert "the server itself" in md and "urllib3" in md
    src = open(os.path.join(ROOT, "deploy", "cvewatch", "remote.py"), encoding="utf-8").read()
    assert '"trivy", "rootfs"' in src and '"/var/lib/docker"' in src


APT = """Reading package lists...
Inst linux-modules-6.8.0-163-generic (6.8.0-163.163 Ubuntu:24.04/noble-updates [amd64])
Inst linux-image-6.8.0-163-generic (6.8.0-163.163 Ubuntu:24.04/noble-updates [amd64])
Inst linux-image-virtual [6.8.0-155.155] (6.8.0-163.163 Ubuntu:24.04/noble-updates [amd64])
Inst libc6 [2.39-0ubuntu8.13] (2.39-0ubuntu8.14 Ubuntu:24.04/noble-updates, Ubuntu:24.04/noble-security [amd64])
Inst tzdata [2026a] (2026b Ubuntu:24.04/noble-updates [all])
Conf libc6 (2.39-0ubuntu8.14 Ubuntu:24.04/noble-security [amd64])
"""


def test_a_waiting_kernel_is_counted_whichever_pocket_it_is_in(monkeypatch):
    """25 Dec 2026: 0 pending, beside 313 kernel findings whose fix Ubuntu had published in noble-updates."""
    spec = importlib.util.spec_from_file_location("cvewatch_remote_apt", os.path.join(ROOT, "deploy", "cvewatch", "remote.py"))
    agent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(agent)
    asked = []
    # apt's own behaviour: `upgrade` keeps back what needs a NEW package, so the kernel is not in its answer.
    monkeypatch.setattr(agent, "sh", lambda a, **k: asked.append(a) or (0, APT if "dist-upgrade" in a else "\n".join(
        ln for ln in APT.splitlines() if "linux-" not in ln), ""))
    assert agent.apt_security() == {"packages": ["libc6", "linux-image-6.8.0-163-generic", "linux-image-virtual"]}
    assert all("-s" in a for a in asked), "a simulation, never an installation"
    import secaudit
    ln = next(x for x in secaudit.AUDIT.splitlines() if x.startswith("apt-get "))
    assert ln.startswith("apt-get -s dist-upgrade")
    rx = re.search(r"security: \$\(grep -ciE '([^']+)'", secaudit.AUDIT).group(1)
    assert sum(bool(re.search(rx, x, re.I)) for x in APT.splitlines()) == 3


def test_an_old_agent_without_a_host_scan_is_blind_about_the_host():
    _, blind = cw.image_findings({"trivy": "Version: 0.69.3", "images": {"a:1": {"rows": []}}, "host": {}})
    assert any("host packages" in b for b in blind)
