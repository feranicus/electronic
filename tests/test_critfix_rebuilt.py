"""24 Dec 2026: the findings no upstream release fixes yet. A major release with what its users still need, Grafana's own
plugins, the log shipper, and two programs on the server. No docker and no server: `sh` answers like them."""
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tarfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_s = importlib.util.spec_from_file_location("critfix_agent_rebuilt", os.path.join(ROOT, "deploy", "critfix", "agent.py"))
agent = importlib.util.module_from_spec(_s)
_s.loader.exec_module(agent)
NODE = shutil.which("node")


def _ctr(**kw):
    return dict({"name": "g", "ref": "critfix/x:1", "origin": "grafana/grafana:latest", "image_id": "old", "project": "v", "service": "grafana",
                 "env": [], "cmd": [], "entrypoint": [], "mounts": [], "user": "472"}, **kw)


def _go(path):
    return {"id": "CVE-2026-97044", "pkg": "stdlib", "severity": "HIGH", "installed": "v1.27.3", "fixed": "1.27.5", "status": "fixed",
            "class": "lang-pkgs", "type": "gobinary", "path": path}


def _tgz(files):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as tf:
        for n, data in files.items():
            ti = tarfile.TarInfo(n)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    return b.getvalue()


def _published(args, content=b"new"):
    """curl, answered from the REBUILDS table."""
    name = next(n for n in agent.REBUILDS if "/go-rebuild-%s-%s/" % (n, agent.rebuild_key(n)) in args[-1])
    data = _tgz({p: content for p in agent.REBUILDS[name]["files"]})
    with open(args[args.index("-o") + 1], "wb") as fh:
        fh.write(hashlib.sha256(data).hexdigest().encode() if args[-1].endswith(".sha256") else data)
    return 0, "", ""


# ------------------------------------------------------------------ a major release, with its bridge

def test_only_a_major_that_was_tried_is_taken():
    assert agent.major_fix("domutils", "3.2.2", "4.1.0") == "4.1.2"
    assert agent.major_fix("domutils", "3.2.2", "4.9.0") == "", "a fix above what was tried is not this one"
    assert agent.major_fix("domutils", "2.8.0", "4.1.0") == "" and agent.major_fix("tar", "7.5.22", "8.0.2") == ""
    f = dict(_go("app/node_modules/domutils/package.json"), pkg="domutils", type="node-pkg", installed="3.2.2", fixed="4.1.0")
    assert agent.derive_plan([f])[2] == [("domutils", "4.1.2", "/app/node_modules/domutils")]


@pytest.mark.skipif(not NODE or not shutil.which("sh") or os.name == "nt", reason="runs the image's own build step: sh and node")
def test_the_bridge_gives_back_what_version_3_users_call(tmp_path):
    """Run as it stands in the Dockerfile, on a file that ends in a comment without a line end, as domutils 4.1.2's does."""
    pkg = tmp_path / "node_modules" / "domutils"
    dh = pkg / "node_modules" / "domhandler"
    for d in (pkg / "dist", dh):
        d.mkdir(parents=True)
    (pkg / "package.json").write_bytes(b'{"name":"domutils","type":"module","exports":"./dist/index.js"}')
    (pkg / "dist" / "index.js").write_bytes(b"export const find = 1;\n//# sourceMappingURL=index.js.map")
    (dh / "package.json").write_bytes(b'{"name":"domhandler","type":"module","exports":"./i.js"}')
    names = ["isTag", "isCDATA", "isText", "isComment", "isDocument", "hasChildren"]
    (dh / "i.js").write_bytes("".join("export const %s = () => 1;\n" % n for n in names).encode())
    df = agent.dockerfile_for("x", "", [], [("domutils", "4.1.2", pkg.as_posix())], "node")
    step = re.search(r"printf .*?>> '[^']*'", df).group(0)
    assert df.index("cp -a") < df.index("printf") < df.index("prove.mjs after")
    subprocess.run(["sh", "-c", step], check=True, timeout=30)
    r = subprocess.run([NODE, "--input-type=module", "-e", "import * as d from 'domutils'; console.log(Object.keys(d).join())"],
                       cwd=str(tmp_path), capture_output=True, timeout=60)
    assert set(r.stdout.decode().strip().split(",")) == set(names) | {"find", "findOneChild"}, r.stderr.decode()[-300:]


def test_a_package_without_a_bridge_gets_none():
    assert "printf" not in agent.dockerfile_for("x", "", [], [("parse5", "8.1.1", "/a/node_modules/parse5")], "node")


# ------------------------------------------------------------------ what a critfix/ image was made from

def test_an_origin_nobody_recorded_is_read_from_the_name():
    """23 Dec 2026: cadvisor's origin was a critfix/ name, so its finished rebuild was never tried."""
    up = agent.upstream_of("critfix/critfix_ghcr-io_google_cadvisor:80b2a6e53fd9")
    assert up == agent.REBUILDS["cadvisor"]["image"] and agent.repo_of(up) in agent.REBUILDS["cadvisor"]["match"]
    assert agent.upstream_of("critfix/go-caddy:1") == agent.REBUILDS["caddy"]["image"]
    assert agent.upstream_of("critfix/grafana_alloy:1") == "grafana/alloy:v1.23.0"
    assert agent.upstream_of("critfix/something:1") == "critfix/something:1" and agent.upstream_of("redis:7") == "redis:7"


def test_the_containers_list_uses_it(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "s.json"))
    monkeypatch.setattr(agent, "project_image", lambda c: "")
    raw = [{"Name": "/videodead-cadvisor-1", "Image": "sha256:1", "Mounts": [], "Config": {
        "Image": "critfix/ghcr-io_google_cadvisor:8", "Labels": {"com.docker.compose.project": "videodead"}}}]
    monkeypatch.setattr(agent, "sh", lambda args, **k: (0, "id\n" if args[1] == "ps" else json.dumps(raw), ""))
    assert agent.containers()[0]["origin"] == agent.REBUILDS["cadvisor"]["image"]


