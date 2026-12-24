"""deploy/critfix/rebuild.py - build one entry of agent.REBUILDS on a GitHub runner.

    python3 deploy/critfix/rebuild.py --matrix        the workflow matrix (name + release), as JSON
    python3 deploy/critfix/rebuild.py --trivy         version, sha256 and url of the pinned scanner
    python3 deploy/critfix/rebuild.py NAME OUTDIR      OUTDIR/NAME.tar.gz and .sha256

A Go service carries the standard library it was compiled with, so a Go security release reaches it
only through a rebuild. Upstreams take days to weeks. This compiles the SAME released source, at a
pinned commit, with the fixed Go, and refuses to publish a binary that does not prove it: the
embedded build info must name that Go version and every raised module.

The table lives in agent.py, because the droplet agent (which travels alone over ssh) must compute the
same release name this publishes under.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import agent  # noqa: E402


def matrix():
    return {"include": [{"name": n, "release": "go-rebuild-%s-%s" % (n, agent.rebuild_key(n))}
                        for n in sorted(agent.REBUILDS)]}


def run(args, cwd=None, env=None, check=True):
    print("  $ " + " ".join(args), flush=True)
    r = subprocess.run(args, cwd=cwd, env=dict(os.environ, **(env or {})))
    if check and r.returncode != 0:
        sys.exit("[X] rc %d: %s" % (r.returncode, " ".join(args)))
    return r.returncode


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v.split("-")[0].split("+")[0]))


def proves(info, go_version, gets):
    """What is wrong with this `go version -m` output: [] when the binary is what we meant to build."""
    bad = []
    if not re.search(r"(^|\s)go%s(\s|$)" % re.escape(go_version), info.splitlines()[0] if info else ""):
        bad.append("not built with go%s" % go_version)
    have = {m.group(1): m.group(2) for m in re.finditer(r"^\s+dep\s+(\S+)\s+(v\S+)", info, re.M)}
    for want in gets:
        mod, ver = want.rsplit("@", 1)
        # a module the binary does not link is not a finding; an older copy is
        if mod in have and _ver(have[mod]) < _ver(ver):
            bad.append("%s is %s, wanted %s" % (mod, have[mod], ver))
    return bad


def compile_all(spec, src, out, env):
    for path, pkg in spec["files"].items():
        args = ["go", "build", "-trimpath", "-ldflags", "-s -w " + spec["ldflags"]]
        if spec["tags"]:
            args += ["-tags", spec["tags"]]
        if run(args + ["-o", os.path.join(out, path), pkg], cwd=os.path.join(src, spec["dir"]), env=env, check=False):
            return False
    return True


def build(name, outdir):
    spec = agent.REBUILDS[name]
    outdir = os.path.abspath(outdir)
    src, root = os.path.join(outdir, "src"), os.path.join(outdir, "root")
    if spec.get("big") and os.environ.get("GITHUB_ACTIONS") == "true":
        # Alloy's modules and build cache need more than the room a runner starts with. Runner only, never a PC.
        run(["sudo", "rm", "-rf", "/usr/share/dotnet", "/usr/local/lib/android", "/opt/ghc"], check=False)
    os.makedirs(root, exist_ok=True)
    run(["git", "clone", "-q", "--depth", "1", "--branch", spec["tag"], "https://github.com/%s.git" % spec["repo"], src])
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=src, capture_output=True, text=True).stdout.strip()
    if head != spec["commit"]:
        sys.exit("[X] tag %s now points at %s, not the pinned %s - refusing to build" % (spec["tag"], head, spec["commit"]))
    if spec.get("ui"):
        ui = os.path.join(src, "web", "ui")
        run(["curl", "-fsSL", "-o", os.path.join(outdir, "ui.tgz"), spec["ui"]])
        run(["tar", "xzf", os.path.join(outdir, "ui.tgz"), "-C", ui])
        run(["bash", "scripts/compress_assets.sh"], cwd=src)
    mod = os.path.join(src, spec["dir"])
    vendored = os.path.isdir(os.path.join(mod, "vendor")) and not spec["get"]
    # GOTOOLCHAIN=local: a go.mod cannot make the runner download a different (older) toolchain.
    env = {"CGO_ENABLED": "0", "GOWORK": "off", "GOTOOLCHAIN": "local", "GOFLAGS": "-mod=vendor" if vendored else "-mod=mod"}
    gets = list(spec["get"])
    if gets:
        run(["go", "get"] + gets, cwd=mod, env=env)
    if spec["try"]:
        saved = {f: open(os.path.join(mod, f), "rb").read() for f in ("go.mod", "go.sum")}
        ok = (run(["go", "get"] + spec["try"], cwd=mod, env=env, check=False) == 0
              and compile_all(spec, src, root, env))
        if ok:
            gets += spec["try"]
        else:
            print("  [!] does not build with %s - building without" % ", ".join(spec["try"]))
            for f, data in saved.items():
                with open(os.path.join(mod, f), "wb") as fh:
                    fh.write(data)
    if gets == list(spec["get"]) and not compile_all(spec, src, root, env):
        sys.exit("[X] %s does not build" % name)
    for path in spec["files"]:
        exe = os.path.join(root, path)
        info = subprocess.run(["go", "version", "-m", exe], capture_output=True, text=True).stdout
        bad = proves(info, agent.GO_VERSION, gets)
        if bad:
            sys.exit("[X] %s: %s" % (path, "; ".join(bad)))
        if spec["check"]:                    # a Grafana plugin only runs inside Grafana
            run([exe] + spec["check"])
    tgz = os.path.join(outdir, name + ".tar.gz")
    with tarfile.open(tgz, "w:gz") as tf:
        for path in sorted(spec["files"]):
            tf.add(os.path.join(root, path), arcname=path)
    with open(tgz, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    with open(tgz + ".sha256", "w") as fh:
        fh.write(sha + "\n")
    print("  OK %s  %d bytes  sha256 %s" % (tgz, os.path.getsize(tgz), sha))


if __name__ == "__main__":
    if sys.argv[1:] == ["--matrix"]:
        print(json.dumps(matrix()))
    elif sys.argv[1:] == ["--trivy"]:                 # the pipeline's scanner: same pin as the droplet's
        print(agent.TRIVY["version"], agent.TRIVY["sha256"], agent.TRIVY["url"])
    elif len(sys.argv) == 3 and sys.argv[1] in agent.REBUILDS:
        build(sys.argv[1], sys.argv[2])
    else:
        sys.exit(__doc__)
