#!/usr/bin/env python3
"""
deploy.py — A-to-Z deploy of the Colt bots to the DigitalOcean droplet over SSH.

Two modes:
  --reuse   (RECOMMENDED for you) bots + a tiny promtail that ships into your EXISTING Loki
            (the jobhuntwow/cybergod.ai Grafana stack). Adds NO Grafana/Loki of our own.
  --deploy  standalone: also brings up our own Loki+Grafana (only if you have no existing one).

SAFE alongside Amnezia VPN / VideoDead / jobhuntwow:
  * isolated docker project (colt-stack), unique container names (colt-*), own network
  * NEVER touches the firewall (ufw); NEVER stops/removes/prunes other containers
  * bots are OUTBOUND ONLY; in --reuse we publish NOTHING
  * installs Docker only if missing; adds swap only if none exists

Run from  C:\\Python SW\\Linkedin Scraper  on Windows (uses built-in ssh/scp/tar):
    python deploy.py --inspect
    python deploy.py --reuse                     # discovers your Loki + network, ships into it
    python deploy.py --reuse --loki-url http://loki:3100/loki/api/v1/push --loki-network jobhuntwow_default
    python deploy.py --deploy --grafana-port 3001   # standalone (own Grafana), only if needed
Config via env: DROPLET_HOST, DROPLET_USER, SSH_KEY.
"""
import argparse, os, subprocess, sys, tempfile, time

HOST    = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER    = os.environ.get("DROPLET_USER", "root")
SSH_KEY = os.environ.get("SSH_KEY", "")
REMOTE  = "/opt/colt-stack"
PROJECT = "colt-stack"
LOCAL   = os.path.dirname(os.path.abspath(__file__))

# The paths the BOTS images actually build from. docker-compose.reuse.yml sets `context: .` with
# `dockerfile: assess-bot/Dockerfile` (and cassandra-bot/), and those Dockerfiles COPY
# hermes-skills/, colt_auth.py, user_store.py and the bot scripts; promtail bind-mounts obs/.
# This is the bots' equivalent of deploy_web_direct.INCLUDE and is deliberately NOT the same set —
# the web tree contains no bot Dockerfile at all, so the two scopes can be shared only as a
# MECHANISM, never as one list.
# MODULE SCOPE, not a local inside package(): a deploy-shaping constant that only exists while one
# function runs cannot be read by a test, and an unreadable constant is an untested one.
# docker-compose.ghcr.yml too: the pipeline starts the bots from it, and a copy left on the server from October
# would have started the retired promtail again.
BOTS_INCLUDE = ["docker-compose.reuse.yml", "docker-compose.ghcr.yml", "assess-bot", "cassandra-bot", "hermes-skills",
                "colt_auth.py", "user_store.py", "roles.py", "obs"]
# Gitignored by design; see deploy_web_direct.pack(). Code from the commit, secrets from the machine.
BOTS_SECRETS = ["assess-bot/.env", "cassandra-bot/.env"]


