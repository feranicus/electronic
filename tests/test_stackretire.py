"""stackretire.py: Amnezia VPN comes off the droplet, backed up first, and nothing else moves.

The droplet half runs here against a SIMULATED docker (class 20): a stub that keeps container
state in a JSON file and answers ps / inspect / cp / stop / rm / network / rmi. The test asserts the
stub WAS consulted, that the backup exists and is readable BEFORE anything was removed, that the
other stacks are untouched, and that the firewall is only ever read.
"""
import ast
import json
import os
import stat
import subprocess
import sys
import tarfile
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import stackretire as sr  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_teamwork import shell_harness_allowed  # noqa: E402  ONE HOME for "may this box run POSIX stubs"

_OK, _WHY = shell_harness_allowed()
posix = pytest.mark.skipif(not _OK, reason=_WHY or "no POSIX harness")

DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
S = os.environ["FAKE_STATE"]
st = json.load(open(S))
a = sys.argv[1:]
open(S + ".log", "a").write(" ".join(a) + "\n")
def save(): json.dump(st, open(S, "w"))
if a[:1] == ["ps"]:
    allc = "-a" in a
    print("\n".join(n for n, c in st["c"].items() if allc or c["up"])); sys.exit(0)
if a[:2] == ["network", "inspect"]:
    print(sum(1 for c in st["c"].values() if a[-1] in c["nets"])); sys.exit(0)
if a[:2] == ["network", "rm"]:
    st["nets"].remove(a[2]); save(); sys.exit(0)
if a[:1] == ["inspect"]:
    c = st["c"].get(a[1])
    if a[1] in st.get("subnets", {}):
        print(json.dumps([{"IPAM": {"Config": [{"Subnet": st["subnets"][a[1]]}]}}])); sys.exit(0)
    if not c: print("[]"); sys.exit(1)
    print(json.dumps([{"Config": {"Image": c["image"]}, "Image": c["iid"], "State": {"Status": "running"},
        "HostConfig": {"PortBindings": {"1/tcp": [{"HostIp": c.get("ip", "")}]}},
        "Mounts": [{"Source": m} for m in c["mounts"]],
        "NetworkSettings": {"Networks": {n: {} for n in c["nets"]}, "Ports": {p: [] for p in c["ports"]}}}]))
    sys.exit(0)
if a[:1] == ["cp"]:
    os.makedirs(a[2], exist_ok=True); open(os.path.join(a[2], "wg0.conf"), "w").write("PrivateKey = x\n"); sys.exit(0)
if a[:1] == ["stop"]:
    st["c"][a[-1]]["up"] = False; save(); sys.exit(0)
if a[:2] == ["rm", "-f"]:
    st["c"].pop(a[2]); save(); sys.exit(0)
if a[:1] == ["rmi"]:
    st["images"].remove(a[1]); save(); sys.exit(0)