# ------------------------------------------------------------------ Grafana's plugins

LOKI = "usr/share/grafana/data/plugins-bundled/loki/gpx_grafana-loki-datasource_linux_amd64"
PROM = "usr/share/grafana/data/plugins-bundled/prometheus/gpx_grafana-prometheus-datasource_linux_amd64"


def _overlay(monkeypatch, tmp_path, versions, env=()):
    built, tried = [], []

    def sh(args, **k):
        if args[0] == "curl":
            return _published(args)
        if "--entrypoint" in args:
            return 0, json.dumps({"info": {"version": versions[args[-1].split("/")[-2]]}}), ""
        if "build" in args:
            assert os.path.isfile(os.path.join(args[-1], "root", LOKI)) or versions["loki"] != "13.2.6"
            built.append(open(os.path.join(args[-1], "Dockerfile")).read())
        return 0, "", ""
    monkeypatch.setattr(agent, "sh", sh)
    monkeypatch.setattr(agent, "WORK", str(tmp_path))
    monkeypatch.setattr(agent, "image_id", lambda r: "id")
    monkeypatch.setattr(agent, "scan", lambda r: ([], ""))
    r = agent.overlay_plugins(_ctr(env=list(env)), "critfix/base:1", [_go(LOKI), _go(PROM)], tried)
    return r, built, tried


def test_the_plugins_in_use_are_rebuilt_and_exactly_they_are_allowed_unsigned(monkeypatch, tmp_path):
    (ref, left), built, _ = _overlay(monkeypatch, tmp_path, {"loki": "13.2.6", "prometheus": "13.3.2"})
    df = built[0]
    assert ref.startswith("critfix/grafana_grafana:") and left == []
    assert "ENV GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS=loki,prometheus\nUSER 472\n" in df
    assert df.count("MANIFEST.txt") == 2 and "COPY root/%s /%s\n" % (LOKI, LOKI) in df
    assert df.index("rm -f") < df.index("COPY"), "the old binary leaves in its own layer"


def test_another_plugin_version_is_not_mixed_with_our_binary(monkeypatch, tmp_path):
    (ref, _), built, tried = _overlay(monkeypatch, tmp_path, {"loki": "13.2.7", "prometheus": "13.3.2"})
    assert "loki" not in built[0] and "UNSIGNED_PLUGINS=prometheus\n" in built[0] and "the image has 13.2.7" in " ".join(tried)


def test_a_setting_of_the_stack_that_would_win_stops_it(monkeypatch, tmp_path):
    (ref, left), built, tried = _overlay(monkeypatch, tmp_path, {"loki": "13.2.6", "prometheus": "13.3.2"}, [agent.UNSIGNED + "=x"])
    assert ref == "critfix/base:1" and len(left) == 2 and not built and "would not load" in tried[0]


def test_the_rehearsal_sees_a_plugin_that_does_not_load():
    """Grafana starts and answers every page without it, so only the log says so."""
    line = 'logger=plugins.validation t=2026-12-24T09:00:0%d.1Z level=error msg="Plugin validation failed" pluginId=loki'
    assert agent.BROKEN_CODE.search(line % 1)
    assert agent.STAMP.sub("", line % 1) == agent.STAMP.sub("", line % 2), "today's own complaint is not the new image's fault"


# ------------------------------------------------------------------ programs on the server

@pytest.fixture
def host(tmp_path, monkeypatch):
    root = tmp_path / "root"
    for p in agent.REBUILDS["tailscale"]["files"]:
        f = root / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"old")
    monkeypatch.setattr(agent, "HOST_ROOT", str(root) + "/")
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "WORK", str(tmp_path))
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    w = {"have": "1.106.6", "comes_back": True, "calls": []}

    def content():
        return {p: (root / p).read_bytes() for p in agent.REBUILDS["tailscale"]["files"]}

    def sh(args, **k):
        w["calls"].append(args)
        if args[0] == "curl":
            return _published(args)
        if args[-1] == "--version":
            return 0, (w["have"] if args[0].startswith(str(root)) else "1.106.8") + "\n", ""
        if args[:2] == ["tailscale", "status"]:
            ok = w["comes_back"] or set(content().values()) == {b"old"}
            return 0, json.dumps({"BackendState": "Running" if ok else "NeedsLogin"}), ""
        return 0, "", ""
    monkeypatch.setattr(agent, "sh", sh)
    w["content"] = content
    return w


def test_tailscale_is_replaced_and_its_tunnel_is_asked(host):
    out = agent.host_go("tailscale")
    assert set(host["content"]().values()) == {b"new"} and "tunnel state Running as before" in out
    host["calls"].clear()
    assert "already" in agent.host_go("tailscale")
    assert not any(c[0] in ("curl", "systemctl") for c in host["calls"]), "nothing is restarted again in the next ship"


def test_a_tunnel_that_does_not_come_back_gets_the_old_version(host):
    host["comes_back"] = False
    out = agent.host_go("tailscale")
    assert "[!!]" in out and set(host["content"]().values()) == {b"old"}
    assert [c for c in host["calls"] if c[:2] == ["systemctl", "restart"]] == [["systemctl", "restart", "tailscaled"]] * 2
    assert not os.path.exists(agent.STATE), "a failure is not remembered as done"


def test_a_newer_release_on_the_server_is_never_replaced(host):
    host["have"] = "1.108.0"
    assert "left alone" in agent.host_go("tailscale") and set(host["content"]().values()) == {b"old"}