def bots_inputs_hash(root=None):
    """One hash over everything the bot images and the log shipper are made of, except the engine
    (ship.py compares that file by file). It becomes the container label `colt.inputs`, so "is this
    what the repo builds?" is answered by the running container and not by a guess.
    22 Dec 2026: cassandra's Dockerfile moved off a base with a CRITICAL libxml2, the ship printed
    "already runs the current engine - skipping the rebuild", and the old image stayed in production."""
    import hashlib
    root = root or LOCAL
    files = []
    for item in BOTS_INCLUDE:
        p = os.path.join(root, item)
        if item == "hermes-skills":
            continue
        if item == "obs":
            p = os.path.join(root, "obs", "alloy-reuse.alloy")
        if os.path.isdir(p):
            files += [os.path.join(p, f) for f in os.listdir(p)
                      if f == "Dockerfile" or f.endswith((".py", ".txt"))]
        else:
            files.append(p)
    rel = {f: os.path.relpath(f, root).replace(os.sep, "/") for f in files}
    h = hashlib.sha256()
    for f in sorted(files, key=rel.get):
        with open(f, "rb") as fh:
            # LF, whatever git's autocrlf did to this checkout: the droplet gets the commit's bytes.
            h.update(rel[f].encode() + b"\0" + fh.read().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()[:16]


# FAIL FAST, NEVER HANG. Without ConnectTimeout a stalled connect blocks forever with NO output:
# deploy.py opens ~12 separate ssh sessions and one silently hung for 40 minutes on the
# read-only `command -v docker` check (sshout uses echo=False, so not even the command printed).
# BatchMode=yes: never sit on an interactive prompt. ServerAlive*: drop a dead session in ~60s.
SSH_OPTS = (["-i", SSH_KEY] if SSH_KEY else []) + [
    "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
    "-o", "ConnectTimeout=10", "-o", "BatchMode=yes",
    "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]

def run(cmd, check=True, capture=False, echo=True, timeout=None):
    if echo: print("  $ " + " ".join(cmd))
    try:
        r = subprocess.run(cmd, text=True, timeout=timeout,
                           stdout=(subprocess.PIPE if capture else None),
                           stderr=(subprocess.STDOUT if capture else None))
    except subprocess.TimeoutExpired:
        # A hung remote command (droplet under memory pressure, or sshd throttling the Nth rapid
        # connection) used to hang subprocess.run FOREVER — ConnectTimeout/ServerAlive only cover a
        # DEAD transport, not a slow live one. Fail fast and legibly instead of a silent 6-min wait.
        print("\n[X] command exceeded %ss and was killed: %s" % (timeout, " ".join(cmd[:4])), flush=True)
        if check:
            sys.exit("[X] the droplet did not respond in time. Nothing was changed. Re-run: python ship.py\n"
                     "    (the web app deploys BEFORE this step, so cybergod.ai is already updated.)")
        class _R:  # a synthetic non-zero result for check=False callers
            returncode = 124; stdout = ""
        return _R()
    if check and r.returncode != 0:
        if capture and r.stdout: print(r.stdout)
        print("!! command failed (%d)" % r.returncode); sys.exit(r.returncode)
    return r

def ssh(cmd, check=True, capture=False, echo=True, timeout=90, retries=2):
    # every ssh gets a hard ceiling; read-only probes pass a tighter one.
    #
    # THROTTLE RETRY. deploy.py opens ~18 sessions in under a minute and OpenSSH's MaxStartups /
    # PerSourcePenalties will refuse or stall the Nth one. That is what killed a deploy on a
    # command as trivial as `printf ... > .env` — the droplet was healthy, sshd simply would not
    # accept another connection that second. A transient throttle must cost 5 seconds, not the run.
    last = None
    for i in range(max(1, retries)):
        try:
            return run(["ssh", *SSH_OPTS, "%s@%s" % (USER, HOST), cmd], check=check,
                       capture=capture, echo=(echo and i == 0), timeout=timeout)
        except SystemExit:
            raise
        except Exception as e:
            last = e
            if i < retries - 1:
                print("  (ssh failed/timed out — sshd throttle? retrying in 5s)", flush=True)
                time.sleep(5)
    raise last if last else RuntimeError("ssh failed")
# A PROBE THAT CANNOT SEE ITS SUBJECT MUST NOT ANSWER (CLAUDE.md defect class 1).
#
# THE INCIDENT, 2026-10-14 (GitHub Actions run, bad DROPLET_SSH_KEY). `run()` folds stderr into
# stdout when capturing, so a failed ssh made `sshout` return ssh's OWN error text:
#     Load key "/home/runner/.ssh/deploy_key": error in libcrypto
#     root@64.225.108.200: Permission denied (publickey,password).
# That string is non-empty, so the old `if rc == 0 or out: return out` handed it back as the
# probe's ANSWER. `ensure_docker()` then asked `if "OK" in <that>` -> no -> "docker is missing" ->
# and ran `apt-get install docker-ce containerd.io` against a production droplet that also hosts
# Amnezia VPN, VideoDead and six public domains. Only the install's own ssh failing stopped it.
# Every one of the six sshout() callers had the same shape: a transport failure read as a negative
# finding about the system.
#
# The sentinel is the fix, and it belongs HERE rather than in six callers (ONE HOME): only a shell
# that really ran on the droplet can echo it. The remote command's own exit code is irrelevant —
# `;` not `&&` — because a probe is allowed to answer "no", it is just not allowed to not run.
_PROBE_MARK = "__sshout_ok_4f1c__"


def sshout(cmd, timeout=30, tries=3):
    # deploy.py opens ~12 rapid ssh connections; sshd (MaxStartups) can throttle the Nth one, so a
    # read-only probe occasionally times out even though the droplet is fine. Retry a couple of times
    # with a short back-off BEFORE giving up — a transient throttle must not kill the whole deploy.
    out, rc = "", 0
    for i in range(tries):
        r = ssh(cmd + "; echo " + _PROBE_MARK, check=False, capture=True, echo=False, timeout=timeout)
        out = (r.stdout or ""); rc = r.returncode
        if _PROBE_MARK in out:                      # the remote shell RAN; its answer is real
            return out.replace(_PROBE_MARK, "").strip()
        if i < tries - 1:
            print("  (ssh probe did not run rc=%s — retrying in 3s, %d left)" % (rc, tries - 1 - i), flush=True)
            time.sleep(3)
    hint = ""
    low = (out or "").lower()
    if "libcrypto" in low or "permission denied" in low or "unprotected private key" in low:
        hint = ("\n    This is an SSH AUTHENTICATION failure, not a missing tool on the droplet."
                "\n    In GitHub Actions: the DROPLET_SSH_KEY secret must be the COMPLETE OpenSSH"
                "\n    private key, BEGIN/END lines included, with a trailing newline.")
    sys.exit("[X] ssh to %s@%s could not RUN a read-only check after %d tries (rc=%s). Nothing was\n"
             "    changed, and nothing was concluded about the droplet: a probe that cannot see its\n"
             "    subject must never report its own blindness as a finding.%s\n"
             "    Last output: %s\n"
             "    Test with:  ssh -v %s@%s \"echo ok\""
             % (USER, HOST, tries, rc, hint, (out or "(nothing)").strip()[:300], USER, HOST))
def scp(local_path, remote_path):
    return run(["scp", *SSH_OPTS, local_path, "%s@%s:%s" % (USER, HOST, remote_path)], timeout=300)

_INV = ""          # the batched read-only inventory, reused instead of re-probing


def inspect():
    """ONE ssh session for the whole read-only inventory.

    This used to be FIVE separate connections before any real work started, and deploy.py opens
    ~18 in total. OpenSSH throttles rapid repeats (MaxStartups / PerSourcePenalties), and the
    session that got refused was a trivial `printf > .env` — the droplet was healthy, sshd simply
    would not take another connection. Batching the probes is free: they are all read-only and the
    output is identical."""
    # ...AND THE ANSWERS ARE REUSED. Batching this inventory was only half the job: discover_loki(),
    # ensure_docker() and ensure_swap() then opened FOUR more sessions to re-ask questions this one
    # already answered. On 2026-08-21 those four were the ones sshd refused — five consecutive
    # rc=124 timeouts on READ-ONLY probes, after the web app had already deployed fine, so the bots
    # step failed for no reason but connection count. CLAUDE.md's own rule: before adding a probe,
    # ask whether this run already knows the answer. Session count for the pre-flight: 5 -> 1.
    print("\n=== READ-ONLY inventory of %s (nothing changed, ONE ssh session) ===\n" % HOST)
    global _INV
    _r = ssh("; ".join([
        "docker --version 2>/dev/null || echo 'docker: NOT INSTALLED'",
        "echo",
        "echo '-- running containers (Amnezia VPN / VideoDead / jobhuntwow — do NOT disturb) --'",
        "docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}' 2>/dev/null || true",
        "echo",
        "echo '-- existing Loki (we will ship into it) --'",
        "docker ps --format '{{.Names}}  {{.Image}}  net={{.Networks}}' 2>/dev/null "
        "| grep -i loki || echo '(no loki container found)'",
        "echo",
        "echo '-- listening ports / memory / swap --'",
        "(ss -tlnp 2>/dev/null || netstat -tlnp 2>/dev/null) | awk 'NR==1||/LISTEN/'",
        "echo", "free -h", "echo", "swapon --show 2>/dev/null || echo '(no swap)'",
        "echo",
        "echo '-- our stack already present? --'",
        "docker ps -a --filter name=colt- --format '  {{.Names}} ({{.Status}})' 2>/dev/null || true",
    ]), check=False, capture=True, timeout=120)
    _INV = (getattr(_r, "stdout", "") or "") + (getattr(_r, "stderr", "") or "")
    print(_INV)
    return _INV

def discover_loki():
    # The inventory already printed "<name>  <image>  net=<network>" for every loki container.
    for ln in (_INV or "").splitlines():
        if "loki" in ln.lower() and "net=" in ln:
            parts = ln.split()
            if parts and parts[-1].startswith("net="):
                return parts[0], parts[-1][4:].split(",")[0]
    name = sshout("docker ps --format '{{.Names}}|{{.Image}}' 2>/dev/null | grep -i loki | head -1 | cut -d'|' -f1")
    if not name:
        return None, None
    net = sshout("docker inspect %s -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}' 2>/dev/null | awk '{print $1}'" % name)
    return name, net

def ensure_docker():
    if "Docker version" in (_INV or ""):
        print("  docker present (from the inventory — no extra ssh)."); return
    print("  checking docker (30s timeout, retries)...", flush=True)
    if "OK" in sshout("command -v docker >/dev/null 2>&1 && echo OK || echo MISSING"):
        print("  docker present — untouched."); return
    print("  installing docker (does not disturb existing services)...")
    ssh("apt-get update && apt-get install -y ca-certificates curl gnupg && install -m 0755 -d /etc/apt/keyrings && "
        "curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg && "
        "echo \"deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] "
        "https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable\" > /etc/apt/sources.list.d/docker.list && "
        "apt-get update && apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin")

def ensure_swap():
    # `swapon --show` printed its table into the inventory, or "(no swap)" if there is none.
    if _INV and "(no swap)" not in _INV and "swap" in _INV.lower() and "PRIO" in _INV:
        print("  swap present (from the inventory — no extra ssh)."); return
    print("  checking swap...", flush=True)
    if "HAVE" in sshout("swapon --show 2>/dev/null | grep -q . && echo HAVE || echo NONE"):
        print("  swap present — untouched."); return
    print("  adding 2G swap (non-interfering)...")
    ssh("fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && "
        "grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab", check=False)

def package():
    tgz = os.path.join(tempfile.gettempdir(), "colt-stack.tgz")
    # NEVER pack virtualenvs / build junk. jobhuntwow-app/agent/.venv/bin/python is a SYMLINK that
    # Windows tar cannot stat ("Cannot stat: Invalid argument"), which killed the whole deploy and
    # silently left the Telegram bots on the old model chain. Nothing here belongs on the droplet
    # anyway — the images build their own deps.
    excludes = [".git", "shodan-out", "node_modules", "__pycache__", "*.bak", "*.bak2", "*.bak3",
                "hermes-local", "*.tgz", "uploads", ".venv", "venv", "env", "*.egg-info",
                ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", ".idea", ".vscode",
                "jobhuntwow-app", "*.timestamp-*.mjs", ".DS_Store"]
    # NOTE: Windows ships bsdtar (libarchive), NOT GNU tar — it has no --ignore-failed-read.
    # Passing it made tar refuse to run entirely. We do not need it: excluding jobhuntwow-app/.venv
    # removes the unreadable symlink that started this.
    # Delete any stale archive FIRST. A previous failed run left an 87MB tgz in Temp and the deploy
    # happily uploaded it — shipping old code while printing "packaged -> ...". Verify freshness, not
    # just existence/size.
    if os.path.exists(tgz):
        try: os.unlink(tgz)
        except OSError as e: sys.exit("[X] cannot remove stale %s: %s" % (tgz, e))
    t0 = time.time()
    # PACK THE COMMIT, NOT THE WORKING TREE — the same rule deploy_web_direct.py already follows.
    #
    # THE DEFECT THIS CLOSES, visible in the 2026-08-20 ship log: colt-web and colt-assessbot were
    # deployed from ONE ship of ONE commit and ended up with DIFFERENT engine bytes —
    #     scripts/proteus.py   colt-web fbed443dfcea   colt-assessbot 26ab2bf3a805
    #     scripts/creed.js     colt-web 472e6a8c7985   colt-assessbot 73c14617e33c
    #     scripts/pptx_preview.py                      colt-assessbot MISSING
    # because the web path packs `git archive HEAD` (repository bytes, LF, immutable) while this
    # path tar'd the operator's WORKING COPY. Git checks files out with CRLF on Windows, so the same
    # commit hashes differently through the two paths, and any uncommitted edit ships to the bots
    # only. "staging and prod get identical bytes" was therefore true of the web app and false of
    # the bots — and the engine-hash verify exists precisely to catch two deliveries disagreeing.
    #
    # ONE implementation, imported rather than reimplemented: a second copy of the exclusion rules
    # is how the two paths drifted in the first place.
    try:
        import shutil
        import deploy_web_direct as _dwd
        src = _dwd.pack(include=BOTS_INCLUDE, extra=BOTS_SECRETS)   # -> PATH to a .tar.gz
        shutil.copyfile(src, tgz)                # copy, do not move: pack() owns its temp file
        r = 0
    except Exception as e:
        print("  [!] commit-pack unavailable (%s) - falling back to the working tree" % e)
        r = run(["tar"] + sum([["--exclude", e] for e in excludes], []) + ["-czf", tgz, "-C", LOCAL, "."],
                check=False)
    if not os.path.exists(tgz):
        sys.exit("[X] tar produced no archive — deploy aborted rather than ship stale code.")
    if os.path.getsize(tgz) < 10240:
        sys.exit("[X] tar produced a %d-byte archive — aborted." % os.path.getsize(tgz))
    if os.path.getmtime(tgz) < t0 - 1:
        sys.exit("[X] %s is STALE (not written by this run) — aborted." % tgz)
    print("  packaged -> %s  (%.1f MB, fresh)" % (tgz, os.path.getsize(tgz) / 1e6))
    return tgz

def upload():
    tgz = package()
    scp(tgz, "/tmp/colt-stack.tgz")
    ssh("mkdir -p %s && tar -xzf /tmp/colt-stack.tgz -C %s && rm -f /tmp/colt-stack.tgz && chmod 600 %s/*/.env 2>/dev/null || true" % (REMOTE, REMOTE, REMOTE))

def deploy_reuse(loki_url, loki_net, assume_yes):
    print("\n=== PRE-FLIGHT (read-only) ==="); inspect()
    if not loki_url or not loki_net:
        name, net = discover_loki()
        if name and net:
            loki_url = loki_url or "http://%s:3100/loki/api/v1/push" % name
            loki_net = loki_net or net
            print("\nDiscovered existing Loki: container=%s  network=%s" % (name, net))
        else:
            print("\n!! Could not auto-discover the existing Loki container/network.")
            print("   Re-run with:  --loki-url http://<loki-container>:3100/loki/api/v1/push --loki-network <network>")
            sys.exit(2)
    print("\nWill ship logs to: %s   (join network: %s)" % (loki_url, loki_net))
    if not assume_yes and input("Proceed (reuse existing Grafana/Loki, add NO extra stack)? [y/N] ").strip().lower() != "y":
        print("Aborted."); return
    print("\n=== prerequisites (guarded) ==="); ensure_docker(); ensure_swap()
    print("\n=== upload ==="); upload()
    print("\n=== configure + launch (reuse mode, project '%s') ===" % PROJECT)
    # ONE ssh session for write-env + build + status. Three separate connections here is what
    # tripped sshd's rate limit; the compose build is also the long pole, so batching costs nothing.
    # --pull: a newer ubuntu:24.04 is what carries the OS fixes; an unreachable registry falls back to
    # the cached base instead of failing the deploy.
    ssh("set -e; cd {r}; printf 'LOKI_URL={u}\\nLOKI_NETWORK={n}\\nBOTS_INPUTS={h}\\n' > .env; cat .env; "
        "docker compose -f docker-compose.reuse.yml -p {p} build --pull "
        "|| echo '  [!] base image refresh failed, building from cache'; "
        "docker compose -f docker-compose.reuse.yml -p {p} up -d --build; "
        "docker compose -f docker-compose.reuse.yml -p {p} ps"
        .format(r=REMOTE, u=loki_url, n=loki_net, p=PROJECT, h=bots_inputs_hash()), timeout=1500)
    print("\nDONE. The bots now ship into your EXISTING Loki. Next:")
    print("  1) Dashboards: ship.py installs them itself (deploy/estate/), nothing to import.")
    print("  2) Send /auth on Telegram, then check the 'Colt Bots Observability' dashboard.")
    print("\nUntouched: firewall, Amnezia VPN, VideoDead, and your existing Grafana/Loki.")

def deploy_full(grafana_port, assume_yes):
    print("\n=== PRE-FLIGHT (read-only) ==="); inspect()
    if "USED" in sshout("(ss -tln 2>/dev/null||netstat -tln 2>/dev/null) | grep -E '[:.]%d[[:space:]]' >/dev/null && echo USED || echo FREE" % grafana_port):
        print("!! Grafana port %d already in use. Re-run with --grafana-port %d" % (grafana_port, grafana_port+1)); sys.exit(2)
    if not assume_yes and input("\nDeploy standalone stack incl. our OWN Grafana on localhost:%d? [y/N] " % grafana_port).strip().lower() != "y":
        print("Aborted."); return
    ensure_docker(); ensure_swap(); upload()
    ssh("cd %s && ([ -f .env ] || echo GRAFANA_PASSWORD=$(openssl rand -base64 24) > .env) && (grep -q '^GRAFANA_PORT=' .env || echo GRAFANA_PORT=%d >> .env) && grep -E '^GRAFANA_' .env" % (REMOTE, grafana_port))
    ssh("cd %s && docker compose -p %s up -d --build" % (REMOTE, PROJECT), timeout=600)
    ssh("cd %s && docker compose -p %s ps" % (REMOTE, PROJECT), check=False)
    print("\nGrafana on 127.0.0.1:%d — tunnel:  ssh %s@%s -L %d:localhost:%d" % (grafana_port, USER, HOST, grafana_port, grafana_port))

# THE LOG COLLECTOR KEEPS ITS REPAIR (30 Dec 2026). colt-promtail is grafana/alloy, an upstream image critfix patches. The
# plain compose file names the unpatched one, so every release put 3 HIGH back, and the report made between the deploy and
# the repair showed them each time. When the patch was made for exactly the image this release names, it stays in place.
# Printed: the extra compose arguments, or an empty line = start what the file names, critfix measures it afterwards.
KEEP_PATCH = r"""
import json, os, re, subprocess
ov = os.environ.get("CRITFIX_OVR", "/opt/critfix/overrides/colt-stack.yml")
try:
    services = json.load(open(ov))["services"]
    p = services["promtail"]
    names = re.search(r"^  promtail:\s*$.*?^    image: (\S+)", open("docker-compose.ghcr.yml").read(), re.S | re.M).group(1)
    ok = (set(services) == {"promtail"} and not p.get("volumes") and p["labels"]["critfix.for"] == names
          and subprocess.run(["docker", "image", "inspect", p["image"]], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL).returncode == 0)
    print("-f " + ov if ok else "")
except Exception:
    print("")
"""


def start_ghcr():
    """The shell that starts the bots and the collector from docker-compose.ghcr.yml."""
    import base64
    code = base64.b64encode(KEEP_PATCH.encode()).decode()
    dc = "docker compose -f docker-compose.ghcr.yml"
    return ("cd %s && %s -p %s pull && X=$(echo %s | base64 -d | python3 -) && %s $X -p %s up -d && "
            "{ [ -z \"$X\" ] || echo \"  the log collector keeps its security repair\"; } && "
            # A container that is not recreated still reads the OLD config: a single-file mount follows the inode.
            "{ [ \"$(sha256sum < obs/alloy-reuse.alloy)\" = \"$(docker exec colt-promtail cat /etc/alloy/config.alloy 2>/dev/null | sha256sum)\" ]"
            " || %s $X -p %s up -d --no-deps --force-recreate promtail; }"
            % (REMOTE, dc, PROJECT, code, dc, PROJECT, dc, PROJECT))


def deploy_ghcr(tag, owner, assume_yes):
    """Deploy pre-built, scanned GHCR images (no build on the droplet). Rollback = pass an older tag."""
    if not owner:
        sys.exit("!! --image-owner required, e.g. ghcr.io/feranicus/electronic")
    print("\n=== PRE-FLIGHT (read-only) ==="); inspect()
    name, net = discover_loki()
    loki_url = ("http://%s:3100/loki/api/v1/push" % name) if name else os.environ.get("LOKI_URL", "")
    loki_net = net or os.environ.get("LOKI_NETWORK", "")
    if not (loki_url and loki_net):
        sys.exit("!! could not resolve the existing Loki; set LOKI_URL / LOKI_NETWORK")
    print("\nDeploy: %s/{colttechbot,cassandra}:%s  ->  Loki %s (net %s)" % (owner, tag, loki_url, loki_net))
    if not assume_yes and input("Proceed (pull scanned images, no build)? [y/N] ").strip().lower() != "y":
        print("Aborted."); return
    ensure_docker(); ensure_swap(); upload()
    # optional private-registry login (public packages need no auth)
    tok, usr = os.environ.get("GHCR_TOKEN", ""), os.environ.get("GHCR_USER", "")
    if tok and usr:
        ssh("echo '%s' | docker login ghcr.io -u '%s' --password-stdin" % (tok, usr))
    ssh("cd %s && printf 'LOKI_URL=%s\\nLOKI_NETWORK=%s\\nIMAGE_OWNER=%s\\nIMAGE_TAG=%s\\n' > .env && cat .env"
        % (REMOTE, loki_url, loki_net, owner, tag))
    ssh(start_ghcr(), timeout=600)
    ssh("cd %s && docker compose -f docker-compose.ghcr.yml -p %s ps" % (REMOTE, PROJECT), check=False)
    print("\nDeployed tag %s. Rollback: python deploy.py --ghcr <older-sha> --image-owner %s" % (tag, owner))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--reuse", action="store_true", help="ship into your EXISTING Loki/Grafana (recommended)")
    ap.add_argument("--deploy", action="store_true", help="standalone: bring up our own Loki+Grafana too")
    ap.add_argument("--loki-url", default=os.environ.get("LOKI_URL", ""))
    ap.add_argument("--loki-network", default=os.environ.get("LOKI_NETWORK", ""))
    ap.add_argument("--grafana-port", type=int, default=int(os.environ.get("GRAFANA_PORT", "3000")))
    ap.add_argument("--ghcr", metavar="TAG", help="deploy pre-built GHCR images with this tag (no build)")
    ap.add_argument("--image-owner", default=os.environ.get("IMAGE_OWNER", ""))
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    print("Target: %s@%s  project=%s  remote=%s" % (USER, HOST, PROJECT, REMOTE))
    if a.ghcr: deploy_ghcr(a.ghcr, a.image_owner, a.yes)
    elif a.reuse: deploy_reuse(a.loki_url, a.loki_network, a.yes)
    elif a.deploy: deploy_full(a.grafana_port, a.yes)
    elif a.inspect: inspect()
    else: ap.print_help()

if __name__ == "__main__":
    main()