sys.exit(0)
'''


@pytest.fixture
def droplet(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, body in (("docker", DOCKER),
                       ("ss", "#!/bin/sh\necho 'udp UNCONN 0 0 0.0.0.0:22 0.0.0.0:*'\n"),
                       ("curl", "#!/bin/sh\nprintf 200\n"),
                       ("ufw", "#!/bin/sh\necho '44610/udp ALLOW Anywhere'\n"),
                       ("iptables", "#!/bin/sh\nexit 0\n")):
        p = bin_ / name
        p.write_bytes(textwrap.dedent(body).encode() if name != "docker" else body.encode())
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    mount = tmp_path / "amnezia-data"
    mount.mkdir()
    (mount / "clients.json").write_bytes(b"{}")
    state = tmp_path / "state.json"
    state.write_bytes(json.dumps({
        "c": {"amnezia-awg2": {"up": True, "image": "amnezia-awg2", "iid": "sha256:aaa", "mounts": [str(mount)],
                               "nets": ["amnezia-dns-net", "shared-empty"], "ports": ["44610/udp"]},
              "videodead-caddy-1": {"up": True, "image": "caddy:2-alpine", "iid": "sha256:ccc", "mounts": [],
                                    "nets": ["videodead_appnet"], "ports": ["443/tcp"]},
              "joplin-server": {"up": True, "image": "joplin/server", "iid": "sha256:jjj", "mounts": [],
                                "nets": ["joplin"], "ports": []}},
        "nets": ["amnezia-dns-net", "videodead_appnet", "joplin", "shared-empty"],
        "images": ["sha256:aaa", "sha256:ccc", "sha256:jjj"]}).encode())
    env = dict(os.environ, PATH=str(bin_) + os.pathsep + os.environ["PATH"], FAKE_STATE=str(state),
               RETIRE_DIR=str(tmp_path / "retired"))
    return {"env": env, "state": state, "retired": tmp_path / "retired", "mount": mount}


def _run(d, mode):
    r = subprocess.run([sys.executable, "-", mode, "amnezia", "amnezia", "/opt/amnezia", "", "herkos.net"],
                       input=sr.REMOTE.encode(), capture_output=True, env=d["env"], timeout=60)
    line = [l for l in r.stdout.decode().splitlines() if l.startswith("RETIRE_JSON ")]
    assert line, r.stderr.decode()[-500:]
    return json.loads(line[0][len("RETIRE_JSON "):])


@posix
@pytest.mark.parametrize("ip, refused", [("172.29.172.1", True), ("127.0.0.1", False)])
def test_a_stack_whose_address_another_service_uses_stays(droplet, ip, refused):
    """20 Dec 2026: the VPN went, its network with it, and joplin-server could never start again."""
    st = json.loads(droplet["state"].read_bytes())
    st["subnets"] = {"amnezia-dns-net": "172.29.172.0/24"}
    st["c"]["joplin-server"]["ip"] = ip
    droplet["state"].write_bytes(json.dumps(st).encode())
    res = _run(droplet, "apply")
    left = json.loads(droplet["state"].read_bytes())["c"]
    assert ("amnezia-awg2" in left) == refused
    assert ("joplin-server publishes on 172.29.172.1" in res.get("refused", "")) == refused


@posix
def test_plan_changes_nothing(droplet):
    res = _run(droplet, "plan")
    st = json.loads(droplet["state"].read_bytes())
    assert [c["name"] for c in res["containers"]] == ["amnezia-awg2"]
    assert res["ports"] == ["44610/udp"]
    assert "amnezia-awg2" in st["c"] and not droplet["retired"].exists()
    assert any("44610" in l for l in res["firewall_mentions"]), "firewall rules are REPORTED"


@posix
def test_apply_backs_up_first_removes_only_amnezia_and_verifies(droplet):
    res = _run(droplet, "apply")
    st = json.loads(droplet["state"].read_bytes())
    log = open(str(droplet["state"]) + ".log").read().splitlines()
    assert any(l.startswith("ps") for l in log), "the stub was consulted (class 20)"
    # backup exists, is readable, holds the inner config AND the bind mount, and is private
    arch = res["backup"]["path"]
    with tarfile.open(arch) as t:
        names = t.getnames()
    assert any(n.endswith("wg0.conf") for n in names) and any(n.endswith("clients.json") for n in names)
    assert oct(os.stat(arch).st_mode & 0o777) == "0o600"
    # the cp (backup) happened before the rm (removal)
    cp = [i for i, l in enumerate(log) if l.startswith("cp ")]
    rm = [i for i, l in enumerate(log) if l.startswith("rm -f")]
    assert cp and rm and max(cp) < min(rm)
    # only amnezia went
    assert "amnezia-awg2" not in st["c"]
    assert {"videodead-caddy-1", "joplin-server"} <= set(st["c"])
    assert st["nets"] == ["videodead_appnet", "joplin", "shared-empty"], \
        "only the stack's OWN networks go, even an empty foreign one stays"
    assert st["images"] == ["sha256:ccc", "sha256:jjj"]
    assert res["left"] == [] and res["others_lost"] == [] and res["ports_still_listening"] == []
    assert res["sites"] == {"herkos.net": "200"}
    assert sr.report(res, sr.RETIRABLE["amnezia"]) == 0


@posix
def test_second_run_is_a_no_op(droplet):
    _run(droplet, "apply")
    res = _run(droplet, "apply")
    assert res["containers"] == [] and "backup" not in res


@posix
def test_an_unreadable_backup_removes_nothing(droplet, tmp_path):
    tar = tmp_path / "bin" / "tar"
    tar.write_bytes(b"#!/bin/sh\nexit 2\n")
    tar.chmod(0o755)
    res = _run(droplet, "apply")
    st = json.loads(droplet["state"].read_bytes())
    assert "NOTHING was removed" in res["refused"] and "amnezia-awg2" in st["c"]
    assert sr.report(res, sr.RETIRABLE["amnezia"]) == 1


def test_it_cannot_be_pointed_at_the_shared_infrastructure(capsys):
    for s in ("videodead", "joplin", "caddy", "colt-web", "nonsense", ""):
        assert sr.run(s, apply=True, runner=lambda *a, **k: pytest.fail("ssh was attempted")) == 2


def test_the_firewall_is_only_ever_read():
    tree = ast.parse(sr.REMOTE)
    cmds = [" ".join(c.value for c in n.elts if isinstance(c, ast.Constant))
            for n in ast.walk(tree) if isinstance(n, ast.List)]
    fw = [c for c in cmds if "ufw" in c or "iptables" in c or "nft" in c]
    assert fw and all(("status" in c or " -S" in c) for c in fw), fw
    # Write verbs are checked on the FIREWALL commands only: curl's `-A <user agent>` is not an
    # iptables append (it matched the first version of this check once the probe went browser).
    for verb in (" -A ", " -D ", " -I ", "ufw allow", "ufw delete", "ufw deny"):
        assert not any(verb in c for c in fw), verb


def test_ship_runs_it_only_behind_a_verified_ship():
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    i = src.index("if a.retire_stack and not DRY:")
    block = src[i:i + 900]
    assert "if not ok:" in block and block.index("if not ok:") < block.index("stackretire.py")
    assert '"--apply"' in block
